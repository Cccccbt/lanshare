#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LanShare —— iPhone ⇄ 电脑 局域网互传：链接、文字、照片、文件、剪贴板

· 只用 Python 标准库，不用安装任何依赖（Python 3.8+）
· 电脑运行本程序 → 浏览器自动打开并显示二维码 → iPhone 相机扫码 → 开始互传

命令：
  python lanshare.py                     启动（默认端口 8765，文件存到 下载/LanShare）
  python lanshare.py --dir "D:\\传输"      修改保存目录（会记住）
  python lanshare.py --new-token         重新生成访问密钥（旧二维码/快捷指令失效）
  python lanshare.py send <文件/文字>...   从电脑命令行发到手机（服务需在运行）
  python lanshare.py install-sendto      Windows：右键“发送到”里加一项“iPhone (LanShare)”
  python lanshare.py uninstall-sendto    移除上面那一项
  python lanshare.py selftest [--clip]   自检
"""

import hmac
import ipaddress
import json
import locale
import mimetypes
import os
import queue
import re
import secrets
import shutil
import socket
import socketserver
import string
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP = 'LanShare'
VERSION = '1.0'
DEFAULT_PORT = 8765
MAX_ITEMS = 300
MAX_TEXT = 1 << 20
IS_WIN = os.name == 'nt'
IS_MAC = sys.platform == 'darwin'

for _ext, _type in (('.heic', 'image/heic'), ('.heif', 'image/heif'), ('.webp', 'image/webp'),
                    ('.mov', 'video/quicktime'), ('.m4v', 'video/x-m4v'), ('.m4a', 'audio/mp4'),
                    ('.md', 'text/markdown'), ('.mp4', 'video/mp4'), ('.jpg', 'image/jpeg')):
    mimetypes.add_type(_type, _ext)

STORE = None      # type: Store
PORT = DEFAULT_PORT
NET_IPS = []      # [{'ip':..., 'label':...}]，排在前面的最可能是 Wi-Fi 地址


# ─────────────────────────── 日志（单独线程打印，避免控制台卡住服务） ───────────────────────────

_logq = queue.Queue()


def _log_worker():
    while True:
        line = _logq.get()
        try:
            print(line, flush=True)
        except Exception:
            pass


threading.Thread(target=_log_worker, daemon=True).start()


def log(*parts):
    _logq.put(time.strftime('[%H:%M:%S] ') + ' '.join(str(p) for p in parts))


def _fix_stdio():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors='replace')
        except Exception:
            pass


# ─────────────────────────── 配置 / 小工具 ───────────────────────────

def app_home():
    p = os.environ.get('LANSHARE_HOME')
    if not p:
        if IS_WIN:
            p = os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'LanShare')
        elif IS_MAC:
            p = os.path.expanduser('~/Library/Application Support/LanShare')
        else:
            p = os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config'), 'lanshare')
    os.makedirs(p, exist_ok=True)
    return p


def default_share_dir():
    dl = os.path.join(os.path.expanduser('~'), 'Downloads')
    return os.path.join(dl if os.path.isdir(dl) else os.path.expanduser('~'), 'LanShare')


def gen_token(n=10):
    return ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(n))


def load_json(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:      # Windows 上偶尔被杀毒软件占用
            time.sleep(0.1)
    os.replace(tmp, path)


def load_config():
    path = os.path.join(app_home(), 'config.json')
    cfg = load_json(path, {})
    if not isinstance(cfg, dict):
        cfg = {}
    if not re.fullmatch(r'[A-Za-z0-9]{8,64}', str(cfg.get('token', ''))):
        cfg['token'] = gen_token()
        save_json(path, cfg)
    cfg.setdefault('auto_copy', True)
    cfg.setdefault('auto_open', False)
    return cfg


_BAD_CHARS = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
_RESERVED = {'CON', 'PRN', 'AUX', 'NUL'} | {'COM%d' % i for i in range(1, 10)} | {'LPT%d' % i for i in range(1, 10)}
_GENERIC = re.compile(r'^(image|video|photo|img|file|trim\..*)(\.[A-Za-z0-9]+)?$', re.I)
_LINK_RE = re.compile(r'(?:https?://|www\.)\S+$', re.I)


def safe_name(name, fallback='file'):
    name = (name or '').replace('\\', '/').split('/')[-1]
    name = _BAD_CHARS.sub('_', name).strip().strip('.').strip()
    if not name:
        return fallback
    stem, ext = os.path.splitext(name)
    if stem.upper() in _RESERVED:
        stem = '_' + stem
    if len(stem) > 150:
        stem = stem[:150]
    if len(ext) > 20:
        ext = ''
    return stem + ext


def unique_path(d, name):
    stem, ext = os.path.splitext(name)
    p = os.path.join(d, name)
    i = 1
    while os.path.exists(p):
        p = os.path.join(d, '%s (%d)%s' % (stem, i, ext))
        i += 1
    return p


def sniff_ext(h):
    if h.startswith(b'\xff\xd8\xff'):
        return '.jpg'
    if h.startswith(b'\x89PNG'):
        return '.png'
    if h[:4] == b'GIF8':
        return '.gif'
    if h.startswith(b'%PDF'):
        return '.pdf'
    if h[:4] == b'RIFF' and h[8:12] == b'WEBP':
        return '.webp'
    if h[4:8] == b'ftyp':
        brand = h[8:12]
        if brand in (b'heic', b'heix', b'hevc', b'heim', b'heis', b'mif1', b'msf1'):
            return '.heic'
        if brand == b'qt  ':
            return '.mov'
        if brand in (b'M4A ', b'M4B '):
            return '.m4a'
        return '.mp4'
    if h.startswith(b'PK\x03\x04'):
        return '.zip'
    if h.startswith(b'ID3') or h[:2] == b'\xff\xfb':
        return '.mp3'
    return None


def _ext_from_ctype(ctype):
    t = (ctype or '').split(';')[0].strip().lower()
    if not t or t == 'application/octet-stream':
        return None
    known = {'image/jpeg': '.jpg', 'image/heic': '.heic', 'video/quicktime': '.mov', 'text/plain': '.txt'}
    return known.get(t) or mimetypes.guess_extension(t)


def finalize_name(name, head, ctype, src):
    name = safe_name(name or '', '')
    stem, ext = os.path.splitext(name)
    if not ext:
        ext = sniff_ext(head) or _ext_from_ctype(ctype) or '.bin'
    if not stem or (src == 'phone' and _GENERIC.match(name)):
        # iPhone 相册给的名字常常都是 image.jpg，改成带时间的名字更好找
        stem = ('iPhone_' if src == 'phone' else '电脑_') + time.strftime('%Y%m%d_%H%M%S')
    return stem + ext


def human_size(n):
    n = float(n or 0)
    for u in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or u == 'GB':
            return ('%d %s' % (n, u)) if u == 'B' else ('%.1f %s' % (n, u))
        n /= 1024
    return '%.1f TB' % n


def content_disposition(name, attachment):
    ascii_name = name.encode('ascii', 'replace').decode('ascii').replace('?', '_').replace('"', '_')
    return "%s; filename=\"%s\"; filename*=UTF-8''%s" % (
        'attachment' if attachment else 'inline', ascii_name, urllib.parse.quote(name, safe=''))


def is_link(t):
    return '\n' not in t and ' ' not in t and bool(_LINK_RE.match(t))


def _inside(path, folder):
    try:
        a = os.path.normcase(os.path.abspath(path))
        b = os.path.normcase(os.path.abspath(folder))
        return os.path.commonpath([a, b]) == b
    except ValueError:
        return False


def zip_dir(d, outdir):
    d = os.path.normpath(d)
    base = safe_name(os.path.basename(d), 'folder')
    target = unique_path(outdir, base + '.zip')
    parent = os.path.dirname(d)
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _dirs, files in os.walk(d):
            for f in files:
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, parent))
    return target


def reveal(path):
    if IS_WIN:
        subprocess.Popen('explorer /select,"%s"' % os.path.normpath(path))
    elif IS_MAC:
        subprocess.Popen(['open', '-R', path])
    else:
        subprocess.Popen(['xdg-open', os.path.dirname(path)])


def open_folder(path):
    if IS_WIN:
        os.startfile(path)  # noqa
    elif IS_MAC:
        subprocess.Popen(['open', path])
    else:
        subprocess.Popen(['xdg-open', path])


# ─────────────────────────── PNG / 图标 ───────────────────────────

def make_png(w, h, raw_rows):
    """raw_rows：每行以过滤字节 0 开头的 RGB 数据"""
    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw_rows, 9)) + chunk(b'IEND', b''))


_ICON = None


def icon_png():
    """180×180 的蓝底白色上下箭头图标（主屏幕图标 / 网页图标）"""
    global _ICON
    if _ICON:
        return _ICON
    W = 180
    bg, fg = bytes((37, 99, 235)), bytes((255, 255, 255))

    def on(x, y):
        # 左边向上的箭头
        if 57 <= x <= 73 and 70 <= y <= 138:
            return True
        if 40 <= y <= 78 and abs(x - 65) <= (y - 40) * 0.8:
            return True
        # 右边向下的箭头
        if 107 <= x <= 123 and 42 <= y <= 110:
            return True
        if 102 <= y <= 140 and abs(x - 115) <= (140 - y) * 0.8:
            return True
        return False

    rows = []
    for y in range(W):
        rows.append(b'\x00' + b''.join(fg if on(x, y) else bg for x in range(W)))
    _ICON = make_png(W, W, b''.join(rows))
    return _ICON


def icon_ico():
    png = icon_png()
    return struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', 180, 180, 0, 0, 1, 32, len(png), 22) + png


def dib_to_png(dib):
    """Windows 剪贴板里的 CF_DIB 位图（截图）转 PNG"""
    try:
        hsz = struct.unpack_from('<I', dib, 0)[0]
        w, h, _planes, bpp, comp = struct.unpack_from('<iiHHI', dib, 4)
        clr_used = struct.unpack_from('<I', dib, 32)[0] if hsz >= 36 else 0
    except struct.error:
        return None
    if bpp not in (24, 32) or comp not in (0, 3) or w <= 0 or h == 0:
        return None
    off = hsz + (12 if comp == 3 and hsz == 40 else 0) + clr_used * 4
    hh = abs(h)
    stride = (w * bpp + 31) // 32 * 4
    if len(dib) < off + stride * hh:
        return None
    step = bpp // 8
    rows = []
    for y in range(hh):
        sy = y if h < 0 else hh - 1 - y
        src = dib[off + sy * stride: off + sy * stride + w * step]
        rgb = bytearray(w * 3)
        rgb[0::3] = src[2::step]
        rgb[1::3] = src[1::step]
        rgb[2::3] = src[0::step]
        rows.append(b'\x00' + bytes(rgb))
    return make_png(w, hh, b''.join(rows))


# ─────────────────────────── 二维码（纯 Python，字节模式，纠错 M） ───────────────────────────

_QR_ECC = (-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28,
           28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28)
_QR_BLK = (-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21,
           23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49)
_QR_MASKS = (
    lambda x, y: (x + y) % 2,
    lambda x, y: y % 2,
    lambda x, y: x % 3,
    lambda x, y: (x + y) % 3,
    lambda x, y: (x // 3 + y // 2) % 2,
    lambda x, y: x * y % 2 + x * y % 3,
    lambda x, y: (x * y % 2 + x * y % 3) % 2,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2,
)


def _qr_raw_modules(ver):
    r = (16 * ver + 128) * ver + 64
    if ver >= 2:
        n = ver // 7 + 2
        r -= (25 * n - 10) * n - 55
        if ver >= 7:
            r -= 36
    return r


def _qr_data_cw(ver):
    return _qr_raw_modules(ver) // 8 - _QR_ECC[ver] * _QR_BLK[ver]


def _gf_mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(deg):
    res = [0] * (deg - 1) + [1]
    root = 1
    for _ in range(deg):
        for j in range(deg):
            res[j] = _gf_mul(res[j], root)
            if j + 1 < deg:
                res[j] ^= res[j + 1]
        root = _gf_mul(root, 2)
    return res


def _rs_remainder(data, div):
    res = [0] * len(div)
    for b in data:
        f = b ^ res.pop(0)
        res.append(0)
        for i, c in enumerate(div):
            res[i] ^= _gf_mul(c, f)
    return res


def _qr_penalty(m):
    n = len(m)
    rows = [''.join('1' if v else '0' for v in r) for r in m]
    cols = [''.join(r[x] for r in rows) for x in range(n)]
    s = 0
    for line in rows + cols:
        for run in re.findall(r'0{5,}|1{5,}', line):
            s += len(run) - 2
        s += 40 * len(re.findall(r'(?=10111010000|00001011101)', line))
    for y in range(n - 1):
        a, b = rows[y], rows[y + 1]
        for x in range(n - 1):
            if a[x] == a[x + 1] == b[x] == b[x + 1]:
                s += 3
    dark = sum(r.count('1') for r in rows)
    tot = n * n
    s += 10 * max(0, (abs(dark * 20 - tot * 10) + tot - 1) // tot - 1)
    return s


def qr_matrix(text):
    """返回二维码矩阵（True = 黑块）"""
    data = text.encode('utf-8')
    for ver in range(1, 41):
        cap = _qr_data_cw(ver) * 8
        ccb = 8 if ver < 10 else 16
        if 4 + ccb + len(data) * 8 <= cap:
            break
    else:
        raise ValueError('二维码内容太长')

    bits = []

    def put(v, n):
        bits.extend((v >> i) & 1 for i in range(n - 1, -1, -1))

    put(0b0100, 4)
    put(len(data), ccb)
    for b in data:
        put(b, 8)
    put(0, min(4, cap - len(bits)))
    put(0, -len(bits) % 8)
    pad = 0xEC
    while len(bits) < cap:
        put(pad, 8)
        pad ^= 0xEC ^ 0x11
    dcw = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, cap, 8)]

    nblk, ecl = _QR_BLK[ver], _QR_ECC[ver]
    raw = _qr_raw_modules(ver) // 8
    nshort = nblk - raw % nblk
    shortlen = raw // nblk
    div = _rs_divisor(ecl)
    blocks, k = [], 0
    for i in range(nblk):
        n = shortlen - ecl + (0 if i < nshort else 1)
        dat = dcw[k:k + n]
        k += n
        ecc = _rs_remainder(dat, div)
        if i < nshort:
            dat = dat + [0]
        blocks.append(dat + ecc)
    allcw = []
    for i in range(len(blocks[0])):
        for j, blk in enumerate(blocks):
            if i != shortlen - ecl or j >= nshort:
                allcw.append(blk[i])

    size = ver * 4 + 17
    mod = [[False] * size for _ in range(size)]
    fn = [[False] * size for _ in range(size)]

    def setf(x, y, v):
        mod[y][x] = v
        fn[y][x] = True

    for i in range(size):
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    setf(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    if ver > 1:
        na = ver // 7 + 2
        step = (ver * 8 + na * 3 + 5) // (na * 4 - 4) * 2
        pos = [6] + sorted(size - 7 - i * step for i in range(na - 1))
        for i, ax in enumerate(pos):
            for j, ay in enumerate(pos):
                if (i, j) in ((0, 0), (0, na - 1), (na - 1, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        setf(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)

    def draw_format(mask):
        d = mask  # 纠错等级 M 的格式位是 00
        r = d
        for _ in range(10):
            r = (r << 1) ^ ((r >> 9) * 0x537)
        b = (d << 10 | r) ^ 0x5412

        def g(i):
            return (b >> i) & 1 == 1
        for i in range(6):
            setf(8, i, g(i))
        setf(8, 7, g(6))
        setf(8, 8, g(7))
        setf(7, 8, g(8))
        for i in range(9, 15):
            setf(14 - i, 8, g(i))
        for i in range(8):
            setf(size - 1 - i, 8, g(i))
        for i in range(8, 15):
            setf(8, size - 15 + i, g(i))
        setf(8, size - 8, True)

    draw_format(0)
    if ver >= 7:
        r = ver
        for _ in range(12):
            r = (r << 1) ^ ((r >> 11) * 0x1F25)
        b = ver << 12 | r
        for i in range(18):
            v = (b >> i) & 1 == 1
            a, c = size - 11 + i % 3, i // 3
            setf(a, c, v)
            setf(c, a, v)

    i, total = 0, len(allcw) * 8
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        upward = ((right + 1) & 2) == 0
        for vert in range(size):
            y = size - 1 - vert if upward else vert
            for j in range(2):
                x = right - j
                if not fn[y][x] and i < total:
                    mod[y][x] = (allcw[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
        right -= 2

    def apply_mask(m):
        f = _QR_MASKS[m]
        for y in range(size):
            row, frow = mod[y], fn[y]
            for x in range(size):
                if not frow[x] and f(x, y) == 0:
                    row[x] = not row[x]

    best, best_score = 0, None
    for m in range(8):
        apply_mask(m)
        draw_format(m)
        sc = _qr_penalty(mod)
        if best_score is None or sc < best_score:
            best, best_score = m, sc
        apply_mask(m)
    apply_mask(best)
    draw_format(best)
    return mod


def qr_svg(text, border=3):
    m = qr_matrix(text)
    n = len(m) + 2 * border
    path = ''.join('M%d,%dh1v1h-1z' % (x + border, y + border)
                   for y, row in enumerate(m) for x, v in enumerate(row) if v)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" shape-rendering="crispEdges">'
            '<rect width="100%%" height="100%%" fill="#fff"/><path d="%s" fill="#000"/></svg>' % (n, n, path))


def qr_terminal(text, border=2):
    m = qr_matrix(text)
    size = len(m)

    def light(x, y):
        return not (0 <= x < size and 0 <= y < size and m[y][x])
    lines = []
    for y in range(-border, size + border, 2):
        line = []
        for x in range(-border, size + border):
            t, b = light(x, y), light(x, y + 1)
            line.append('█' if t and b else '▀' if t else '▄' if b else ' ')
        lines.append('  ' + ''.join(line))
    return '\n'.join(lines)


# ─────────────────────────── 局域网 IP 检测 ───────────────────────────

_VIRT = ('virtual', 'vmware', 'vmnet', 'virtualbox', 'vbox', 'hyper-v', 'vethernet', 'wsl', 'docker',
         'tap-', 'tap ', 'wintun', 'wireguard', 'tunnel', 'leigod', 'clash', 'mihomo', 'meta', 'zerotier',
         'tailscale', 'loopback', 'npcap', 'vpn', 'bluetooth', '蓝牙', 'utun', 'veth', 'br-', 'virbr',
         'mumu', 'radmin', 'hamachi', 'sangfor', 'easyconnect', 'tun')


def _route_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('192.0.2.1', 80))  # 不会真的发包，只是让系统选出默认出口网卡
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def _usable(ip):
    try:
        a = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    if a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified:
        return False
    return not ip.startswith(('198.18.', '198.19.'))  # 常见代理 / 加速器的虚拟网卡


def _ifaces_windows():
    ps = ("try{[Console]::OutputEncoding=[System.Text.Encoding]::UTF8}catch{};"
          "$r=@(Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object { $_.IPv4Address } | "
          "ForEach-Object { [pscustomobject]@{a=[string]$_.InterfaceAlias; d=[string]$_.InterfaceDescription; "
          "ip=@($_.IPv4Address | ForEach-Object { [string]$_.IPAddress }); gw=[bool]$_.IPv4DefaultGateway} });"
          "ConvertTo-Json -InputObject $r -Compress -Depth 3")
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                              '-Command', ps], capture_output=True, timeout=15,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
        try:
            txt = out.decode('utf-8')
        except UnicodeDecodeError:
            txt = out.decode(locale.getpreferredencoding(False), 'replace')
        data = json.loads(txt.strip() or '[]')
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    res = []
    for d in data or []:
        ips = d.get('ip') or []
        if isinstance(ips, str):
            ips = [ips]
        for ip in ips:
            res.append({'ip': ip, 'label': d.get('a') or '', 'desc': d.get('d') or '', 'gw': bool(d.get('gw'))})
    return res


def _ifaces_unix():
    res = []
    for cmd in (['ip', '-4', '-o', 'addr', 'show'], ['ifconfig']):
        if not shutil.which(cmd[0]):
            continue
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=5).stdout.decode('utf-8', 'replace')
        except Exception:
            continue
        if cmd[0] == 'ip':
            for m in re.finditer(r'^\d+:\s+(\S+)\s+inet\s+(\d+\.\d+\.\d+\.\d+)', out, re.M):
                res.append({'ip': m.group(2), 'label': m.group(1), 'desc': '', 'gw': False})
        else:
            name = ''
            for line in out.splitlines():
                if line and not line[0].isspace():
                    name = line.split(':')[0].split()[0]
                m = re.search(r'inet (?:addr:)?(\d+\.\d+\.\d+\.\d+)', line)
                if m:
                    res.append({'ip': m.group(1), 'label': name, 'desc': '', 'gw': False})
        if res:
            break
    return res


def candidate_ips():
    route = _route_ip()
    lst = _ifaces_windows() if IS_WIN else _ifaces_unix()
    if not lst:
        try:
            lst = [{'ip': ip, 'label': '', 'desc': '', 'gw': False}
                   for ip in socket.gethostbyname_ex(socket.gethostname())[2]]
        except Exception:
            lst = []
    if route and _usable(route) and not any(d['ip'] == route for d in lst):
        lst.append({'ip': route, 'label': '', 'desc': '', 'gw': True})
    seen, scored = set(), []
    for d in lst:
        ip = d['ip']
        if ip in seen or not _usable(ip):
            continue
        seen.add(ip)
        name = (d['label'] + ' ' + d['desc']).lower()
        s = 0
        if d['gw']:
            s += 100
        if ip == route:
            s += 40
        if any(k in name for k in _VIRT):
            s -= 300
        if any(k in name for k in ('wi-fi', 'wifi', 'wlan', 'wireless', '无线', 'en0', 'wl')):
            s += 20
        if ip.startswith('172.20.10.'):        # iPhone 个人热点
            s += 25
        elif ip.startswith('192.168.'):
            s += 15
        elif ip.startswith('10.'):
            s += 8
        elif re.match(r'172\.(1[6-9]|2\d|3[01])\.', ip):
            s += 3
        elif ip.startswith('100.'):
            s -= 20
        scored.append((s, ip, d['label']))
    scored.sort(key=lambda t: -t[0])
    return [{'ip': ip, 'label': lab} for _s, ip, lab in scored]


def phone_url(ip):
    return 'http://%s:%d/?k=%s' % (ip, PORT, STORE.token)


# ─────────────────────────── 电脑剪贴板 ───────────────────────────

_W = None


def _win():
    global _W
    if _W:
        return _W
    import ctypes
    from ctypes import wintypes as wt
    u = ctypes.WinDLL('user32', use_last_error=True)
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    s = ctypes.WinDLL('shell32', use_last_error=True)
    H = wt.HANDLE
    for fn, a, r in (
        (u.OpenClipboard, [wt.HWND], wt.BOOL),
        (u.CloseClipboard, [], wt.BOOL),
        (u.EmptyClipboard, [], wt.BOOL),
        (u.GetClipboardData, [wt.UINT], H),
        (u.SetClipboardData, [wt.UINT, H], H),
        (u.IsClipboardFormatAvailable, [wt.UINT], wt.BOOL),
        (u.RegisterClipboardFormatW, [wt.LPCWSTR], wt.UINT),
        (u.CreateWindowExW, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID], wt.HWND),
        (u.DestroyWindow, [wt.HWND], wt.BOOL),
        (u.MessageBoxW, [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT], ctypes.c_int),
        (k.GlobalAlloc, [wt.UINT, ctypes.c_size_t], H),
        (k.GlobalLock, [H], ctypes.c_void_p),
        (k.GlobalUnlock, [H], wt.BOOL),
        (k.GlobalSize, [H], ctypes.c_size_t),
        (k.GlobalFree, [H], H),
        (s.DragQueryFileW, [H, wt.UINT, wt.LPWSTR, wt.UINT], wt.UINT),
    ):
        fn.argtypes = a
        fn.restype = r
    _W = (ctypes, u, k, s)
    return _W


class _WinClipboard:
    """打开剪贴板（用一个隐藏窗口当所有者，否则 SetClipboardData 可能失败）"""

    def __enter__(self):
        _c, u, _k, _s = _win()
        self.hwnd = u.CreateWindowExW(0, 'STATIC', None, 0, 0, 0, 0, 0, None, None, None, None)
        for _ in range(40):
            if u.OpenClipboard(self.hwnd):
                return self
            time.sleep(0.05)
        if self.hwnd:
            u.DestroyWindow(self.hwnd)
        raise OSError('剪贴板正被其他程序占用')

    def __exit__(self, *a):
        _c, u, _k, _s = _win()
        u.CloseClipboard()
        if self.hwnd:
            u.DestroyWindow(self.hwnd)


def _win_clip_set_text(text):
    ctypes, u, k, _s = _win()
    data = text.encode('utf-16-le') + b'\x00\x00'
    with _WinClipboard():
        u.EmptyClipboard()
        h = k.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        if not h:
            raise MemoryError()
        p = k.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k.GlobalUnlock(h)
        if not u.SetClipboardData(13, h):  # CF_UNICODETEXT
            k.GlobalFree(h)
            raise ctypes.WinError(ctypes.get_last_error())


def _win_clip_read():
    ctypes, u, k, s = _win()
    CF_UNICODETEXT, CF_DIB, CF_HDROP = 13, 8, 15
    png_fmt = u.RegisterClipboardFormatW('PNG')
    with _WinClipboard():
        if u.IsClipboardFormatAvailable(CF_HDROP):          # 在资源管理器里“复制”的文件
            h = u.GetClipboardData(CF_HDROP)
            if h:
                paths = []
                for i in range(s.DragQueryFileW(h, 0xFFFFFFFF, None, 0)):
                    ln = s.DragQueryFileW(h, i, None, 0)
                    buf = ctypes.create_unicode_buffer(ln + 1)
                    s.DragQueryFileW(h, i, buf, ln + 1)
                    paths.append(buf.value)
                if paths:
                    return 'files', paths
        if u.IsClipboardFormatAvailable(CF_UNICODETEXT):
            h = u.GetClipboardData(CF_UNICODETEXT)
            if h:
                p = k.GlobalLock(h)
                try:
                    text = ctypes.wstring_at(p) if p else ''
                finally:
                    k.GlobalUnlock(h)
                if text.strip():
                    return 'text', text
        for fmt in (png_fmt, CF_DIB):                       # 截图 / 复制的图片
            if fmt and u.IsClipboardFormatAvailable(fmt):
                h = u.GetClipboardData(fmt)
                if not h:
                    continue
                size = k.GlobalSize(h)
                p = k.GlobalLock(h)
                try:
                    raw = ctypes.string_at(p, size) if p else b''
                finally:
                    k.GlobalUnlock(h)
                if fmt == CF_DIB:
                    raw = dib_to_png(raw)
                if raw:
                    return 'image', raw
    return None, None


def _run_in(cmd, text):
    env = dict(os.environ, LANG=os.environ.get('LANG') or 'en_US.UTF-8')
    subprocess.run(cmd, input=text.encode('utf-8'), check=True, timeout=5, env=env)


def _run_out(cmd):
    env = dict(os.environ, LANG=os.environ.get('LANG') or 'en_US.UTF-8')
    return subprocess.run(cmd, capture_output=True, timeout=5, env=env).stdout.decode('utf-8', 'replace')


def clip_set_text(text):
    if IS_WIN:
        return _win_clip_set_text(text)
    if IS_MAC:
        return _run_in(['pbcopy'], text)
    for cmd in (['wl-copy'], ['xclip', '-selection', 'clipboard'], ['xsel', '-b', '-i']):
        if shutil.which(cmd[0]):
            return _run_in(cmd, text)
    raise OSError('没有找到剪贴板工具（xclip / wl-copy）')


def clip_read_rich():
    """返回 ('files', [路径]) / ('text', 文字) / ('image', PNG 字节) / (None, None)"""
    if IS_WIN:
        return _win_clip_read()
    if IS_MAC:
        text = _run_out(['pbpaste'])
    else:
        text = ''
        for cmd in (['wl-paste', '-n'], ['xclip', '-selection', 'clipboard', '-o'], ['xsel', '-b', '-o']):
            if shutil.which(cmd[0]):
                text = _run_out(cmd)
                break
    return ('text', text) if text.strip() else (None, None)


def _msgbox(text, title='LanShare'):
    if IS_WIN:
        try:
            _c, u, _k, _s = _win()
            u.MessageBoxW(None, text, title, 0x40)
            return
        except Exception:
            pass
    try:
        print(text)
    except Exception:
        pass


# ─────────────────────────── 数据：记录列表 ───────────────────────────

class Store:
    def __init__(self, home, share_dir):
        self.home = home
        self.share_dir = os.path.abspath(os.path.expanduser(share_dir))
        os.makedirs(self.share_dir, exist_ok=True)
        self.outbox = os.path.join(home, 'outbox')   # 电脑通过网页发给手机的文件放这里
        os.makedirs(self.outbox, exist_ok=True)
        self.cfg_path = os.path.join(home, 'config.json')
        self.hist_path = os.path.join(home, 'history.json')
        self.cond = threading.Condition()
        self.cfg = load_config()
        items = load_json(self.hist_path, [])
        self.items = [i for i in items if isinstance(i, dict) and 'id' in i] if isinstance(items, list) else []
        self.rev = secrets.randbelow(10 ** 9) + 1

    @property
    def token(self):
        return self.cfg['token']

    def save_cfg(self):
        save_json(self.cfg_path, self.cfg)

    def _save(self):
        try:
            save_json(self.hist_path, self.items)
        except Exception as e:
            log('⚠ 保存记录失败：', e)

    def _changed(self):
        self.rev += 1
        self._save()
        self.cond.notify_all()

    def bump(self):
        with self.cond:
            self.rev += 1
            self.cond.notify_all()

    def wait(self, rev, timeout):
        with self.cond:
            self.cond.wait_for(lambda: self.rev != rev, timeout)

    @staticmethod
    def _new(kind, src, dev, **kw):
        it = {'id': secrets.token_hex(5), 'kind': kind, 'src': src, 'dev': dev, 't': int(time.time() * 1000)}
        it.update(kw)
        return it

    def add(self, it):
        with self.cond:
            self.items.append(it)
            while len(self.items) > MAX_ITEMS:
                self._drop(self.items.pop(0))
            self._changed()
        return it

    def add_text(self, text, src, dev):
        return self.add(self._new('link' if is_link(text) else 'text', src, dev, text=text))

    def add_file(self, path, src, dev):
        path = os.path.abspath(path)
        return self.add(self._new('file', src, dev, name=os.path.basename(path),
                                  size=os.path.getsize(path), path=path))

    def place_file(self, tmp, folder, name):
        with self.cond:
            path = unique_path(folder, name)
            os.replace(tmp, path)
        return path

    def _drop(self, it):
        p = it.get('path')
        if p and _inside(p, self.outbox):
            try:
                os.remove(p)
            except OSError:
                pass

    def delete(self, iid):
        with self.cond:
            for i, it in enumerate(self.items):
                if it['id'] == iid:
                    self._drop(self.items.pop(i))
                    self._changed()
                    return True
        return False

    def clear(self):
        with self.cond:
            for it in self.items:
                self._drop(it)
            self.items = []
            self._changed()

    def get(self, iid):
        with self.cond:
            for it in self.items:
                if it['id'] == iid:
                    return dict(it)
        return None

    @staticmethod
    def public(it):
        d = {k: v for k, v in it.items() if k != 'path'}
        if it.get('kind') == 'file':
            d['url'] = '/f/%s/%s' % (it['id'], urllib.parse.quote(it.get('name') or 'file'))
            if not os.path.exists(it.get('path') or ''):
                d['gone'] = True
        return d

    def snapshot(self):
        with self.cond:
            return self.rev, [self.public(i) for i in reversed(self.items)]


def on_phone_item(item):
    """手机发来东西时，电脑这边要做的事（复制到剪贴板 / 打开链接 / 打日志）"""
    def work():
        k = item['kind']
        if k in ('text', 'link'):
            t = item['text']
            log('📩 来自%s：%s' % (item.get('dev'), (t if len(t) <= 60 else t[:60] + '…').replace('\n', ' ')))
            if STORE.cfg.get('auto_copy'):
                try:
                    clip_set_text(t)
                    log('   已复制到电脑剪贴板')
                except Exception as e:
                    log('   复制到剪贴板失败：', e)
            if k == 'link' and STORE.cfg.get('auto_open'):
                webbrowser.open(t if re.match(r'https?://', t, re.I) else 'https://' + t)
        else:
            log('📥 收到文件：%s（%s）→ %s' % (item['name'], human_size(item.get('size')), item.get('path')))
    threading.Thread(target=work, daemon=True).start()


# ─────────────────────────── HTTP 服务 ───────────────────────────

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = not IS_WIN   # Windows 上开了这个会允许两个程序抢同一个端口
    request_queue_size = 64

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)   # 跳过 getfqdn()，Windows 上可能很慢
        self.server_name, self.server_port = self.server_address[:2]


class Handler(BaseHTTPRequestHandler):
    server_version = APP + '/' + VERSION
    sys_version = ''
    timeout = 120

    def log_message(self, fmt, *args):
        pass

    # ---------- 基础 ----------
    def _parse(self):
        u = urllib.parse.urlsplit(self.path)
        self.route = u.path
        self.q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}

    @property
    def is_local(self):
        ip = self.client_address[0]
        return ip in ('127.0.0.1', '::1') or ip.startswith('::ffff:127.')

    def _host_ok(self):
        # 本机访问时只认 localhost / 127.0.0.1，防止恶意网页用 DNS 重绑定偷密钥
        if not self.is_local:
            return True
        host = (self.headers.get('Host') or '').strip().lower()
        if host.startswith('['):
            name = host[1:host.find(']')] if ']' in host else host
        else:
            name = host.split(':')[0]
        return name in ('127.0.0.1', 'localhost', '::1', '')

    def _authed(self):
        tok = self.headers.get('X-Token') or self.q.get('k') or ''
        return bool(tok) and hmac.compare_digest(tok.encode(), STORE.token.encode())

    def _device(self):
        if self.is_local:
            return '电脑'
        ua = self.headers.get('User-Agent') or ''
        for key, name in (('iPhone', 'iPhone'), ('iPad', 'iPad'), ('Android', 'Android'),
                          ('Windows', 'Windows 电脑'), ('Macintosh', 'Mac')):
            if key in ua:
                return name
        if 'Darwin' in ua or 'CFNetwork' in ua:
            return 'iPhone 快捷指令'
        return '手机'

    def _send(self, code, body=b'', ctype='application/json; charset=utf-8', headers=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        h = {'Cache-Control': 'no-store'}
        h.update(headers or {})
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in h.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _err(self, code, msg):
        self._json({'ok': False, 'error': msg}, code)

    def _iter_body(self):
        if 'chunked' in (self.headers.get('Transfer-Encoding') or '').lower():
            while True:
                line = self.rfile.readline(65537)
                size = int(line.split(b';')[0].strip() or b'0', 16)
                if size == 0:
                    while self.rfile.readline(65537) not in (b'\r\n', b'\n', b''):
                        pass
                    return
                left = size
                while left:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise ConnectionError('连接中断')
                    left -= len(chunk)
                    yield chunk
                self.rfile.readline()
        else:
            left = int(self.headers.get('Content-Length') or 0)
            while left > 0:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    raise ConnectionError('连接中断')
                left -= len(chunk)
                yield chunk

    def _read_body(self, limit):
        buf = bytearray()
        for chunk in self._iter_body():
            buf += chunk
            if len(buf) > limit:
                raise ValueError('内容太大')
        return bytes(buf)

    def _json_body(self):
        try:
            obj = json.loads(self._read_body(MAX_TEXT * 4).decode('utf-8') or '{}')
        except ValueError:
            obj = {}
        return obj if isinstance(obj, dict) else {}

    def _dispatch(self, table, local_table):
        self._parse()
        try:
            if not self._host_ok():
                return self._err(403, 'bad host')
            h = table.get(self.route)
            if h is None and self.route.startswith('/f/') and self.command in ('GET', 'HEAD'):
                h = self._get_file
            if h is None and self.is_local:
                h = local_table.get(self.route)
            if h is None:
                return self._err(404, '没有这个地址')
            if h not in (self._get_page, self._get_icon, self._get_ping) and not self._authed():
                return self._err(401, '密钥不对：请用 iPhone 重新扫描电脑上的二维码')
            h()
        except (ConnectionError, socket.timeout, TimeoutError):
            pass
        except Exception as e:
            log('⚠ 出错：', repr(e))
            try:
                self._err(500, '出错了：%s' % e)
            except Exception:
                pass

    def do_GET(self):
        self._dispatch({'/': self._get_page, '/index.html': self._get_page, '/icon.png': self._get_icon,
                        '/api/ping': self._get_ping, '/api/state': self._get_state,
                        '/api/pc-clipboard': self._get_pc_clipboard},
                       {'/api/qr.svg': self._get_qr})

    def do_HEAD(self):
        self._dispatch({'/': self._get_page, '/icon.png': self._get_icon, '/api/ping': self._get_ping}, {})

    def do_POST(self):
        self._dispatch({'/api/text': self._post_text, '/api/upload': self._post_upload,
                        '/api/delete': self._post_delete, '/api/clear': self._post_clear,
                        '/api/pull-clipboard': self._post_pull_clipboard},
                       {'/api/settings': self._post_settings, '/api/reveal': self._post_reveal,
                        '/api/open-dir': self._post_open_dir, '/api/share-path': self._post_share_path})

    # ---------- GET ----------
    def _get_page(self):
        boot = {'pc': True, 'token': STORE.token} if self.is_local else {'pc': False}
        self._send(200, PAGE.replace('/*__BOOT__*/', 'window.__LS=%s;' % json.dumps(boot)),
                   'text/html; charset=utf-8')

    def _get_icon(self):
        self._send(200, icon_png(), 'image/png', {'Cache-Control': 'max-age=86400'})

    def _get_ping(self):
        self._json({'ok': True, 'app': APP, 'version': VERSION})

    def _get_state(self):
        try:
            rev = int(self.q.get('rev') or 0)
        except ValueError:
            rev = 0
        if self.q.get('wait') == '1':
            STORE.wait(rev, 20)   # 长轮询：有新内容立刻返回
        cur, items = STORE.snapshot()
        out = {'ok': True, 'rev': cur, 'items': items}
        if self.is_local:
            out['settings'] = {'auto_copy': bool(STORE.cfg.get('auto_copy')),
                               'auto_open': bool(STORE.cfg.get('auto_open'))}
            out['info'] = {'ips': NET_IPS, 'port': PORT, 'dir': STORE.share_dir}
        self._json(out)

    def _get_qr(self):
        ip = self.q.get('ip') or (NET_IPS[0]['ip'] if NET_IPS else '127.0.0.1')
        try:
            ipaddress.IPv4Address(ip)
        except ValueError:
            return self._err(400, 'bad ip')
        self._send(200, qr_svg(phone_url(ip)), 'image/svg+xml')

    def _stream_path(self, path, name, dl):
        try:
            size = os.path.getsize(path)
        except OSError:
            return self._err(404, '文件已经被移动或删除了')
        ctype = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        if ctype in ('text/html', 'application/xhtml+xml', 'image/svg+xml', 'text/xml', 'application/xml',
                     'application/javascript', 'text/javascript'):
            dl = True   # 网页类文件一律下载，不在浏览器里直接运行
        start, end, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)$', (self.headers.get('Range') or '').strip())
        if m and size > 0 and (m.group(1) or m.group(2)):
            a, b = m.groups()
            if a == '':
                start = max(0, size - int(b))
            else:
                start = int(a)
                end = min(int(b), size - 1) if b else size - 1
            if start > end or start >= size:
                self.send_response(416)
                self.send_header('Content-Range', 'bytes */%d' % size)
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            code = 206
        length = max(0, end - start + 1)
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(length))
        self.send_header('Accept-Ranges', 'bytes')
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, end, size))
        self.send_header('Content-Disposition', content_disposition(name, dl))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'private, max-age=3600')
        self.end_headers()
        if self.command == 'HEAD':
            return
        with open(path, 'rb') as f:
            f.seek(start)
            left = length
            while left > 0:
                chunk = f.read(min(left, 256 * 1024))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def _get_file(self):
        parts = self.route.split('/')
        it = STORE.get(parts[2] if len(parts) > 2 else '')
        if not it or it.get('kind') != 'file':
            return self._err(404, '找不到这个文件')
        self._stream_path(it['path'], it['name'], self.q.get('dl') == '1')

    def _get_pc_clipboard(self):
        """给 iPhone 快捷指令用：直接返回电脑剪贴板内容（文字 / 图片 / 第一个文件）"""
        kind, val = clip_read_rich()
        if kind == 'text':
            return self._send(200, val, 'text/plain; charset=utf-8')
        if kind == 'image':
            return self._send(200, val, 'image/png',
                              {'Content-Disposition': content_disposition('电脑剪贴板.png', False)})
        if kind == 'files':
            for p in val:
                if os.path.isfile(p):
                    return self._stream_path(p, os.path.basename(p), False)
            return self._send(200, '\n'.join(val), 'text/plain; charset=utf-8')
        self._send(200, '', 'text/plain; charset=utf-8')

    # ---------- POST ----------
    def _post_text(self):
        body = self._read_body(MAX_TEXT * 4).decode('utf-8', 'replace')
        ctype = (self.headers.get('Content-Type') or '').lower()
        text = None
        if 'json' in ctype or body.lstrip().startswith('{'):
            try:
                obj = json.loads(body)
                text = obj.get('text', '') if isinstance(obj, dict) else obj
            except ValueError:
                text = None
        if text is None and 'x-www-form-urlencoded' in ctype:
            text = urllib.parse.parse_qs(body).get('text', [''])[-1]
        if text is None:
            text = body
        if isinstance(text, list):
            text = '\n'.join(str(t) for t in text)
        elif not isinstance(text, str):
            text = json.dumps(text, ensure_ascii=False)
        if not text.strip() and self.q.get('text'):
            text = self.q['text']
        text = text.strip()
        if not text:
            return self._err(400, '内容是空的')
        if len(text) > MAX_TEXT:
            return self._err(413, '文字太长了')
        it = STORE.add_text(text, 'pc' if self.is_local else 'phone', self._device())
        if it['src'] == 'phone':
            on_phone_item(it)
        self._json({'ok': True, 'item': Store.public(it)})

    def _post_upload(self):
        src = 'pc' if self.is_local else 'phone'
        name = self.q.get('name') or urllib.parse.unquote(self.headers.get('X-Filename') or '')
        folder = STORE.outbox if src == 'pc' else STORE.share_dir
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.uploading-', suffix='.part', dir=folder)
        size, head = 0, b''
        try:
            with os.fdopen(fd, 'wb') as f:
                for chunk in self._iter_body():
                    if len(head) < 32:
                        head += chunk[:32]
                    f.write(chunk)
                    size += len(chunk)
            if size == 0:
                raise ValueError('空文件')
            final = STORE.place_file(tmp, folder, finalize_name(name, head, self.headers.get('Content-Type'), src))
            if not IS_WIN:
                os.chmod(final, 0o644)   # mkstemp 默认只有自己能读
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        it = STORE.add_file(final, src, self._device())
        if src == 'phone':
            on_phone_item(it)
        self._json({'ok': True, 'item': Store.public(it)})

    def _post_delete(self):
        STORE.delete(str(self._json_body().get('id', '')))
        self._json({'ok': True})

    def _post_clear(self):
        STORE.clear()
        self._json({'ok': True})

    def _post_pull_clipboard(self):
        """把电脑剪贴板（文字 / 截图 / 复制的文件）放进记录，手机就能拿到"""
        try:
            kind, val = clip_read_rich()
        except Exception as e:
            return self._err(500, '读取电脑剪贴板失败：%s' % e)
        dev = '电脑剪贴板'
        if kind == 'files':
            n = 0
            for p in val:
                if os.path.isdir(p):
                    STORE.add_file(zip_dir(p, STORE.outbox), 'pc', dev)
                    n += 1
                elif os.path.isfile(p):
                    STORE.add_file(p, 'pc', dev)
                    n += 1
            return self._json({'ok': True, 'kind': 'files', 'count': n})
        if kind == 'image':
            path = unique_path(STORE.outbox, '截图_%s.png' % time.strftime('%Y%m%d_%H%M%S'))
            with open(path, 'wb') as f:
                f.write(val)
            STORE.add_file(path, 'pc', dev)
            return self._json({'ok': True, 'kind': 'image'})
        if kind == 'text':
            STORE.add_text(val.strip(), 'pc', dev)
            return self._json({'ok': True, 'kind': 'text'})
        self._json({'ok': False, 'error': '电脑剪贴板是空的'})

    def _post_settings(self):
        obj = self._json_body()
        for k in ('auto_copy', 'auto_open'):
            if k in obj:
                STORE.cfg[k] = bool(obj[k])
        STORE.save_cfg()
        self._json({'ok': True})

    def _post_reveal(self):
        it = STORE.get(str(self._json_body().get('id', '')))
        if not it or not it.get('path') or not os.path.exists(it['path']):
            return self._err(404, '文件已经不在了')
        reveal(it['path'])
        self._json({'ok': True})

    def _post_open_dir(self):
        open_folder(STORE.share_dir)
        self._json({'ok': True})

    def _post_share_path(self):
        n = 0
        for p in self._json_body().get('paths') or []:
            p = os.path.abspath(str(p))
            if os.path.isdir(p):
                STORE.add_file(zip_dir(p, STORE.outbox), 'pc', '电脑')
                n += 1
            elif os.path.isfile(p):
                STORE.add_file(p, 'pc', '电脑')
                n += 1
        self._json({'ok': True, 'count': n})


# ─────────────────────────── 网页（手机和电脑共用） ───────────────────────────

PAGE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="format-detection" content="telephone=no">
<meta name="apple-mobile-web-app-title" content="互传">
<meta name="theme-color" content="#2563eb">
<link rel="icon" href="/icon.png">
<link rel="apple-touch-icon" href="/icon.png">
<title>LanShare 互传</title>
<style>
:root{--bg:#f4f5f7;--bar:rgba(244,245,247,.86);--card:#fff;--text:#0f172a;--muted:#64748b;--line:#e2e8f0;--chip:#f1f5f9;--accent:#2563eb;--phone:#0ea5e9;--pc:#8b5cf6;--ok:#16a34a;--bad:#dc2626}
@media (prefers-color-scheme:dark){:root{--bg:#0b0e14;--bar:rgba(11,14,20,.86);--card:#141822;--text:#e2e8f0;--muted:#94a3b8;--line:#232938;--chip:#1c2230;--accent:#3b82f6}}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei UI","Microsoft YaHei","Segoe UI",sans-serif;padding-bottom:env(safe-area-inset-bottom)}
a{color:var(--accent);text-decoration:none}
code{font:12px/1.45 ui-monospace,SFMono-Regular,Consolas,monospace;word-break:break-all}
.top{position:sticky;top:0;z-index:10;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:calc(10px + env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) 10px max(16px,env(safe-area-inset-left));background:var(--bar);-webkit-backdrop-filter:saturate(1.6) blur(14px);backdrop-filter:saturate(1.6) blur(14px);border-bottom:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:8px;font-size:17px}
.brand img{width:26px;height:26px;border-radius:7px}
.sub{color:var(--muted);font-size:13px}
.status{display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--muted);white-space:nowrap}
.status i{width:8px;height:8px;border-radius:50%;background:#cbd5e1}
.status.ok i{background:var(--ok);box-shadow:0 0 0 3px rgba(22,163,74,.18)}
.status.bad i{background:var(--bad)}
.wrap{max-width:1100px;margin:0 auto;padding:16px max(16px,env(safe-area-inset-right)) 32px max(16px,env(safe-area-inset-left));display:grid;gap:16px}
.is-pc .wrap{grid-template-columns:minmax(0,1fr) 300px;align-items:start}
@media (max-width:820px){.is-pc .wrap{grid-template-columns:minmax(0,1fr)}.is-pc .side{order:-1;position:static}}
.side{position:sticky;top:70px;display:grid;gap:16px}
.mainc{min-width:0;display:grid;gap:12px;align-content:start}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:14px 16px}
.card h3{margin:0 0 10px;font-size:15px}
.composer textarea{display:block;width:100%;min-height:72px;border:0;outline:0;resize:vertical;background:transparent;color:inherit;font:inherit;font-size:16px;padding:0}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px}
.row .primary{margin-left:auto}
.is-phone .row{gap:6px}
.is-phone .row .btn{padding:8px 10px}
.is-phone .row .primary{padding:8px 16px}
@media (max-width:380px){.sub{display:none}}
.btn{-webkit-appearance:none;appearance:none;display:inline-flex;align-items:center;justify-content:center;gap:5px;border:1px solid var(--line);background:var(--chip);color:var(--text);border-radius:10px;padding:8px 12px;font:inherit;font-size:14px;line-height:1.2;cursor:pointer;white-space:nowrap;text-decoration:none;-webkit-user-select:none;user-select:none;touch-action:manipulation}
.btn:hover{filter:brightness(.97)}
.btn:active{transform:scale(.97)}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600;padding:8px 20px}
.btn[disabled]{opacity:.55;pointer-events:none}
.linkbtn{border:0;background:none;color:var(--accent);font:inherit;font-size:13px;cursor:pointer;padding:2px 4px}
.hint{color:var(--muted);font-size:12.5px;margin:8px 0 0}
.feedhead{display:flex;align-items:center;gap:10px;padding:2px 4px}
.feedhead b{font-size:14px}
.feedhead .hint{margin:0}
.feedhead .linkbtn{margin-left:auto}
.feed{list-style:none;margin:0;padding:0;display:grid;gap:10px}
.item{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--pc);border-radius:14px;padding:10px 12px 12px;min-width:0}
.item.phone{border-left-color:var(--phone)}
.item.flash{animation:flash 1.8s ease}
@keyframes flash{0%{box-shadow:0 0 0 3px rgba(37,99,235,.5)}100%{box-shadow:0 0 0 0 rgba(37,99,235,0)}}
.meta{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--muted)}
.meta .who{font-weight:600;color:var(--text);opacity:.8}
.x{margin-left:auto;border:0;background:none;color:var(--muted);font-size:14px;cursor:pointer;padding:2px 6px;border-radius:6px}
.x:hover{background:var(--chip)}
.txt{white-space:pre-wrap;word-break:break-word;overflow-wrap:anywhere;margin:6px 0 0;-webkit-user-select:text;user-select:text}
.txt.clamp{display:-webkit-box;-webkit-line-clamp:8;-webkit-box-orient:vertical;overflow:hidden}
.lnk{display:block;margin-top:6px;word-break:break-all}
.thumb{display:block;margin-top:8px;max-width:100%;max-height:280px;border-radius:10px;background:var(--chip);cursor:zoom-in}
.file{display:flex;align-items:center;gap:10px;margin-top:8px;min-width:0}
.ficon{flex:none;width:40px;height:40px;border-radius:10px;background:var(--chip);display:grid;place-items:center;font-size:20px}
.fname{font-weight:600;word-break:break-all;font-size:14px}
.fsize{color:var(--muted);font-size:12px}
.acts{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}
.acts .btn{padding:6px 11px;font-size:13px}
.empty{text-align:center;color:var(--muted);padding:28px 0;font-size:14px}
.up{margin-top:10px;font-size:13px}
.upn{display:flex;justify-content:space-between;gap:8px}
.upn span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pct{color:var(--muted);flex:none}
.bar{height:6px;background:var(--chip);border-radius:3px;overflow:hidden;margin-top:4px}
.bar i{display:block;height:100%;width:0;background:var(--accent);transition:width .15s}
.up.err .pct{color:var(--bad)}
.qrcard{text-align:center}
.qr{background:#fff;border-radius:12px;padding:8px;margin:0 auto 10px;width:216px;height:216px;display:grid;place-items:center}
.qr img{width:200px;height:200px}
.qr p{color:#64748b;font-size:13px;margin:0 10px}
select{width:100%;font:inherit;font-size:13px;padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--chip);color:var(--text)}
.url{display:flex;flex-direction:column;align-items:center;gap:2px;margin-top:8px}
.url code{color:var(--muted)}
.chk{display:flex;gap:8px;align-items:flex-start;font-size:14px;margin:6px 0;cursor:pointer}
.chk input{margin-top:4px}
.drop{position:fixed;inset:0;z-index:50;display:none;place-items:center;background:rgba(37,99,235,.12);border:3px dashed var(--accent);font-size:22px;font-weight:600;color:var(--accent);pointer-events:none}
.drop.on{display:grid}
.drop div{background:var(--card);padding:18px 28px;border-radius:16px;box-shadow:0 10px 30px rgba(0,0,0,.15)}
.toast{position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom));transform:translate(-50%,20px);opacity:0;pointer-events:none;z-index:60;background:#0f172a;color:#fff;padding:10px 16px;border-radius:12px;font-size:14px;transition:.2s;max-width:90vw;text-align:center}
.toast.show{opacity:1;transform:translate(-50%,0)}
.toast.bad{background:var(--bad)}
.sc summary{cursor:pointer;font-weight:600;font-size:14px}
.sc ol{margin:8px 0 0;padding-left:20px;font-size:13px;color:var(--muted)}
.scrow{display:grid;gap:4px;margin-top:12px;padding-top:12px;border-top:1px solid var(--line)}
.scrow b{font-size:14px}
.scrow .btn{justify-self:start;padding:5px 10px;font-size:13px}
.noauth{max-width:420px;margin:40px auto;text-align:center}
.is-pc .phone-only,.is-phone .pc-only{display:none!important}
</style>
</head>
<body>
<header class="top">
  <div class="brand"><img src="/icon.png" alt=""><b>LanShare</b><span class="sub">iPhone ⇄ 电脑</span></div>
  <div class="status" id="status"><i></i><span>连接中…</span></div>
</header>

<main class="wrap" id="app">
  <section class="mainc">
    <div class="card composer">
      <textarea id="txt" rows="3" placeholder="粘贴链接或输入文字…" enterkeyhint="send"></textarea>
      <div class="row">
        <button class="btn" id="btnFile" type="button">📎 <span class="pc-only">选文件</span><span class="phone-only">照片/文件</span></button>
        <button class="btn" id="btnPull" type="button">📋 <span class="phone-only">取电脑剪贴板</span><span class="pc-only">发送剪贴板</span></button>
        <button class="btn primary" id="btnSend" type="button">发送</button>
      </div>
      <p class="hint pc-only">回车发送，Shift+回车换行 · 文件可以直接拖进窗口 · Ctrl+V 可粘贴截图或文件</p>
      <input id="file" type="file" multiple hidden>
      <div id="uploads"></div>
    </div>

    <div class="feedhead"><b>记录</b><span class="hint phone-only">长按图片 →「存储到照片」</span><button class="linkbtn" id="btnClear" type="button">清空</button></div>
    <ul class="feed" id="feed"></ul>
    <div class="empty" id="empty">还没有内容，发一条试试 👆</div>

    <details class="card phone-only sc">
      <summary>⚡ 在任意 App 里一键发到电脑（快捷指令）</summary>
      <ol>
        <li>打开「快捷指令」App → 右上角 ＋ 新建</li>
        <li>添加操作「获取 URL 的内容」，URL 填下面复制的地址，展开后把「方法」改成对应的方式</li>
        <li>点快捷指令名称旁的 ⓘ → 打开「在共享表单中显示」</li>
      </ol>
      <div class="scrow"><b>发链接 / 文字到电脑</b><span class="hint">方法 POST · 请求体 JSON · 添加字段 文本：键 text，值选「快捷指令输入」</span><code id="scText"></code><button class="btn" data-copy="scText" type="button">复制地址</button></div>
      <div class="scrow"><b>发照片 / 文件到电脑</b><span class="hint">先加「对每一项重复」，在里面放「获取 URL 的内容」：方法 POST · 请求体 文件 · 文件选「重复项目」</span><code id="scFile"></code><button class="btn" data-copy="scFile" type="button">复制地址</button></div>
      <div class="scrow"><b>拿电脑剪贴板到手机</b><span class="hint">方法 GET，后面再加一个「拷贝至剪贴板」</span><code id="scClip"></code><button class="btn" data-copy="scClip" type="button">复制地址</button></div>
    </details>
  </section>

  <aside class="side pc-only">
    <div class="card qrcard">
      <h3>用 iPhone 扫码连接</h3>
      <div class="qr" id="qr"></div>
      <select id="ipSel" title="如果手机打不开，换一个地址再扫"></select>
      <div class="url"><code id="phoneUrl"></code><button class="linkbtn" id="btnCopyUrl" type="button">复制链接</button></div>
      <p class="hint">手机和电脑连同一个 Wi-Fi，打开 iPhone 相机对准二维码，点弹出的链接。在 Safari 里「分享 → 添加到主屏幕」，以后一点就开。</p>
    </div>
    <div class="card">
      <h3>手机发来内容时</h3>
      <label class="chk"><input type="checkbox" id="optCopy"> 文字/链接自动复制到电脑剪贴板</label>
      <label class="chk"><input type="checkbox" id="optOpen"> 链接自动在电脑浏览器打开</label>
      <label class="chk"><input type="checkbox" id="optNotify"> 弹出桌面通知</label>
      <p class="hint">手机发来的文件保存在<br><code id="saveDir"></code><br><button class="linkbtn" id="btnOpenDir" type="button">打开文件夹</button></p>
    </div>
  </aside>
</main>

<div class="card noauth" id="noauth" hidden>
  <h3>需要重新连接</h3>
  <p class="hint">请在电脑上打开 LanShare，用 iPhone 相机扫描页面上的二维码。</p>
</div>
<div class="drop" id="drop"><div>松开鼠标，发送到手机</div></div>
<div class="toast" id="toast"></div>

<script>
(function () {
'use strict';
/*__BOOT__*/
const B = window.__LS || {};
const isPC = !!B.pc;
const $ = s => document.querySelector(s);
document.documentElement.classList.add(isPC ? 'is-pc' : 'is-phone');

let token = B.token || '';
if (!isPC) {
  const k = new URLSearchParams(location.search).get('k');
  try { if (k) localStorage.setItem('ls_token', k); token = k || localStorage.getItem('ls_token') || ''; }
  catch (e) { token = k || ''; }
}

const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const URL_RE = /\bhttps?:\/\/[^\s<>"'，。！？、；：（）【】《》「」]+/gi;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const post = obj => ({method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(obj || {})});

function linkify(t) {
  let out = '', last = 0;
  t.replace(URL_RE, (m, i) => {
    out += esc(t.slice(last, i)) + '<a href="' + esc(m) + '" target="_blank" rel="noopener">' + esc(m) + '</a>';
    last = i + m.length; return m;
  });
  return out + esc(t.slice(last));
}
function fmtSize(n) {
  n = +n || 0; if (n < 1024) return n + ' B';
  const u = ['KB', 'MB', 'GB', 'TB']; let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
  return (n >= 100 ? n.toFixed(0) : n.toFixed(1)) + ' ' + u[i];
}
function fmtTime(t) {
  const d = new Date(t), now = new Date(), p = x => String(x).padStart(2, '0');
  const hm = p(d.getHours()) + ':' + p(d.getMinutes());
  return d.toDateString() === now.toDateString() ? hm : (d.getMonth() + 1) + '/' + d.getDate() + ' ' + hm;
}
function ficon(name) {
  const e = (name.split('.').pop() || '').toLowerCase();
  if (/^(jpe?g|png|gif|webp|heic|heif|bmp|tiff?)$/.test(e)) return '🖼️';
  if (/^(mp4|mov|m4v|avi|mkv|webm)$/.test(e)) return '🎬';
  if (/^(mp3|m4a|wav|aac|flac|ogg)$/.test(e)) return '🎵';
  if (e === 'pdf') return '📕';
  if (/^(zip|rar|7z|gz|tar)$/.test(e)) return '🗜️';
  if (/^(xlsx?|csv|numbers)$/.test(e)) return '📊';
  if (/^(pptx?|key)$/.test(e)) return '📽️';
  if (/^(docx?|pages|rtf|txt|md)$/.test(e)) return '📄';
  return '📦';
}
const isImg = n => /\.(jpe?g|png|gif|webp|heic|heif|bmp)$/i.test(n);
const fileUrl = (it, dl) => it.url + '?k=' + encodeURIComponent(token) + (dl ? '&dl=1' : '');

let toastT;
function toast(msg, bad) {
  const t = $('#toast'); t.textContent = msg; t.className = 'toast show' + (bad ? ' bad' : '');
  clearTimeout(toastT); toastT = setTimeout(() => { t.className = 'toast'; }, 2400);
}
const showErr = e => toast((e && e.message) || '出错了', true);

function setOnline(ok) {
  const s = $('#status'); s.classList.toggle('ok', ok); s.classList.toggle('bad', !ok);
  s.querySelector('span').textContent = ok ? (isPC ? '运行中' : '已连接电脑') : '连不上电脑，重试中…';
}
function noAuth() { $('#app').hidden = true; $('#noauth').hidden = false; $('#status').hidden = true; }

async function api(path, opts) {
  opts = opts || {};
  opts.headers = Object.assign({'X-Token': token}, opts.headers || {});
  const r = await fetch(path, opts);
  let j = {}; try { j = await r.json(); } catch (e) {}
  if (!r.ok || j.ok === false) { const err = new Error(j.error || ('HTTP ' + r.status)); err.status = r.status; throw err; }
  return j;
}

function copyText(t) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(t).then(() => toast('已复制'), () => legacyCopy(t));
  } else legacyCopy(t);
}
function legacyCopy(t) {
  // iPhone 上用 http 访问时没有 navigator.clipboard，只能用老办法
  const ta = document.createElement('textarea');
  ta.value = t; ta.setAttribute('readonly', '');
  ta.style.cssText = 'position:fixed;top:0;left:-9999px;font-size:16px';
  document.body.appendChild(ta);
  ta.select(); ta.setSelectionRange(0, t.length);
  let ok = false; try { ok = document.execCommand('copy'); } catch (e) {}
  ta.remove(); try { getSelection().removeAllRanges(); } catch (e) {}
  toast(ok ? '已复制' : '复制失败，请长按文字手动复制', !ok);
}

// ---------- 记录列表 ----------
let items = [], rev = 0, loaded = false, unread = 0, ctrl = null, quick = true;

function itemHTML(it) {
  const who = it.src === 'phone' ? '📱 ' + esc(it.dev || '手机') : '💻 ' + esc(it.dev || '电脑');
  let body = '', acts = '';
  if (it.kind === 'link') {
    const href = /^https?:/i.test(it.text) ? it.text : 'https://' + it.text;
    body = '<a class="lnk" href="' + esc(href) + '" target="_blank" rel="noopener">' + esc(it.text) + '</a>';
    acts = '<a class="btn" href="' + esc(href) + '" target="_blank" rel="noopener">↗ 打开</a><button class="btn" data-act="copy" type="button">复制</button>';
  } else if (it.kind === 'text') {
    const long = it.text.length > 400 || it.text.split('\n').length > 8;
    body = '<div class="txt' + (long ? ' clamp' : '') + '">' + linkify(it.text) + '</div>';
    acts = '<button class="btn" data-act="copy" type="button">复制</button>';
    if (long) acts += '<button class="btn" data-act="more" type="button">展开</button>';
    const m = it.text.match(URL_RE);
    if (m) acts += '<a class="btn" href="' + esc(m[0]) + '" target="_blank" rel="noopener">↗ 打开链接</a>';
  } else {
    const u = fileUrl(it, false), d = fileUrl(it, true);
    if (isImg(it.name) && !it.gone) body += '<img class="thumb" loading="lazy" src="' + esc(u) + '" alt="" data-act="view" onerror="this.remove()">';
    body += '<div class="file"><div class="ficon">' + ficon(it.name) + '</div><div><div class="fname">' + esc(it.name) +
      '</div><div class="fsize">' + fmtSize(it.size) + (it.gone ? ' · 文件已不在原来的位置' : '') + '</div></div></div>';
    if (!it.gone) {
      acts = '<a class="btn" href="' + esc(d) + '" download>⬇ 下载</a><a class="btn" href="' + esc(u) + '" target="_blank">打开</a>';
      if (isPC) acts += '<button class="btn" data-act="reveal" type="button">📂 在文件夹中显示</button>';
    }
  }
  return '<li class="item ' + (it.src === 'phone' ? 'phone' : 'pc') + '" data-id="' + esc(it.id) + '"><div class="meta"><span class="who">' + who +
    '</span><span>' + fmtTime(it.t) + '</span><button class="x" data-act="del" type="button" title="删除记录">✕</button></div>' +
    body + (acts ? '<div class="acts">' + acts + '</div>' : '') + '</li>';
}

function render() {
  const feed = $('#feed'), old = new Map();
  for (const li of Array.from(feed.children)) old.set(li.dataset.key, li);
  const list = items.map(it => {
    const key = it.id + (it.gone ? '-g' : '');
    let li = old.get(key);
    if (li) old.delete(key);
    else {
      const t = document.createElement('template'); t.innerHTML = itemHTML(it).trim();
      li = t.content.firstChild; li.dataset.key = key;
    }
    return li;
  });
  old.forEach(li => li.remove());
  list.forEach((li, i) => { if (feed.children[i] !== li) feed.insertBefore(li, feed.children[i] || null); });
  $('#empty').hidden = items.length > 0;
}

function onItems(list) {
  const known = new Set(items.map(x => x.id)), mine = isPC ? 'pc' : 'phone';
  const fresh = loaded ? list.filter(x => !known.has(x.id) && x.src !== mine) : [];
  items = list; loaded = true; render();
  if (fresh.length) notifyNew(fresh);
}

function notifyNew(list) {
  list.forEach(it => { const li = document.querySelector('.item[data-id="' + it.id + '"]'); if (li) li.classList.add('flash'); });
  if (document.hidden || !document.hasFocus()) { unread += list.length; document.title = '(' + unread + ') LanShare 互传'; }
  if (isPC && localStorage.getItem('ls_notify') === '1' && 'Notification' in window && Notification.permission === 'granted' && !document.hasFocus()) {
    const it = list[0];
    try {
      const n = new Notification('来自 ' + (it.dev || '手机'), {body: it.kind === 'file' ? '📎 ' + it.name : it.text.slice(0, 140), icon: '/icon.png', tag: it.id});
      n.onclick = () => { window.focus(); n.close(); };
    } catch (e) {}
  }
}

async function loop() {
  for (;;) {
    const c = ctrl = new AbortController();
    const timer = setTimeout(() => c.abort(), 32000);
    try {
      const j = await api('/api/state?rev=' + rev + '&wait=' + (quick ? 0 : 1), {signal: c.signal});
      setOnline(true);
      if (j.rev !== rev) { rev = j.rev; onItems(j.items || []); }
      if (isPC) applyPC(j);
      quick = false;
    } catch (e) {
      if (e && e.status === 401) { noAuth(); return; }
      if (e && e.name === 'AbortError') { quick = true; continue; }
      setOnline(false); quick = true;
      await sleep(2000);
    } finally { clearTimeout(timer); }
  }
}
function kick() { quick = true; if (ctrl) ctrl.abort(); }

// ---------- 发送 ----------
async function sendText() {
  const ta = $('#txt'), t = ta.value;
  if (!t.trim()) { ta.focus(); return; }
  const b = $('#btnSend'); b.disabled = true;
  try { await api('/api/text', post({text: t})); ta.value = ''; toast(isPC ? '已发到手机' : '已发到电脑'); kick(); }
  catch (e) { showErr(e); }
  finally { b.disabled = false; }
}

function uploadOne(f) {
  return new Promise(resolve => {
    const row = document.createElement('div'); row.className = 'up';
    row.innerHTML = '<div class="upn"><span></span><span class="pct">准备中…</span></div><div class="bar"><i></i></div>';
    row.querySelector('span').textContent = f.name || '文件';
    $('#uploads').appendChild(row);
    const bar = row.querySelector('.bar i'), pct = row.querySelector('.pct'), t0 = Date.now();
    const fail = msg => { row.classList.add('err'); pct.textContent = msg; setTimeout(() => row.remove(), 8000); resolve(false); };
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/upload?name=' + encodeURIComponent(f.name || ''));
    xhr.setRequestHeader('X-Token', token);
    xhr.upload.onprogress = e => {
      if (!e.lengthComputable) return;
      const p = e.loaded / e.total, sp = e.loaded / Math.max(0.3, (Date.now() - t0) / 1000);
      bar.style.width = (p * 100).toFixed(1) + '%';
      pct.textContent = Math.round(p * 100) + '% · ' + fmtSize(sp) + '/s';
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) { row.remove(); kick(); resolve(true); }
      else { let m = '上传失败'; try { m = JSON.parse(xhr.responseText).error || m; } catch (e) {} fail(m); }
    };
    xhr.onerror = () => fail('网络中断，上传失败（上传时请保持页面在前台）');
    xhr.send(f);
  });
}
async function uploadFiles(list) {
  const files = Array.from(list || []); let ok = 0;
  for (const f of files) if (await uploadOne(f)) ok++;
  if (ok) toast((isPC ? '已发到手机：' : '已发到电脑：') + ok + ' 个文件');
}

// ---------- 电脑端：二维码 / 设置 ----------
let ipsKey = '', curPort = location.port || 80;
function applyPC(j) {
  if (j.settings) { $('#optCopy').checked = !!j.settings.auto_copy; $('#optOpen').checked = !!j.settings.auto_open; }
  const info = j.info; if (!info) return;
  $('#saveDir').textContent = info.dir;
  const key = JSON.stringify(info.ips) + info.port;
  if (key === ipsKey) return;
  ipsKey = key; curPort = info.port;
  const sel = $('#ipSel'); let saved = ''; try { saved = localStorage.getItem('ls_ip') || ''; } catch (e) {}
  sel.innerHTML = info.ips.length
    ? info.ips.map(x => '<option value="' + esc(x.ip) + '">' + esc(x.ip) + (x.label ? '  ·  ' + esc(x.label) : '') + '</option>').join('')
    : '<option value="">没找到局域网地址</option>';
  if (saved && info.ips.some(x => x.ip === saved)) sel.value = saved;
  updateQR();
}
function updateQR() {
  const ip = $('#ipSel').value;
  if (!ip) { $('#qr').innerHTML = '<p>没找到局域网 IP，请确认电脑已连上 Wi-Fi</p>'; $('#phoneUrl').textContent = ''; return; }
  $('#phoneUrl').textContent = 'http://' + ip + ':' + curPort + '/?k=' + token;
  $('#qr').innerHTML = '<img alt="二维码" src="/api/qr.svg?k=' + encodeURIComponent(token) + '&ip=' + encodeURIComponent(ip) + '">';
}

// ---------- 事件 ----------
function bind() {
  $('#btnSend').onclick = sendText;
  $('#txt').addEventListener('keydown', e => {
    if (isPC && e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); sendText(); }
  });
  $('#btnFile').onclick = () => $('#file').click();
  $('#file').onchange = e => { const fs = Array.from(e.target.files || []); e.target.value = ''; uploadFiles(fs); };
  $('#btnPull').onclick = async () => {
    const b = $('#btnPull'); b.disabled = true;
    try { await api('/api/pull-clipboard', post({})); toast(isPC ? '已把剪贴板发给手机' : '已取到电脑剪贴板'); kick(); }
    catch (e) { showErr(e); } finally { b.disabled = false; }
  };
  $('#btnClear').onclick = () => {
    if (!items.length) return;
    if (!confirm('清空所有记录？（不会删除电脑上已经保存的文件）')) return;
    api('/api/clear', post({})).then(kick).catch(showErr);
  };
  $('#feed').addEventListener('click', e => {
    const b = e.target.closest('[data-act]'); if (!b) return;
    const li = b.closest('.item'), id = li && li.dataset.id, it = items.find(x => x.id === id); if (!it) return;
    const act = b.dataset.act;
    if (act === 'copy') copyText(it.text);
    else if (act === 'more') { const c = li.querySelector('.txt').classList.toggle('clamp'); b.textContent = c ? '展开' : '收起'; }
    else if (act === 'view') window.open(fileUrl(it, false), '_blank');
    else if (act === 'del') { li.style.opacity = '.35'; api('/api/delete', post({id})).then(kick).catch(e => { li.style.opacity = ''; showErr(e); }); }
    else if (act === 'reveal') api('/api/reveal', post({id})).catch(showErr);
  });
  document.addEventListener('click', e => { const b = e.target.closest('[data-copy]'); if (b) copyText($('#' + b.dataset.copy).textContent); });
  const resetTitle = () => { unread = 0; document.title = 'LanShare 互传'; };
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { resetTitle(); kick(); } });
  window.addEventListener('focus', resetTitle);
  window.addEventListener('pageshow', e => { if (e.persisted) kick(); });

  if (!isPC) {
    const base = location.origin, k = encodeURIComponent(token);
    $('#scText').textContent = base + '/api/text?k=' + k;
    $('#scFile').textContent = base + '/api/upload?k=' + k;
    $('#scClip').textContent = base + '/api/pc-clipboard?k=' + k;
    return;
  }
  $('#ipSel').onchange = () => { try { localStorage.setItem('ls_ip', $('#ipSel').value); } catch (e) {} updateQR(); };
  $('#btnCopyUrl').onclick = () => copyText($('#phoneUrl').textContent);
  const saveSettings = () => api('/api/settings', post({auto_copy: $('#optCopy').checked, auto_open: $('#optOpen').checked})).then(() => toast('已保存')).catch(showErr);
  $('#optCopy').onchange = saveSettings; $('#optOpen').onchange = saveSettings;
  const n = $('#optNotify');
  n.checked = localStorage.getItem('ls_notify') === '1' && 'Notification' in window && Notification.permission === 'granted';
  n.onchange = async () => {
    if (n.checked) {
      if (!('Notification' in window)) { n.checked = false; return toast('这个浏览器不支持通知', true); }
      const p = await Notification.requestPermission();
      if (p !== 'granted') { n.checked = false; return toast('浏览器没有允许通知', true); }
    }
    try { localStorage.setItem('ls_notify', n.checked ? '1' : '0'); } catch (e) {}
  };
  $('#btnOpenDir').onclick = () => api('/api/open-dir', post({})).catch(showErr);

  const drop = $('#drop'); let depth = 0;
  const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).indexOf('Files') >= 0;
  addEventListener('dragenter', e => { if (hasFiles(e)) { depth++; drop.classList.add('on'); e.preventDefault(); } });
  addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; drop.classList.remove('on'); } });
  addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
  addEventListener('drop', e => {
    depth = 0; drop.classList.remove('on');
    if (hasFiles(e)) { e.preventDefault(); uploadFiles(e.dataTransfer.files); }
  });
  addEventListener('paste', e => {
    const cd = e.clipboardData; if (!cd) return;
    if (cd.files && cd.files.length) { e.preventDefault(); uploadFiles(cd.files); return; }
    const ta = $('#txt');
    if (e.target !== ta) { const t = cd.getData('text'); if (t) { e.preventDefault(); ta.value = t; ta.focus(); } }
  });
}

if (!token) { noAuth(); return; }
bind();
loop();
})();
</script>
</body>
</html>
'''


# ─────────────────────────── 命令 ───────────────────────────

def _opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 不走系统代理


def _ping(port):
    try:
        with _opener().open('http://127.0.0.1:%d/api/ping' % port, timeout=1.5) as r:
            return json.loads(r.read().decode('utf-8')).get('app') == APP
    except Exception:
        return False


def _local_api(path, obj=None, timeout=60):
    cfg = load_config()
    url = 'http://127.0.0.1:%d%s' % (int(cfg.get('port') or DEFAULT_PORT), path)
    data = json.dumps(obj).encode('utf-8') if obj is not None else None
    req = urllib.request.Request(url, data=data, headers={'X-Token': cfg['token'], 'Content-Type': 'application/json'})
    with _opener().open(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8') or '{}')


def cmd_send(args):
    gui = sys.stdout is None    # 用 pythonw 运行（右键“发送到”）时没有控制台

    def say(msg, err=False):
        if gui:
            if err:
                _msgbox(msg)
        else:
            print(msg)

    if not args and sys.stdin is not None and not sys.stdin.isatty():
        args = [sys.stdin.read()]
    if not args:
        say('用法：python lanshare.py send <文件或文字>...')
        return 2
    cfg = load_config()
    if not _ping(int(cfg.get('port') or DEFAULT_PORT)):
        say('LanShare 没有在运行。\n请先双击“启动LanShare.bat”（或运行 python lanshare.py），再发送。', True)
        return 1
    paths = [os.path.abspath(a) for a in args if os.path.exists(a)]
    texts = [a for a in args if not os.path.exists(a)]
    try:
        if paths:
            r = _local_api('/api/share-path', {'paths': paths}, timeout=900)
            say('已发送 %d 个文件，在手机上的 LanShare 页面里就能看到' % r.get('count', 0))
        if texts:
            _local_api('/api/text', {'text': ' '.join(texts)})
            say('已发送文字')
    except Exception as e:
        say('发送失败：%s' % e, True)
        return 1
    return 0


def cmd_sendto(remove=False):
    if not IS_WIN:
        print('这个功能只支持 Windows。')
        return 1
    sendto = os.path.join(os.environ['APPDATA'], 'Microsoft', 'Windows', 'SendTo')
    lnk = os.path.join(sendto, 'iPhone (LanShare).lnk')
    if remove:
        try:
            os.remove(lnk)
            print('已移除右键“发送到 → iPhone (LanShare)”。')
        except FileNotFoundError:
            print('本来就没有安装。')
        return 0
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), 'pythonw.exe')
    ico = os.path.join(app_home(), 'lanshare.ico')
    with open(ico, 'wb') as f:
        f.write(icon_ico())
    script = os.path.abspath(__file__)
    env = dict(os.environ, LS_LNK=lnk, LS_TARGET=pyw if os.path.exists(pyw) else exe,
               LS_ARGS='"%s" send' % script, LS_DIR=os.path.dirname(script), LS_ICO=ico)
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LS_LNK);"
          "$s.TargetPath=$env:LS_TARGET;$s.Arguments=$env:LS_ARGS;$s.WorkingDirectory=$env:LS_DIR;"
          "$s.IconLocation=$env:LS_ICO;$s.Description='Send to iPhone (LanShare)';$s.Save()")
    r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', ps],
                       env=env, capture_output=True)
    if r.returncode != 0 or not os.path.exists(lnk):
        print('添加失败：', r.stderr.decode(locale.getpreferredencoding(False), 'replace'))
        return 1
    print('已添加 ✔  在任意文件上右键 → 发送到 → iPhone (LanShare)')
    print('（Windows 11 需要先点“显示更多选项”）。LanShare 需要在运行，手机页面里就会出现这个文件。')
    return 0


def cmd_selftest(args):
    global STORE, PORT, NET_IPS
    _fix_stdio()
    ok = True

    def check(name, cond, extra=''):
        nonlocal ok
        print(('  ✔ ' if cond else '  ✘ ') + name + (('  ' + str(extra)) if extra != '' else ''))
        ok = ok and bool(cond)

    print('LanShare %s 自检  Python %s  %s' % (VERSION, sys.version.split()[0], sys.platform))
    m = qr_matrix('http://192.168.1.100:8765/?k=AbCdEf1234')
    check('生成二维码', len(m) >= 21, '%d×%d' % (len(m), len(m)))
    ips = candidate_ips()
    check('局域网地址', bool(ips), '，'.join('%s(%s)' % (i['ip'], i['label'] or '-') for i in ips) or '没有找到')
    kind, val = 'err', None
    try:
        kind, val = clip_read_rich()
        desc = {'text': lambda v: '文字 %d 字' % len(v), 'image': lambda v: '图片 %d 字节' % len(v),
                'files': lambda v: '%d 个文件' % len(v)}.get(kind, lambda v: '空')(val)
        check('读取剪贴板', True, desc)
    except Exception as e:
        check('读取剪贴板', False, e)
    if '--clip' in args and kind in ('text', None):
        old = val if kind == 'text' else None
        probe = 'LanShare 剪贴板测试 ✓ %d' % time.time()
        try:
            clip_set_text(probe)
            k2, v2 = clip_read_rich()
            check('写入剪贴板（中文）', k2 == 'text' and v2 == probe)
        except Exception as e:
            check('写入剪贴板', False, e)
        finally:
            if old is not None:
                try:
                    clip_set_text(old)
                except Exception:
                    pass

    tmp = tempfile.mkdtemp(prefix='lanshare-test-')
    old_home = os.environ.get('LANSHARE_HOME')
    os.environ['LANSHARE_HOME'] = os.path.join(tmp, 'home')
    httpd = None
    try:
        STORE = Store(app_home(), os.path.join(tmp, 'share'))
        httpd = Server(('127.0.0.1', 0), Handler)
        PORT, NET_IPS = httpd.server_address[1], ips
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        base, op = 'http://127.0.0.1:%d' % PORT, _opener()

        def req(path, data=None, headers=None, tok=True):
            h = dict(headers or {})
            if tok:
                h['X-Token'] = STORE.token
            r = urllib.request.Request(base + path, data=data, headers=h)
            try:
                with op.open(r, timeout=10) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()

        s, b = req('/')
        check('网页', s == 200 and b'LanShare' in b)
        s, b = req('/api/state?rev=0', tok=False)
        check('没有密钥会被拒绝', s == 401)
        s, b = req('/api/text', json.dumps({'text': 'https://example.com'}).encode(), {'Content-Type': 'application/json'})
        check('发送链接', s == 200 and json.loads(b)['item']['kind'] == 'link')
        payload = os.urandom(300000)
        s, b = req('/api/upload?name=' + urllib.parse.quote('测试 文件.bin'), payload,
                   {'Content-Type': 'application/octet-stream'})
        it = json.loads(b).get('item', {}) if s == 200 else {}
        check('上传文件', it.get('size') == len(payload), it.get('name', b[:80]))
        s, b = req(it.get('url', '/f/x'))
        check('下载文件', s == 200 and b == payload)
        s, b = req(it.get('url', '/f/x'), headers={'Range': 'bytes=10-19'})
        check('分段下载（视频拖动用）', s == 206 and b == payload[10:20])
        s, b = req('/api/state?rev=0')
        check('记录列表', s == 200 and len(json.loads(b)['items']) == 2)
        s, b = req('/api/qr.svg?ip=192.168.1.2')
        check('二维码图片', s == 200 and b.startswith(b'<svg'))
        s, b = req('/api/delete', json.dumps({'id': it.get('id')}).encode(), {'Content-Type': 'application/json'})
        check('删除记录', s == 200)
        s, b = req('/', headers={'Host': 'evil.example.com'})
        check('拦截可疑访问', s == 403)
    except Exception as e:
        check('本机服务', False, repr(e))
    finally:
        if httpd:
            httpd.shutdown()
            httpd.server_close()
        if old_home is None:
            os.environ.pop('LANSHARE_HOME', None)
        else:
            os.environ['LANSHARE_HOME'] = old_home
        shutil.rmtree(tmp, ignore_errors=True)
    print('全部通过 ✔' if ok else '有项目没通过 ✘')
    return 0 if ok else 1


def _ip_watcher():
    """换了 Wi-Fi 时自动更新二维码"""
    global NET_IPS
    last = _route_ip()
    while True:
        time.sleep(15)
        cur = _route_ip()
        if cur != last:
            last = cur
            NET_IPS = candidate_ips()
            STORE.bump()
            if NET_IPS:
                log('🔄 网络变了，新的手机地址：', phone_url(NET_IPS[0]['ip']))


def serve(port=None, share_dir=None, open_browser=True, host='0.0.0.0', new_token=False):
    global STORE, PORT, NET_IPS
    _fix_stdio()
    cfg = load_config()
    want = port or int(cfg.get('port') or DEFAULT_PORT)
    if _ping(want):
        if new_token or share_dir:
            print('LanShare 已经在运行，请先关掉那个窗口再改设置。')
            return 1
        print('LanShare 已经在运行了，正在打开页面…')
        if open_browser:
            webbrowser.open('http://127.0.0.1:%d/' % want)
        return 0
    STORE = Store(app_home(), share_dir or cfg.get('dir') or default_share_dir())
    if new_token:
        STORE.cfg['token'] = gen_token()
    httpd = None
    for p in range(want, want + 20):
        try:
            httpd = Server((host, p), Handler)
            break
        except OSError:
            continue
    if httpd is None:
        print('端口 %d~%d 都被占用了，可以用 --port 换一个。' % (want, want + 19))
        return 1
    PORT = httpd.server_address[1]
    STORE.cfg['port'] = PORT
    if share_dir:
        STORE.cfg['dir'] = STORE.share_dir
    STORE.save_cfg()
    NET_IPS = candidate_ips()

    print()
    print('  LanShare %s 已启动 ✔' % VERSION)
    print('  ──────────────────────────────────────────────')
    print('  电脑上打开：%s' % ('http://127.0.0.1:%d/' % PORT))
    if NET_IPS:
        print('  手机上打开：%s' % phone_url(NET_IPS[0]['ip']))
        if len(NET_IPS) > 1:
            print('  其他地址：  %s' % '，'.join(i['ip'] for i in NET_IPS[1:]))
    else:
        print('  ⚠ 没找到局域网地址，请确认电脑已连上 Wi-Fi')
    print('  文件保存到：%s' % STORE.share_dir)
    print()
    if IS_WIN:
        print('  二维码在刚打开的浏览器页面里，用 iPhone 相机扫一下就行。')
        print('  第一次运行如果弹出“Windows 安全中心 / 防火墙”提示，请点“允许访问”。')
    elif NET_IPS:
        print(qr_terminal(phone_url(NET_IPS[0]['ip'])))
    print('  关掉这个窗口或按 Ctrl+C 停止。')
    print()

    threading.Thread(target=_ip_watcher, daemon=True).start()
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open('http://127.0.0.1:%d/' % PORT)).start()
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print('\n已停止。')
    finally:
        httpd.server_close()
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == 'send':
        return cmd_send(argv[1:])
    if argv and argv[0] == 'install-sendto':
        return cmd_sendto()
    if argv and argv[0] == 'uninstall-sendto':
        return cmd_sendto(remove=True)
    if argv and argv[0] == 'selftest':
        return cmd_selftest(argv[1:])
    import argparse
    ap = argparse.ArgumentParser(prog='lanshare', description='iPhone ⇄ 电脑 局域网互传')
    ap.add_argument('--port', type=int, help='端口（默认 8765）')
    ap.add_argument('--dir', help='手机发来的文件保存到哪个文件夹（会记住）')
    ap.add_argument('--no-browser', action='store_true', help='启动时不自动打开浏览器')
    ap.add_argument('--host', default='0.0.0.0', help=argparse.SUPPRESS)
    ap.add_argument('--new-token', action='store_true', help='重新生成访问密钥')
    a = ap.parse_args(argv)
    return serve(a.port, a.dir, not a.no_browser, a.host, a.new_token)


if __name__ == '__main__':
    sys.exit(main())
