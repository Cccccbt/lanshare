/*
 * LanShare 网页版 —— 手机（iPhone / Android）⇄ 电脑（Windows / Mac）互传
 * 两台设备都打开这个网站，扫码配对后通过 WebRTC 点对点直连（加密），
 * 文字和文件不经过任何服务器存储。配对（信令）用的是 PeerJS 公共服务器。
 */
(function () {
'use strict';

const VERSION = '1.7';
const $ = s => document.querySelector(s);
const T = (k, v) => I18N.t(k, v);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const MB = 1024 * 1024;
const CHUNK = 64 * 1024;
const MAX_ITEMS = 200;
const PERSIST_MAX = 300 * MB;          // 收到的文件小于这个大小会存进浏览器，刷新后还在
const TEXT_AS_FILE = 200 * 1024;       // 超长文字改成 .txt 文件发送

// ---------- 小工具 ----------
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} },
  del(k) { try { localStorage.removeItem(k); } catch (e) {} },
};
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const URL_RE = /\bhttps?:\/\/[^\s<>"'，。！？、；：（）【】《》「」]+/gi;
const isLink = t => !/\s/.test(t) && /^(https?:\/\/|www\.)\S+$/i.test(t);
const rid = n => { const a = new Uint8Array(n); crypto.getRandomValues(a); return Array.from(a, b => 'abcdefghijklmnopqrstuvwxyz0123456789'[b % 36]).join(''); };
const newId = () => Date.now().toString(36) + rid(6);
const stamp = () => { const d = new Date(), p = x => String(x).padStart(2, '0'); return d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '_' + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds()); };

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
const EXT_MIME = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', gif: 'image/gif', webp: 'image/webp', heic: 'image/heic', heif: 'image/heif',
  bmp: 'image/bmp', mp4: 'video/mp4', mov: 'video/quicktime', m4v: 'video/x-m4v', webm: 'video/webm', mp3: 'audio/mpeg', m4a: 'audio/mp4', wav: 'audio/wav',
  pdf: 'application/pdf', txt: 'text/plain', md: 'text/plain', csv: 'text/csv', json: 'application/json', zip: 'application/zip' };
const extOf = n => (String(n).split('.').pop() || '').toLowerCase();
function safeName(n) {
  n = String(n || '').replace(/[\\/]/g, '_').replace(/[\x00-\x1f<>:"|?*]/g, '_').trim().slice(0, 180);
  return n || T('fn_file') + '_' + stamp();
}
function safeMime(mime, name) {
  // 网页类文件一律按“下载”处理，不让它在本站里运行
  if (/html|svg|xml|javascript|ecmascript/i.test(mime || '') || /^(html?|xhtml|svg|xml|js|mjs)$/.test(extOf(name))) return 'application/octet-stream';
  return mime || EXT_MIME[extOf(name)] || 'application/octet-stream';
}
const canOpen = mime => /^(image|video|audio)\//.test(mime) || mime === 'application/pdf' || mime === 'text/plain';
const isImgName = n => /^(jpe?g|png|gif|webp|heic|heif|bmp)$/.test(extOf(n));
function ficon(name) {
  const e = extOf(name);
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

// ---------- 设备信息 ----------
const UA = navigator.userAgent;
const IS_IOS = /iPhone|iPad|iPod/.test(UA) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
const IS_MOBILE = IS_IOS || /Android|Mobile/.test(UA);
function deviceName() {
  if (/iPhone/.test(UA)) return 'iPhone';
  if (/iPad/.test(UA) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)) return 'iPad';
  if (/Android/.test(UA)) return 'Android';
  if (/Windows/.test(UA)) return 'Windows';
  if (/Macintosh/.test(UA)) return 'Mac';
  if (/Linux|CrOS/.test(UA)) return 'Linux';
  return 'device';
}
const KIND = IS_MOBILE ? 'phone' : 'computer';
// 自己起的设备名（存在本机），没起过就用设备类型
const myName = () => String(store.get('ls_name', '') || '').trim().slice(0, 30) || deviceName();
let ME = myName();
// 两边互传的是不带语言的设备名（Windows / iPhone…），显示时再翻译；也兼容旧版本传来的中文名
const DEV_KEYS = { Windows: 'dev_windows', 'Windows 电脑': 'dev_windows', Android: 'dev_android', 'Android 手机': 'dev_android',
  Linux: 'dev_linux', computer: 'dev_computer', '电脑': 'dev_computer', phone: 'dev_phone', '手机': 'dev_phone',
  device: 'dev_device', '设备': 'dev_device', other: 'dev_other', '对方': 'dev_other' };
const dn = n => { n = String(n || 'device'); return DEV_KEYS[n] ? T(DEV_KEYS[n]) : n; };
// 放在句子里的设备名（英文里是 “the computer” 这种小写形式）
const dnS = n => { n = String(n || 'device'); return DEV_KEYS[n] ? T(DEV_KEYS[n] + '_s') : n; };
const isPhoneName = n => /iPhone|iPad|Android|手机|phone/i.test(n || '');
// 图标按对方告诉我们的设备类型来；旧版本没发类型，就按名字猜
const devIcon = (name, kind) => ((kind ? kind === 'phone' : isPhoneName(name)) ? '📱 ' : '💻 ');
const DID = store.get('ls_did', '') || (() => { const d = rid(12); store.set('ls_did', d); return d; })();

// ---------- 角色：显示二维码的一方（host，一般是电脑）/ 扫码连接的一方（guest，一般是手机） ----------
let myHostId = store.get('ls_hostid', '');
if (!/^ls-[a-z0-9]{16}$/.test(myHostId)) { myHostId = 'ls-' + rid(16); store.set('ls_hostid', myHostId); }
const cleanUrl = () => location.pathname + location.search;
const hashParams = new URLSearchParams(location.hash.slice(1));
const hashHost = hashParams.get('c') || '';
// 解除过配对的电脑：再打开它的配对链接（比如主屏幕图标）时先问一下，不悄悄重新配对
let unpairedFrom = store.get('ls_unpaired', []);
if (!Array.isArray(unpairedFrom)) unpairedFrom = [];
// 配对信息 {host: 电脑的编号, key: 电脑发给这台设备的配对密钥, name: 电脑名字}
let pairing = store.get('ls_pairing', null);
if (!pairing || !pairing.host) { const old = store.get('ls_paired', ''); pairing = old ? { host: old, key: '' } : null; }
store.del('ls_paired');
let repairOffer = '';
if (hashHost && hashHost !== myHostId && !(pairing && pairing.host === hashHost)) {
  if (unpairedFrom.includes(hashHost)) repairOffer = hashHost;
  else pairing = { host: hashHost, key: '' };
}
if (pairing && pairing.host === myHostId) pairing = null;
const savePairing = () => { if (pairing) store.set('ls_pairing', pairing); else store.del('ls_pairing'); };
savePairing();
const hostId = pairing ? pairing.host : '';
const role = hostId ? 'guest' : 'host';
if (role === 'guest' && hashHost !== hostId) history.replaceState(null, '', cleanUrl() + '#c=' + hostId);
if (role === 'host' && hashHost && !repairOffer) history.replaceState(null, '', cleanUrl());
const openedOwnLink = !!hashHost && hashHost === myHostId;
document.documentElement.classList.add('role-' + role, IS_MOBILE ? 'is-mobile' : 'is-desktop');

const pairUrl = () => location.origin + cleanUrl() + '#c=' + myHostId;
function forgetHost(h) {
  unpairedFrom = unpairedFrom.filter(x => x !== h).concat([h]).slice(-20);
  store.set('ls_unpaired', unpairedFrom);
}
// 页面刷新后显示一条提示
function flash(msg, vars) { try { sessionStorage.setItem('ls_flash', JSON.stringify({ k: msg, v: vars || null })); } catch (e) {} }
function reloadWith(msg, hash, vars) {
  if (msg) flash(msg, vars);
  history.replaceState(null, '', cleanUrl() + (hash ? '#c=' + hash : ''));
  location.reload();
}

// 电脑端：已配对的设备 {设备编号: {name, key, since, last}}
let devices = store.get('ls_devices', {});
if (!devices || typeof devices !== 'object' || Array.isArray(devices)) devices = {};
const saveDevices = () => store.set('ls_devices', devices);
// 离线时解除了配对：等对方在线时再通知它
let notices = store.get('ls_notices', []);
if (!Array.isArray(notices)) notices = [];
const saveNotices = () => store.set('ls_notices', notices);

// ---------- 设置（电脑端） ----------
const settings = Object.assign({ autoCopy: true, autoDownload: true, notify: false }, store.get('ls_settings', {}));
const saveSettings = () => store.set('ls_settings', settings);

// ---------- IndexedDB：保存收到的文件 ----------
const idb = (() => {
  let dbp = null;
  const db = () => dbp || (dbp = new Promise((res, rej) => {
    const r = indexedDB.open('lanshare', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('files');
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  }));
  const tx = (mode, fn) => db().then(d => new Promise((res, rej) => {
    const t = d.transaction('files', mode), req = fn(t.objectStore('files'));
    t.oncomplete = () => res(req && req.result);
    t.onerror = () => rej(t.error);
    t.onabort = () => rej(t.error);
  }));
  return {
    put: (k, v) => tx('readwrite', s => s.put(v, k)),
    get: k => tx('readonly', s => s.get(k)),
    del: k => tx('readwrite', s => s.delete(k)).catch(() => {}),
    clear: () => tx('readwrite', s => s.clear()).catch(() => {}),
  };
})();

// ---------- 记录 ----------
let items = store.get('ls_items', []);
if (!Array.isArray(items)) items = [];
items.forEach(it => {   // 页面刷新后，没发完/没收完的文件就失败了
  if (it.kind === 'file' && ['sending', 'waiting', 'receiving'].includes(it.status)) it.status = 'failed';
  if (it.kind !== 'file' && it.status === 'sending') it.status = 'waiting';
});
const blobs = new Map();      // id -> {blob, url}
const outFiles = new Map();   // id -> File（这次打开页面后发出的文件）
let unread = 0, noticeKey = null, relayStateFn = null;

function saveItems() {
  store.set('ls_items', items.slice(0, MAX_ITEMS).map(it => { const c = Object.assign({}, it); delete c.progress; return c; }));
}
function setBlob(id, blob) {
  const old = blobs.get(id); if (old) URL.revokeObjectURL(old.url);
  blobs.set(id, { blob, url: URL.createObjectURL(blob) });
}
function dropBlob(id) {
  const b = blobs.get(id); if (b) { URL.revokeObjectURL(b.url); blobs.delete(id); }
  outFiles.delete(id); idb.del(id);
}
function addItem(it) {
  items.unshift(it);
  if (items.length > MAX_ITEMS) { items.slice(MAX_ITEMS).forEach(x => dropBlob(x.id)); items.length = MAX_ITEMS; }
  saveItems(); render();
}
const findItem = id => items.find(x => x.id === id);
function update(id, patch) {
  const it = findItem(id); if (!it) return;
  Object.assign(it, patch); saveItems(); renderItem(it);
}
let progT = new Map();
function progress(id, p) {
  const it = findItem(id); if (!it) return;
  it.progress = p;
  const now = performance.now();
  if (p < 1 && (progT.get(id) || 0) + 150 > now) return;
  progT.set(id, now);
  const li = document.querySelector('.item[data-id="' + id + '"]');
  if (!li) return;
  const bar = li.querySelector('.bar i'), st = li.querySelector('.st');
  if (bar) bar.style.width = (p * 100).toFixed(1) + '%';
  if (st) st.textContent = statusText(it);
}

// ---------- 界面渲染 ----------
let toastT;
function toast(msg, bad) {
  const t = $('#toast'); t.textContent = msg; t.className = 'toast show' + (bad ? ' bad' : '');
  clearTimeout(toastT); toastT = setTimeout(() => { t.className = 'toast'; }, 2600);
}
const showErr = e => toast((e && e.message) || String(e || T('err_generic')), true);

function statusText(it) {
  const pct = it.progress != null ? Math.round(it.progress * 100) + '%' : '';
  if (it.dir === 'in') {
    if (it.status === 'receiving') return T('st_receiving', { p: pct });
    if (it.status === 'failed') return T('st_rx_failed');
    if (it.kind === 'file' && !blobs.has(it.id) && it.status === 'done') return it.stored === false ? T('st_not_stored') : '';
    return '';
  }
  switch (it.status) {
    case 'waiting': return role === 'host' ? T('st_waiting_host') : T('st_waiting_guest', { name: hostName() });
    case 'sending': return T('st_sending', { p: pct });
    case 'sent': return T('st_sent');
    case 'delivered': return T('st_delivered');
    case 'failed': return T('st_failed');
  }
  return '';
}

function itemHTML(it) {
  const inbound = it.dir === 'in';
  const who = inbound ? devIcon(it.from, it.fromKind) + esc(dn(it.from || 'other')) : esc(T('who_me'));
  let body = '', acts = '';
  if (it.kind === 'link') {
    const href = /^https?:/i.test(it.text) ? it.text : 'https://' + it.text;
    body = '<a class="lnk" href="' + esc(href) + '" target="_blank" rel="noopener">' + esc(it.text) + '</a>';
    acts = '<a class="btn" href="' + esc(href) + '" target="_blank" rel="noopener">↗ ' + esc(T('act_open')) + '</a><button class="btn" data-act="copy" type="button">' + esc(T('act_copy')) + '</button>';
  } else if (it.kind === 'text') {
    const long = it.text.length > 400 || it.text.split('\n').length > 8;
    body = '<div class="txt' + (long ? ' clamp' : '') + '">' + linkify(it.text) + '</div>';
    acts = '<button class="btn" data-act="copy" type="button">' + esc(T('act_copy')) + '</button>';
    if (long) acts += '<button class="btn" data-act="more" type="button">' + esc(T('act_more')) + '</button>';
    const m = it.text.match(URL_RE);
    if (m) acts += '<a class="btn" href="' + esc(m[0]) + '" target="_blank" rel="noopener">↗ ' + esc(T('act_open_link')) + '</a>';
  } else {
    const b = blobs.get(it.id);
    if (b && isImgName(it.name)) body += '<img class="thumb" src="' + b.url + '" alt="" data-act="open" onerror="this.remove()">';
    body += '<div class="file"><div class="ficon">' + ficon(it.name) + '</div><div class="fmeta"><div class="fname">' + esc(it.name) +
      '</div><div class="fsize">' + fmtSize(it.size) + '</div></div></div>';
    if (b && it.status !== 'receiving') {
      acts = '<a class="btn" href="' + b.url + '" download="' + esc(it.name) + '">⬇ ' + esc(T('act_download')) + '</a>';
      if (canOpen(b.blob.type)) acts += '<button class="btn" data-act="open" type="button">' + esc(T('act_open')) + '</button>';
      if (IS_MOBILE && navigator.canShare) acts += '<button class="btn" data-act="share" type="button">' + esc(T(/^(image|video)\//.test(b.blob.type) ? 'act_save_photo' : 'act_share_file')) + '</button>';
    }
  }
  const st = statusText(it);
  const busy = it.status === 'sending' || it.status === 'receiving';
  return '<li class="item ' + (inbound ? 'in' : 'out') + '" data-id="' + esc(it.id) + '">' +
    '<div class="meta"><span class="who">' + who + '</span><span>' + fmtTime(it.ts) + '</span>' +
    '<button class="x" data-act="del" type="button" title="' + esc(T('act_delete')) + '">✕</button></div>' + body +
    (busy ? '<div class="bar"><i style="width:' + ((it.progress || 0) * 100).toFixed(1) + '%"></i></div>' : '') +
    (st ? '<div class="st' + (it.status === 'failed' ? ' bad' : it.status === 'delivered' ? ' ok' : '') + '">' + esc(st) + '</div>' : '') +
    (acts ? '<div class="acts">' + acts + '</div>' : '') + '</li>';
}
function makeLi(it) {
  const t = document.createElement('template'); t.innerHTML = itemHTML(it).trim();
  return t.content.firstChild;
}
function renderItem(it) {
  const old = document.querySelector('.item[data-id="' + it.id + '"]');
  if (!old) return render();
  const li = makeLi(it);
  if (old.classList.contains('flash')) li.classList.add('flash');
  const clamp = old.querySelector('.txt:not(.clamp)'); if (clamp && li.querySelector('.txt')) li.querySelector('.txt').classList.remove('clamp');
  old.replaceWith(li);
}
function render() {
  const feed = $('#feed'), old = new Map();
  for (const li of Array.from(feed.children)) old.set(li.dataset.id, li);
  const list = items.map(it => { const li = old.get(it.id); if (li) { old.delete(it.id); return li; } return makeLi(it); });
  old.forEach(li => li.remove());
  list.forEach((li, i) => { if (feed.children[i] !== li) feed.insertBefore(li, feed.children[i] || null); });
  $('#empty').hidden = items.length > 0;
}

// ---------- 复制 / 打开 / 分享 ----------
function copyText(t, okKey) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(t).then(() => toast(T(okKey || 'copied')), () => legacyCopy(t, okKey));
  } else legacyCopy(t, okKey);
}
function legacyCopy(t, okKey) {
  const ta = document.createElement('textarea');
  ta.value = t; ta.setAttribute('readonly', ''); ta.style.cssText = 'position:fixed;top:0;left:-9999px;font-size:16px';
  document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, t.length);
  let ok = false; try { ok = document.execCommand('copy'); } catch (e) {}
  ta.remove();
  toast(T(ok ? (okKey || 'copied') : 'copy_failed'), !ok);
}
function downloadBlob(id, name) {
  const b = blobs.get(id); if (!b) return;
  const a = document.createElement('a'); a.href = b.url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
}
function shareItem(it) {
  const b = blobs.get(it.id); if (!b) return;
  const f = new File([b.blob], it.name, { type: b.blob.type || 'application/octet-stream' });
  if (navigator.canShare && navigator.canShare({ files: [f] })) {
    navigator.share({ files: [f] }).catch(e => { if (e && e.name !== 'AbortError') showErr(e); });
  } else downloadBlob(it.id, it.name);
}

// ---------- 连接 ----------
let directFails = 0, attemptUnavailable = false, hostWarn = null;   // hostWarn: 扫了码却连不通的那台设备 {did, name}
let peer = null, serverOk = false, idTakenTries = 0, connecting = false, retryT = null, hostOffline = false, fatal = '';
const conns = new Map();   // key -> {conn, key, name, rx, q, waitPong}
const openConns = () => Array.from(conns.values()).filter(s => s.conn.open);

// ---------- 中转服务器（可选，账号只存在本机浏览器里） ----------
const STUN = [{ urls: ['stun:stun.l.google.com:19302', 'stun:stun.cloudflare.com:3478'] }];
let iceServers = STUN.slice();
let turnCfg = store.get('ls_turn', null);   // {server, user, pass}
if (!turnCfg || !turnCfg.server) turnCfg = null;
// 支持三种写法：主机[:端口]（配用户名密码）；Metered 等给的“获取凭据”链接（https://…）；直接粘贴 iceServers 的 JSON
async function turnServers(cfg) {
  if (!cfg || !cfg.server) return [];
  const s = cfg.server.trim();
  if (/^https?:\/\//i.test(s)) { const j = await (await fetch(s)).json(); return Array.isArray(j) ? j : (j.iceServers || []); }
  if (/^[\[{]/.test(s)) { const j = JSON.parse(s); return Array.isArray(j) ? j : (j.iceServers || [j]); }
  let hp = s.replace(/^turns?:\/*/i, '').replace(/[?/].*$/, '');
  if (!/:\d+$/.test(hp)) hp += ':3478';
  const port = +hp.split(':').pop();
  const urls = port === 443 ? ['turns:' + hp + '?transport=tcp', 'turn:' + hp + '?transport=tcp']
    : ['turn:' + hp + '?transport=udp', 'turn:' + hp + '?transport=tcp'];
  return [{ urls, username: cfg.user || '', credential: cfg.pass || '' }];
}
async function loadTurn() {
  try { iceServers = STUN.concat(await turnServers(turnCfg)); } catch (e) { console.warn('turn config', e); iceServers = STUN.slice(); }
}
// 测试：只用中转去收集地址，能拿到 relay 地址就说明服务器和账号都没问题
async function testTurn(cfg) {
  const servers = await turnServers(cfg);
  if (!servers.length) return false;
  const pc = new RTCPeerConnection({ iceServers: servers, iceTransportPolicy: 'relay' });
  let ok = false;
  pc.onicecandidate = e => { if (e.candidate && / typ relay/.test(e.candidate.candidate)) ok = true; };
  pc.createDataChannel('t');
  await pc.setLocalDescription(await pc.createOffer());
  const t0 = Date.now();
  while (!ok && pc.iceGatheringState !== 'complete' && Date.now() - t0 < 10000) await sleep(200);
  pc.close();
  return ok;
}

function peerOptions() {
  // PeerJS 自带的公共 TURN 中转服务器已经停用（域名都解析不到了）；中转用用户自己在设置里填的
  const o = { debug: 1, config: { iceServers } };
  if (new URLSearchParams(location.search).get('relay') === 'only') o.config.iceTransportPolicy = 'relay';   // 诊断用：强制只走中转
  const s = new URLSearchParams(location.search).get('server');   // 自建信令服务器：?server=主机:端口
  if (s) {
    const [h, p] = s.split(':');
    Object.assign(o, { host: h, port: +p || 443, path: '/', secure: !/^(localhost|127\.0\.0\.1)$/.test(h) });
  }
  return o;
}

function startPeer() {
  if (typeof Peer === 'undefined') { fatal = 'fatal_lib'; setStatus(); return; }
  if (peer && !peer.destroyed) { try { peer.destroy(); } catch (e) {} }
  peer = role === 'host' ? new Peer(myHostId, peerOptions()) : new Peer(peerOptions());
  peer.on('open', () => {
    serverOk = true; idTakenTries = 0; fatal = '';
    setStatus();
    if (role === 'guest') connectHost();
    deliverNotices();
  });
  peer.on('connection', c => { if (role === 'host') acceptConn(c); else c.close(); });
  peer.on('disconnected', () => {
    serverOk = false; setStatus();
    setTimeout(() => { if (peer && !peer.destroyed && peer.disconnected) { try { peer.reconnect(); } catch (e) {} } }, 2000);
  });
  peer.on('error', onPeerError);
}

function onPeerError(err) {
  const type = err && err.type;
  console.warn('[peer]', type, err);
  if (type === 'peer-unavailable') {           // 电脑那边没打开网站
    if (role === 'guest' && String(err.message || '').includes(hostId)) {
      connecting = false; hostOffline = true; attemptUnavailable = true; setStatus(); retry(5000);
    }
    return;
  }
  if (type === 'unavailable-id') {             // 刚刷新，服务器还没释放旧连接；或者另一个标签页也开着
    idTakenTries++;
    if (idTakenTries > 36) { fatal = 'fatal_dup_tab'; setStatus(); return; }
    setTimeout(startPeer, 2500); return;
  }
  if (type === 'browser-incompatible') { fatal = 'fatal_browser'; setStatus(); return; }
  if (type === 'invalid-id' && role === 'host') { store.del('ls_hostid'); location.reload(); return; }
  serverOk = false; setStatus();
  setTimeout(() => {
    if (!peer || peer.destroyed) startPeer();
    else if (peer.disconnected) { try { peer.reconnect(); } catch (e) { startPeer(); } }
    else if (role === 'guest') connectHost();
  }, 4000);
}

function retry(ms) { clearTimeout(retryT); retryT = setTimeout(connectHost, ms); }

function connectHost() {
  clearTimeout(retryT);
  if (role !== 'guest') return;
  if (!peer || peer.destroyed) { startPeer(); return; }
  if (peer.disconnected) { try { peer.reconnect(); } catch (e) { startPeer(); } return; }
  if (openConns().length || connecting) return;
  connecting = true; attemptUnavailable = false; setStatus();
  const c = peer.connect(hostId, { reliable: true, serialization: 'raw', metadata: { did: DID, name: ME, kind: KIND, key: pairing.key || '' } });
  // 15 秒还没连上：对方在线（服务器没说找不到）却连不通，多半是网络不让两台设备直连
  const to = setTimeout(() => {
    if (c.open) return;
    connecting = false;
    if (!attemptUnavailable) { directFails++; hostOffline = false; }
    try { c.close(); } catch (e) {}
    setStatus(); retry(3000);
  }, 15000);
  c.on('open', () => {
    clearTimeout(to); connecting = false; hostOffline = false; directFails = 0;
    const st = attach(c, 'host', 'computer');
    send(st, { t: 'hello', name: ME, v: VERSION, kind: KIND });
    flushWaiting(st);
    setStatus();
  });
  c.on('error', e => console.warn('[conn]', e));
}

const sendRaw = (c, obj) => { try { c.send(JSON.stringify(obj)); } catch (e) {} };
const closeLater = (c, ms) => setTimeout(() => { try { c.close(); } catch (e) {} }, ms);

function acceptConn(c) {
  const md = c.metadata || {};
  const did = String(md.did || c.peer).slice(0, 40);
  const key = String(md.key || '');
  const name = String(md.name || 'device').slice(0, 40);
  // 20 秒还没连上：有设备扫了码，但网络不让直连，在页面上提示一下
  const wd = md.unpair ? 0 : setTimeout(() => { if (!c.open) { hostWarn = { did, name }; renderHostWarn(); } }, 20000);
  c.on('open', () => {
    clearTimeout(wd); if (hostWarn && hostWarn.did === did) { hostWarn = null; renderHostWarn(); }
    const dev = devices[did];
    if (md.unpair) {                         // 对方之前离线时解除了配对，现在来通知
      if (dev && (!key || dev.key === key)) {
        delete devices[did]; saveDevices(); renderPeers(); setStatus();
        toast(T('toast_unpaired', { name: dn(name) }));
      }
      sendRaw(c, { t: 'unpair-ok' }); closeLater(c, 400);
      return;
    }
    if (key && (!dev || dev.key !== key)) {  // 这台设备已被移除（或电脑换过二维码），告诉它
      sendRaw(c, { t: 'unpaired', reason: 'removed' }); closeLater(c, 800);
      return;
    }
    let newKey = '';
    if (!dev || !key) { newKey = rid(16); devices[did] = { name, key: newKey, since: Date.now() }; }
    devices[did].name = name; devices[did].last = Date.now();
    if (md.kind) devices[did].kind = String(md.kind).slice(0, 10);
    saveDevices();
    const old = conns.get(did);
    if (old && old.conn !== c) { old.replaced = true; try { old.conn.close(); } catch (e) {} }
    const st = attach(c, did, name);
    st.kind = devices[did].kind || '';
    send(st, { t: 'hello', name: ME, v: VERSION, kind: KIND });
    if (newKey) { send(st, { t: 'paired', key: newKey }); toast(T('toast_paired', { name: dn(name) })); }
    flushWaiting(st);
    renderPeers(); setStatus();
  });
  c.on('error', e => console.warn('[conn]', e));
}

// 电脑端：移除一台设备
function removeDevice(did) {
  const d = devices[did]; if (!d) return;
  if (!confirm(T('confirm_remove', { name: dn(d.name) }))) return;
  delete devices[did]; saveDevices();
  const st = conns.get(did);
  if (st && st.conn.open) { send(st, { t: 'unpaired', reason: 'removed' }); closeLater(st.conn, 800); }
  renderPeers(); setStatus();
  toast(T('toast_removed', { name: dn(d.name) }));
}

// 手机端：自己解除配对。在线就当场告诉电脑；不在线就记下来，等电脑在线时再通知
async function unpairSelf() {
  if (!confirm(T('confirm_unpair', { name: hostName() }))) return;
  const live = openConns()[0];
  let acked = false;
  if (live) {
    acked = await new Promise(res => {
      live.onUnpairOk = () => res(true);
      send(live, { t: 'unpair' });
      setTimeout(() => res(false), 2000);
    });
  }
  if (!acked) { notices.push({ host: hostId, did: DID, key: pairing.key || '', t: Date.now() }); saveNotices(); }
  forgetHost(hostId);
  pairing = null; savePairing();
  reloadWith(acked ? 'flash_unpaired_synced' : 'flash_unpaired_pending', '', { name: hostRaw() });
}

// 把离线时的“解除配对”补发给对方（任何时候页面开着都会尝试）
let noticeBusy = false;
function deliverNotices() {
  if (noticeBusy || !notices.length || !peer || peer.destroyed || peer.disconnected || !serverOk) return;
  const n = notices[0];
  if (Date.now() - n.t > 30 * 864e5) { notices.shift(); saveNotices(); return; }
  noticeBusy = true;
  const c = peer.connect(n.host, { reliable: true, serialization: 'raw', metadata: { did: n.did, key: n.key, unpair: true } });
  let to = null;
  const done = ok => {
    if (!noticeBusy) return;
    noticeBusy = false; clearTimeout(to);
    notices = notices.filter(x => x !== n);
    if (!ok) notices.push(n);     // 对方不在线：排到最后，下次再试
    saveNotices();
    try { c.close(); } catch (e) {}
  };
  to = setTimeout(() => done(false), 12000);
  c.on('data', d => { try { if (JSON.parse(d).t === 'unpair-ok') done(true); } catch (e) {} });
  c.on('error', () => done(false));
}

function attach(c, key, name) {
  const st = { conn: c, key, name, rx: null, q: Promise.resolve(), waitPong: 0 };
  conns.set(key, st);
  c.on('data', d => onData(st, d));
  c.on('close', () => onClose(st));
  const pc = c.peerConnection;
  if (pc) pc.addEventListener('connectionstatechange', () => {
    if (pc.connectionState === 'failed' || pc.connectionState === 'closed') { try { c.close(); } catch (e) {} }
  });
  return st;
}

function onClose(st) {
  if (conns.get(st.key) === st) conns.delete(st.key);
  if (role === 'host' && devices[st.key]) { devices[st.key].last = Date.now(); saveDevices(); }
  if (st.rx) { if (!st.rx.skip) update(st.rx.id, { status: 'failed' }); st.rx = null; }
  renderPeers(); setStatus();
  if (role === 'guest') retry(1500);
}

function send(st, obj) {
  try { st.conn.send(JSON.stringify(obj)); } catch (e) { console.warn(e); }
}

// ---------- 收消息 ----------
function onData(st, d) {
  st.waitPong = 0;
  if (typeof d === 'string') {
    let m; try { m = JSON.parse(d); } catch (e) { return; }
    handleMsg(st, m);
    return;
  }
  const rx = st.rx; if (!rx) return;
  const n = d.byteLength != null ? d.byteLength : (d.size || 0);
  rx.got += n;
  if (rx.skip) return;
  rx.parts.push(d);
  progress(rx.id, rx.size ? rx.got / rx.size : 1);
}

function handleMsg(st, m) {
  switch (m.t) {
    case 'hello':
      st.name = String(m.name || st.name).slice(0, 40);
      st.ver = String(m.v || '').slice(0, 12);
      if (m.kind) st.kind = String(m.kind).slice(0, 10);
      if (role === 'guest' && pairing && m.kind && pairing.kind !== st.kind) { pairing.kind = st.kind; savePairing(); }
      if (role === 'host' && devices[st.key]) { devices[st.key].name = st.name; if (st.kind) devices[st.key].kind = st.kind; saveDevices(); }
      if (role === 'guest' && pairing && pairing.name !== st.name) { pairing.name = st.name; savePairing(); }
      if (role === 'host' && devices[st.key]) { devices[st.key].ver = st.ver; saveDevices(); }
      checkVersion(st);
      renderPeers(); setStatus(); break;
    case 'ping': send(st, { t: 'pong' }); break;
    case 'pong': break;
    case 'text': {
      if (!findItem(m.id)) {
        const text = String(m.text || '');
        addItem({ id: String(m.id), kind: isLink(text) ? 'link' : 'text', dir: 'in', from: st.name, fromKind: st.kind || '', ts: Date.now(), text });
        onIncoming(findItem(String(m.id)));
        autoCopy(text);
      }
      send(st, { t: 'ack', id: m.id });
      break;
    }
    case 'file': {
      const id = String(m.id), name = safeName(m.name);
      const exists = findItem(id);
      st.rx = { id, name, size: +m.size || 0, mime: safeMime(m.mime, name), parts: [], got: 0, skip: !!(exists && exists.status === 'done') };
      if (!st.rx.skip) {
        if (exists) update(id, { status: 'receiving', progress: 0 });
        else addItem({ id, kind: 'file', dir: 'in', from: st.name, fromKind: st.kind || '', ts: Date.now(), name, size: st.rx.size, status: 'receiving', progress: 0 });
      }
      break;
    }
    case 'file-end': finishRx(st, String(m.id)); break;
    case 'ack': {
      const it = findItem(String(m.id));
      if (it && it.dir === 'out' && it.status !== 'delivered') update(it.id, { status: 'delivered', progress: null });
      break;
    }
    case 'clip-req': answerClipRequest(st); break;
    case 'notice': toast(m.code && I18N.has('notice_' + m.code) ? T('notice_' + m.code, { name: dnS(st.name) }) : String(m.text || ''), !!m.bad); break;
    // ---- 配对同步 ----
    case 'paired':        // 电脑发来这台设备的配对密钥
      if (role === 'guest' && pairing) { pairing.key = String(m.key || ''); pairing.name = st.name; savePairing(); }
      break;
    case 'unpair':        // 手机说它解除配对了（电脑端）
      if (role === 'host') {
        const d = devices[st.key];
        delete devices[st.key]; saveDevices();
        send(st, { t: 'unpair-ok' }); closeLater(st.conn, 400);
        renderPeers(); setStatus();
        toast(T('toast_unpaired', { name: dn(d ? d.name : st.name) }));
      }
      break;
    case 'unpair-ok': if (st.onUnpairOk) st.onUnpairOk(); break;
    case 'unpaired':      // 电脑把这台设备移除了，或者换了二维码（手机端）
      if (role === 'guest') {
        forgetHost(hostId);
        pairing = null; savePairing();
        reloadWith(m.reason === 'reset' ? 'flash_reset' : 'flash_removed', '', { name: st.name });
      }
      break;
  }
}

async function finishRx(st, id) {
  const rx = st.rx; st.rx = null;
  if (!rx || rx.id !== id) return;
  if (rx.skip) { send(st, { t: 'ack', id }); return; }
  if (rx.got !== rx.size) { update(id, { status: 'failed' }); return; }
  const blob = new Blob(rx.parts, { type: rx.mime });
  setBlob(id, blob);
  let stored = false;
  if (blob.size <= PERSIST_MAX) { try { await idb.put(id, blob); stored = true; } catch (e) { console.warn('idb', e); } }
  update(id, { status: 'done', stored, progress: null });
  send(st, { t: 'ack', id });
  const it = findItem(id);
  onIncoming(it);
  if (!IS_MOBILE && settings.autoDownload) downloadBlob(id, rx.name);
}

function onIncoming(it) {
  if (!it) return;
  const li = document.querySelector('.item[data-id="' + it.id + '"]'); if (li) li.classList.add('flash');
  if (document.hidden || !document.hasFocus()) { unread++; document.title = T('title_unread', { n: unread }); }
  if (!IS_MOBILE && settings.notify && 'Notification' in window && Notification.permission === 'granted' && !document.hasFocus()) {
    try {
      const n = new Notification(T('notif_from', { name: dn(it.from || 'phone') }), { body: it.kind === 'file' ? '📎 ' + it.name : it.text.slice(0, 140), icon: 'icon-192.png', tag: it.id });
      n.onclick = () => { window.focus(); n.close(); };
    } catch (e) {}
  }
}

// 电脑上自动复制手机发来的文字（页面在后台时浏览器不让写剪贴板，就等回到页面时再复制）
let pendingCopy = null;
function autoCopy(text) {
  if (IS_MOBILE || !settings.autoCopy || !navigator.clipboard) return;
  if (!document.hasFocus()) { pendingCopy = text; return; }
  navigator.clipboard.writeText(text).then(() => toast(T('copied_clip')), () => { pendingCopy = text; });
}

// ---------- 发消息 ----------
function sendText(text) {
  if (new Blob([text]).size > TEXT_AS_FILE) {
    sendFiles([new File([text], T('fn_text') + '_' + stamp() + '.txt', { type: 'text/plain' })]);
    return;
  }
  const it = { id: newId(), kind: isLink(text) ? 'link' : 'text', dir: 'out', ts: Date.now(), text, status: 'waiting' };
  addItem(it); deliver(it);
}
function sendFiles(list) {
  for (const f of Array.from(list || [])) {
    const name = safeName(f.name || (T('fn_file') + '_' + stamp()));
    const it = { id: newId(), kind: 'file', dir: 'out', ts: Date.now(), name, size: f.size, status: 'waiting' };
    outFiles.set(it.id, f); setBlob(it.id, f);
    addItem(it); deliver(it);
  }
}
function deliver(it) {
  const ts = openConns();
  if (!ts.length) { update(it.id, { status: 'waiting' }); return; }
  ts.forEach(st => enqueue(st, it));
}
function enqueue(st, it) {
  st.q = st.q.then(() => sendItem(st, it)).catch(e => { console.warn(e); });
}
async function sendItem(st, it) {
  if (!findItem(it.id)) return;               // 已被删除
  if (!st.conn.open) { if (it.status !== 'delivered') update(it.id, { status: 'waiting' }); return; }
  if (it.kind !== 'file') {
    send(st, { t: 'text', id: it.id, text: it.text });
    if (it.status !== 'delivered') update(it.id, { status: 'sent' });
    return;
  }
  const f = outFiles.get(it.id);
  if (!f) { update(it.id, { status: 'failed' }); return; }
  update(it.id, { status: 'sending', progress: 0 });
  send(st, { t: 'file', id: it.id, name: it.name, size: f.size, mime: f.type || '' });
  const dc = st.conn.dataChannel, pc = st.conn.peerConnection;
  const max = (pc && pc.sctp && pc.sctp.maxMessageSize) || CHUNK;
  const chunk = Math.max(16 * 1024, Math.min(CHUNK, max));
  let off = 0;
  while (off < f.size) {
    while (st.conn.open && (dc.bufferedAmount > 4 * MB || st.conn.bufferSize > 0)) await sleep(10);
    if (!st.conn.open || !findItem(it.id)) { if (findItem(it.id)) update(it.id, { status: 'waiting', progress: null }); return; }
    const buf = await f.slice(off, off + chunk).arrayBuffer();
    st.conn.send(buf);
    off += buf.byteLength;
    progress(it.id, f.size ? off / f.size : 1);
  }
  send(st, { t: 'file-end', id: it.id });
  const cur = findItem(it.id);
  if (cur && cur.status !== 'delivered') update(it.id, { status: 'sent', progress: null });
}
function flushWaiting(st) {
  // 连上之后，把之前没送达的内容补发（文字 10 分钟内、本次打开页面后选的文件）
  const now = Date.now();
  items.filter(it => it.dir === 'out' && (it.status === 'waiting' || it.status === 'sent' || it.status === 'sending'))
    .filter(it => it.kind === 'file' ? outFiles.has(it.id) : (it.status === 'waiting' || now - it.ts < 10 * 60 * 1000))
    .reverse()
    .forEach(it => enqueue(st, it));
}

// ---------- 剪贴板 ----------
async function readClipboard() {
  if (!navigator.clipboard) throw new Error(T('clip_unsupported'));
  if (navigator.clipboard.read) {
    try {
      const list = await navigator.clipboard.read();
      for (const ci of list) {
        const img = ci.types.find(t => t.startsWith('image/'));
        if (img) { const b = await ci.getType(img); return { file: new File([b], T('fn_shot') + '_' + stamp() + '.' + (img.split('/')[1] || 'png'), { type: img }) }; }
      }
      for (const ci of list) {
        if (ci.types.includes('text/plain')) { const t = await (await ci.getType('text/plain')).text(); if (t.trim()) return { text: t }; }
      }
      return null;
    } catch (e) { /* 有的浏览器只支持 readText */ }
  }
  const t = await navigator.clipboard.readText();
  return t && t.trim() ? { text: t } : null;
}
async function sendClipboard() {
  try {
    const r = await readClipboard();
    if (!r) { toast(T('clip_empty'), true); return false; }
    if (r.text) sendText(r.text.trim()); else sendFiles([r.file]);
    return true;
  } catch (e) { toast(T('clip_read_failed'), true); return false; }
}
async function answerClipRequest(st) {
  if (!document.hasFocus()) {
    send(st, { t: 'notice', bad: true, code: 'clip_bg', text: T('notice_clip_bg', { name: dnS(ME) }) });
    return;
  }
  try {
    const r = await readClipboard();
    if (!r) { send(st, { t: 'notice', bad: true, code: 'clip_empty', text: T('notice_clip_empty', { name: dnS(ME) }) }); return; }
    if (r.text) sendText(r.text.trim()); else sendFiles([r.file]);
  } catch (e) {
    send(st, { t: 'notice', bad: true, code: 'clip_denied', text: T('notice_clip_denied', { name: dnS(ME) }) });
  }
}

// ---------- 设备名 ----------
function renderMe() { document.querySelectorAll('.meName').forEach(el => { el.textContent = dn(ME); }); }
function rename() {
  const cur = String(store.get('ls_name', '') || '');
  const v = prompt(T('rename_prompt'), cur || dn(deviceName()));
  if (v === null) return;
  const name = v.trim().slice(0, 30);
  if (!name || name === dn(deviceName()) || name === deviceName()) store.del('ls_name'); else store.set('ls_name', name);
  ME = myName();
  for (const st of openConns()) send(st, { t: 'hello', name: ME, v: VERSION, kind: KIND });   // 对方马上看到新名字
  renderMe(); toast(T('renamed', { name: dn(ME) }));
}

// ---------- 版本 ----------
function cmpVer(a, b) {
  const x = String(a || '0').split('.').map(Number), y = String(b || '0').split('.').map(Number);
  for (let i = 0; i < Math.max(x.length, y.length); i++) { const d = (x[i] || 0) - (y[i] || 0); if (d) return d; }
  return 0;
}
const verLabel = v => v ? 'v' + v : T('ver_old');
function checkVersion(st) {
  if (st.verChecked) return; st.verChecked = true;
  const d = cmpVer(st.ver, VERSION);
  const vv = !st.ver ? '' : I18N.lang === 'zh' ? '（v' + st.ver + '）' : ' (v' + st.ver + ')';
  if (d < 0) toast(T('ver_other_old', { name: dnS(st.name), v: vv, me: 'v' + VERSION }));
  else if (d > 0) toast(T('ver_self_old', { name: dnS(st.name), v: verLabel(st.ver), me: 'v' + VERSION }), true);
}
function renderHostWarn() {
  if (role !== 'host') return;
  const w = $('#hostWarn'); w.hidden = !hostWarn; if (hostWarn) w.textContent = T('host_no_direct', { name: dnS(hostWarn.name) });
}

// ---------- 状态显示 ----------
// 扫码连上的那台设备（可能是电脑，也可能是另一台手机）
function hostRaw() { const live = openConns(); return (live.length && live[0].name) || (pairing && pairing.name) || 'computer'; }
const hostName = () => dnS(hostRaw());
function showNotice() {
  const v = Object.assign({}, noticeKey.v || {});
  if (v.name) v.name = dnS(v.name);
  $('#noticeText').textContent = T(noticeKey.k, v); $('#notice').hidden = false;
}
function setStatus() {
  const s = $('#status'), label = s.querySelector('span');
  const live = openConns();
  let ok = false, text;
  if (fatal) text = T('s_error');
  else if (role === 'host') {
    if (live.length) { ok = true; text = T('s_connected', { names: live.map(x => dn(x.name)).join(T('list_sep')) }); }
    else if (!serverOk) text = T('s_server');
    else text = T(Object.keys(devices).length ? 's_wait_open' : 's_wait_scan');
  } else {
    if (live.length) { ok = true; text = T('s_connected', { names: dn(live[0].name) }); }
    else if (!serverOk) text = T('s_server');
    else if (hostOffline) text = T('s_host_off', { name: hostName() });
    else if (directFails) text = T('s_no_direct', { name: hostName() });
    else text = T('s_connecting', { name: hostName() });
  }
  s.classList.toggle('ok', ok); s.classList.toggle('bad', !ok && (!!fatal || hostOffline));
  label.textContent = text;
  const f = $('#fatal'); f.hidden = !fatal; f.textContent = fatal ? T(fatal) : '';
  if (role === 'guest') {
    $('#gState').textContent = live.length ? T('g_connected') : !serverOk ? T('s_server') : hostOffline ? T('g_host_off', { name: hostName() })
      : directFails ? T('s_no_direct', { name: hostName() }) : T('g_connecting');
    $('#gVer').textContent = live.length ? verLabel(live[0].ver) : '';
    $('#gVer').classList.toggle('old', !!live.length && cmpVer(live[0].ver, VERSION) !== 0);
    $('#gName').textContent = dn(hostRaw());
    const hk = (live.length && live[0].kind) || (pairing && pairing.kind) || '';
    const phoneHost = hk ? hk === 'phone' : isPhoneName(hostRaw());
    $('#gIcon').textContent = phoneHost ? '📱' : '💻';
    const pl = $('#pullLabel'); pl.dataset.i18n = phoneHost ? 'btn_pull_clip_phone' : 'btn_pull_clip'; pl.textContent = T(pl.dataset.i18n);
    $('#gHelp').hidden = !!live.length;
    $('#gHelp').textContent = directFails && !hostOffline ? T('help_no_direct', { name: hostName() }) : T('guest_help');
  }
  $('#mobileHostHint').hidden = !(role === 'host' && IS_MOBILE && !live.length);
}
function ago(t) {
  if (!t) return T('ago_offline');
  const s = (Date.now() - t) / 1000;
  if (s < 60) return T('ago_now');
  if (s < 3600) return T('ago_min', { n: Math.floor(s / 60) });
  if (s < 86400) return T('ago_hour', { n: Math.floor(s / 3600) });
  return T('ago_day', { n: Math.floor(s / 86400) });
}
function renderPeers() {
  if (role !== 'host') return;
  const ids = Object.keys(devices).sort((a, b) => (devices[b].last || 0) - (devices[a].last || 0));
  $('#peers').innerHTML = ids.length ? ids.map(did => {
    const d = devices[did], st = conns.get(did), on = !!(st && st.conn.open);
    return '<li><i class="' + (on ? 'on' : '') + '"></i><span class="pn">' + devIcon(d.name, d.kind) + esc(dn(d.name)) +
      ' <small class="pv' + (cmpVer(d.ver, VERSION) !== 0 ? ' old' : '') + '">' + esc(verLabel(d.ver)) + '</small>' +
      '</span><span class="pt">' + esc(on ? T('online') : ago(d.last)) + '</span><button class="linkbtn" data-rm="' + esc(did) + '" type="button">' + esc(T('remove')) + '</button></li>';
  }).join('') : '<li class="none">' + esc(T('no_devices')) + '</li>';
}

// ---------- 事件绑定 ----------
function bind() {
  const ta = $('#txt');
  const doSend = () => {
    const t = ta.value;
    if (!t.trim()) { ta.focus(); return; }
    sendText(t.trim()); ta.value = '';
    if (!openConns().length) toast(role === 'host' ? T('toast_not_connected_host') : T('toast_not_connected_guest', { name: hostName() }));
  };
  $('#btnSend').onclick = doSend;
  ta.addEventListener('keydown', e => {
    if (!IS_MOBILE && e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); doSend(); }
  });
  $('#btnFile').onclick = () => $('#file').click();
  $('#file').onchange = e => { const fs = Array.from(e.target.files || []); e.target.value = ''; sendFiles(fs); };
  $('#btnPull').onclick = () => {
    if (role === 'host') { sendClipboard(); return; }
    const live = openConns();
    if (!live.length) { toast(T('toast_no_pc', { name: hostName() }), true); return; }
    send(live[0], { t: 'clip-req' });
    toast(T('toast_asking_clip', { name: hostName() }));
  };
  $('#btnClear').onclick = () => {
    if (!items.length) return;
    if (!confirm(T('confirm_clear'))) return;
    items.forEach(it => dropBlob(it.id)); items = []; idb.clear(); saveItems(); render();
  };
  $('#feed').addEventListener('click', e => {
    const b = e.target.closest('[data-act]'); if (!b) return;
    const li = b.closest('.item'), id = li && li.dataset.id, it = findItem(id); if (!it) return;
    const act = b.dataset.act;
    if (act === 'copy') copyText(it.text);
    else if (act === 'more') { const c = li.querySelector('.txt').classList.toggle('clamp'); b.textContent = T(c ? 'act_more' : 'act_less'); }
    else if (act === 'open') { const bl = blobs.get(id); if (bl) { if (canOpen(bl.blob.type)) window.open(bl.url, '_blank'); else downloadBlob(id, it.name); } }
    else if (act === 'share') shareItem(it);
    else if (act === 'del') { items = items.filter(x => x.id !== id); dropBlob(id); saveItems(); render(); }
  });

  const resetTitle = () => { unread = 0; document.title = T('title'); };
  window.addEventListener('focus', () => {
    resetTitle();
    if (pendingCopy && navigator.clipboard) {
      const t = pendingCopy; pendingCopy = null;
      navigator.clipboard.writeText(t).then(() => toast(T('copied_received')), () => {});
    }
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    resetTitle();
    // 手机切回来：检查连接是不是还活着
    if (peer && !peer.destroyed && peer.disconnected) { try { peer.reconnect(); } catch (e) {} }
    for (const st of conns.values()) {
      const pc = st.conn.peerConnection;
      if (pc && ['disconnected', 'failed', 'closed'].includes(pc.iceConnectionState)) { try { st.conn.close(); } catch (e) {} continue; }
      st.waitPong = 0;
    }
    if (role === 'guest') { pingAll(); connectHost(); }
  });
  window.addEventListener('pageshow', e => { if (e.persisted && role === 'guest') connectHost(); });
  // 页面开着时又打开了一个配对链接（只改了 # 后面），重新加载才能按新链接配对
  window.addEventListener('hashchange', () => {
    const c = new URLSearchParams(location.hash.slice(1)).get('c');
    if (c && c !== hostId && c !== myHostId) location.reload();
  });

  // 二维码 / 配对
  if (role === 'host') {
    $('#qr').innerHTML = QR.svg(pairUrl());
    $('#pairLink').textContent = pairUrl();
    // 手机上用系统分享（AirDrop、信息、微信…），电脑上复制；都会说明这个链接是干什么的
    const canShareLink = IS_MOBILE && !!navigator.share;
    if (canShareLink) { const bl = $('#btnCopyLink'); bl.dataset.i18n = 'share_link'; bl.textContent = T('share_link'); }
    $('#btnCopyLink').onclick = () => {
      if (canShareLink) {
        navigator.share({ title: 'LanShare', text: T('share_text'), url: pairUrl() }).catch(e => { if (e && e.name !== 'AbortError') copyText(pairUrl(), 'copied_link'); });
      } else copyText(pairUrl(), 'copied_link');
    };
    $('#btnNewQr').onclick = async () => {
      if (!confirm(T('confirm_new_qr'))) return;
      for (const st of openConns()) send(st, { t: 'unpaired', reason: 'reset' });
      await sleep(800);
      store.set('ls_hostid', 'ls-' + rid(16));
      devices = {}; saveDevices();
      reloadWith('flash_new_qr');
    };
    $('#peers').addEventListener('click', e => { const b = e.target.closest('[data-rm]'); if (b) removeDevice(b.dataset.rm); });
  } else {
    $('#btnUnpair').onclick = unpairSelf;
  }
  // 打开了一个之前解除过配对的链接：问一下要不要重新配对
  if (repairOffer) {
    $('#repairCard').hidden = false;
    $('#btnRepair').onclick = () => {
      unpairedFrom = unpairedFrom.filter(x => x !== repairOffer); store.set('ls_unpaired', unpairedFrom);
      notices = notices.filter(n => n.host !== repairOffer); saveNotices();
      pairing = { host: repairOffer, key: '' }; savePairing();
      reloadWith('', repairOffer);
    };
    $('#btnNoRepair').onclick = () => { $('#repairCard').hidden = true; history.replaceState(null, '', cleanUrl() + (role === 'guest' ? '#c=' + hostId : '')); };
  }
  let msg = null; try { const raw = sessionStorage.getItem('ls_flash'); sessionStorage.removeItem('ls_flash'); if (raw) { try { msg = JSON.parse(raw); } catch (e) { msg = { k: raw }; } } } catch (e) {}
  if (msg && msg.k) { noticeKey = msg; showNotice(); }
  else if (openedOwnLink) { noticeKey = { k: 'own_link' }; showNotice(); }
  $('#btnNoticeX').onclick = () => { $('#notice').hidden = true; };

  // 电脑端设置
  const bindChk = (sel, key, before) => {
    const el = $(sel); el.checked = !!settings[key];
    el.onchange = async () => {
      if (before && el.checked && !(await before())) { el.checked = false; return; }
      settings[key] = el.checked; saveSettings();
    };
  };
  bindChk('#optCopy', 'autoCopy');
  bindChk('#optDownload', 'autoDownload');
  bindChk('#optNotify', 'notify', async () => {
    if (!('Notification' in window)) { toast(T('notif_unsupported'), true); return false; }
    const p = await Notification.requestPermission();
    if (p !== 'granted') { toast(T('notif_denied'), true); return false; }
    return true;
  });
  if (settings.notify && (!('Notification' in window) || Notification.permission !== 'granted')) $('#optNotify').checked = false;

  // 拖拽和粘贴
  const drop = $('#drop'); let depth = 0;
  const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).indexOf('Files') >= 0;
  addEventListener('dragenter', e => { if (hasFiles(e)) { depth++; drop.classList.add('on'); e.preventDefault(); } });
  addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; drop.classList.remove('on'); } });
  addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
  addEventListener('drop', e => {
    depth = 0; drop.classList.remove('on');
    if (hasFiles(e)) { e.preventDefault(); sendFiles(e.dataTransfer.files); }
  });
  addEventListener('paste', e => {
    const cd = e.clipboardData; if (!cd) return;
    if (cd.files && cd.files.length) { e.preventDefault(); sendFiles(cd.files); return; }
    if (e.target !== ta) { const t = cd.getData('text'); if (t) { e.preventDefault(); ta.value = t; ta.focus(); } }
  });

  $('#ver').textContent = 'v' + VERSION;
  $('#verTop').textContent = 'v' + VERSION;
  // 中转服务器设置
  const relayState = () => { $('#relayState').textContent = T(turnCfg ? 'relay_on_state' : 'relay_off_state'); $('#relayState').classList.toggle('on', !!turnCfg); };
  relayState(); relayStateFn = relayState;
  if (turnCfg) { $('#turnServer').value = turnCfg.server || ''; $('#turnUser').value = turnCfg.user || ''; $('#turnPass').value = turnCfg.pass || ''; }
  const turnMsg = (k, bad) => { const m = $('#turnMsg'); m.textContent = T(k); m.classList.toggle('bad', !!bad); m.classList.toggle('ok', !bad && k !== 'relay_testing'); };
  $('#btnTurnSave').onclick = async () => {
    const cfg = { server: $('#turnServer').value.trim(), user: $('#turnUser').value.trim(), pass: $('#turnPass').value };
    if (!cfg.server) { turnMsg('relay_need_server', true); return; }
    const b = $('#btnTurnSave'); b.disabled = true; turnMsg('relay_testing');
    let ok = false; try { ok = await testTurn(cfg); } catch (e) { console.warn(e); }
    b.disabled = false;
    if (!ok) { turnMsg('relay_fail', true); return; }
    store.set('ls_turn', cfg);
    reloadWith('relay_on', role === 'guest' ? hostId : '');   // 重新加载后用新的中转设置连接
  };
  $('#btnTurnClear').onclick = () => {
    $('#turnServer').value = $('#turnUser').value = $('#turnPass').value = '';
    if (!turnCfg) { $('#turnMsg').textContent = ''; return; }
    store.del('ls_turn'); reloadWith('relay_off', role === 'guest' ? hostId : '');
  };
  document.querySelectorAll('.btnRename').forEach(b => { b.onclick = rename; });
  renderMe();

  // 中文 / English 切换：不刷新页面，连接不会断
  $('#btnLang').onclick = () => {
    I18N.set(I18N.lang === 'zh' ? 'en' : 'zh');
    document.title = T('title');
    if (noticeKey) showNotice();
    $('#feed').innerHTML = '';
    render(); renderPeers(); setStatus(); renderHostWarn(); renderMe(); if (relayStateFn) relayStateFn();
  };
}

function pingAll() {
  for (const st of conns.values()) {
    if (!st.conn.open) continue;
    if (st.waitPong && Date.now() - st.waitPong > 8000) { try { st.conn.close(); } catch (e) {} continue; }
    if (!st.waitPong) st.waitPong = Date.now();
    send(st, { t: 'ping' });
  }
}

async function loadStoredBlobs() {
  for (const it of items) {
    if (it.kind !== 'file' || it.dir !== 'in' || !it.stored || blobs.has(it.id)) continue;
    try {
      const b = await idb.get(it.id);
      if (b) { setBlob(it.id, b); renderItem(it); } else update(it.id, { stored: false });
    } catch (e) { /* 隐私模式等情况下没有 IndexedDB */ }
  }
}

// ---------- 启动 ----------
document.title = T('title');
bind();
render();
renderPeers();
setStatus();
loadStoredBlobs();
loadTurn().then(startPeer);
setInterval(() => {
  if (document.hidden) return;
  if (role === 'guest') { pingAll(); if (!openConns().length) connectHost(); }
  deliverNotices();
}, 5000);
setInterval(renderPeers, 30000);   // 更新“几分钟前在线”

// 测试用
window.__ls = { get items() { return items; }, get conns() { return conns; }, get devices() { return devices; },
  get notices() { return notices; }, get pairing() { return pairing; }, blobs, role, pairUrl };
})();
