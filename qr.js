/*
 * 极简二维码生成器（字节模式，纠错等级 M），无依赖。
 * QR.matrix(text) -> boolean[][]（true = 黑块）
 * QR.svg(text)    -> SVG 字符串
 */
(function (global) {
  'use strict';
  const ECC = [-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28,
    28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28];
  const BLK = [-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25,
    26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49];
  const MASKS = [
    (x, y) => (x + y) % 2,
    (x, y) => y % 2,
    (x, y) => x % 3,
    (x, y) => (x + y) % 3,
    (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2,
    (x, y) => x * y % 2 + x * y % 3,
    (x, y) => (x * y % 2 + x * y % 3) % 2,
    (x, y) => ((x + y) % 2 + x * y % 3) % 2,
  ];

  function rawModules(v) {
    let r = (16 * v + 128) * v + 64;
    if (v >= 2) {
      const n = Math.floor(v / 7) + 2;
      r -= (25 * n - 10) * n - 55;
      if (v >= 7) r -= 36;
    }
    return r;
  }
  const dataCw = v => Math.floor(rawModules(v) / 8) - ECC[v] * BLK[v];

  function gfMul(x, y) {
    let z = 0;
    for (let i = 7; i >= 0; i--) {
      z = (z << 1) ^ ((z >>> 7) * 0x11D);
      z ^= ((y >>> i) & 1) * x;
    }
    return z;
  }
  function rsDivisor(d) {
    const r = new Array(d - 1).fill(0).concat([1]);
    let root = 1;
    for (let i = 0; i < d; i++) {
      for (let j = 0; j < d; j++) {
        r[j] = gfMul(r[j], root);
        if (j + 1 < d) r[j] ^= r[j + 1];
      }
      root = gfMul(root, 2);
    }
    return r;
  }
  function rsRemainder(data, div) {
    const r = new Array(div.length).fill(0);
    for (const b of data) {
      const f = b ^ r.shift();
      r.push(0);
      for (let i = 0; i < div.length; i++) r[i] ^= gfMul(div[i], f);
    }
    return r;
  }

  function penalty(m) {
    const n = m.length;
    const rows = m.map(r => r.map(v => (v ? '1' : '0')).join(''));
    const cols = [];
    for (let x = 0; x < n; x++) { let s = ''; for (let y = 0; y < n; y++) s += rows[y][x]; cols.push(s); }
    let s = 0;
    for (const line of rows.concat(cols)) {
      for (const run of line.match(/0{5,}|1{5,}/g) || []) s += run.length - 2;
      s += 40 * (line.match(/(?=10111010000|00001011101)/g) || []).length;
    }
    for (let y = 0; y < n - 1; y++) {
      const a = rows[y], b = rows[y + 1];
      for (let x = 0; x < n - 1; x++) if (a[x] === a[x + 1] && a[x] === b[x] && a[x] === b[x + 1]) s += 3;
    }
    let dark = 0;
    for (const r of rows) for (const c of r) if (c === '1') dark++;
    const tot = n * n;
    s += 10 * Math.max(0, Math.floor((Math.abs(dark * 20 - tot * 10) + tot - 1) / tot) - 1);
    return s;
  }

  function matrix(text) {
    const data = new TextEncoder().encode(text);
    let ver, cap, ccb;
    for (ver = 1; ver <= 40; ver++) {
      cap = dataCw(ver) * 8;
      ccb = ver < 10 ? 8 : 16;
      if (4 + ccb + data.length * 8 <= cap) break;
    }
    if (ver > 40) throw new Error('二维码内容太长');

    const bits = [];
    const put = (v, n) => { for (let i = n - 1; i >= 0; i--) bits.push((v >>> i) & 1); };
    put(4, 4);
    put(data.length, ccb);
    for (const b of data) put(b, 8);
    put(0, Math.min(4, cap - bits.length));
    put(0, (8 - bits.length % 8) % 8);
    for (let pad = 0xEC; bits.length < cap; pad ^= 0xEC ^ 0x11) put(pad, 8);
    const dcw = [];
    for (let i = 0; i < cap; i += 8) {
      let v = 0;
      for (let j = 0; j < 8; j++) v = (v << 1) | bits[i + j];
      dcw.push(v);
    }

    const nblk = BLK[ver], ecl = ECC[ver];
    const raw = Math.floor(rawModules(ver) / 8);
    const nshort = nblk - raw % nblk;
    const shortlen = Math.floor(raw / nblk);
    const div = rsDivisor(ecl);
    const blocks = [];
    for (let i = 0, k = 0; i < nblk; i++) {
      const n = shortlen - ecl + (i < nshort ? 0 : 1);
      let dat = dcw.slice(k, k + n);
      k += n;
      const ecc = rsRemainder(dat, div);
      if (i < nshort) dat = dat.concat([0]);
      blocks.push(dat.concat(ecc));
    }
    const all = [];
    for (let i = 0; i < blocks[0].length; i++) {
      for (let j = 0; j < blocks.length; j++) {
        if (i !== shortlen - ecl || j >= nshort) all.push(blocks[j][i]);
      }
    }

    const size = ver * 4 + 17;
    const mod = Array.from({ length: size }, () => new Array(size).fill(false));
    const fn = Array.from({ length: size }, () => new Array(size).fill(false));
    const setf = (x, y, v) => { mod[y][x] = v; fn[y][x] = true; };

    for (let i = 0; i < size; i++) { setf(6, i, i % 2 === 0); setf(i, 6, i % 2 === 0); }
    for (const [cx, cy] of [[3, 3], [size - 4, 3], [3, size - 4]]) {
      for (let dy = -4; dy <= 4; dy++) {
        for (let dx = -4; dx <= 4; dx++) {
          const x = cx + dx, y = cy + dy;
          const d = Math.max(Math.abs(dx), Math.abs(dy));
          if (x >= 0 && x < size && y >= 0 && y < size) setf(x, y, d !== 2 && d !== 4);
        }
      }
    }
    if (ver > 1) {
      const na = Math.floor(ver / 7) + 2;
      const step = Math.floor((ver * 8 + na * 3 + 5) / (na * 4 - 4)) * 2;
      const pos = [6];
      const rest = [];
      for (let i = 0; i < na - 1; i++) rest.push(size - 7 - i * step);
      rest.sort((a, b) => a - b);
      pos.push(...rest);
      for (let i = 0; i < na; i++) {
        for (let j = 0; j < na; j++) {
          if ((i === 0 && j === 0) || (i === 0 && j === na - 1) || (i === na - 1 && j === 0)) continue;
          for (let dy = -2; dy <= 2; dy++) {
            for (let dx = -2; dx <= 2; dx++) setf(pos[i] + dx, pos[j] + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
          }
        }
      }
    }

    function drawFormat(mask) {
      const d = mask; // 纠错等级 M 的格式位是 00
      let r = d;
      for (let i = 0; i < 10; i++) r = (r << 1) ^ ((r >>> 9) * 0x537);
      const b = ((d << 10) | r) ^ 0x5412;
      const g = i => ((b >>> i) & 1) === 1;
      for (let i = 0; i < 6; i++) setf(8, i, g(i));
      setf(8, 7, g(6)); setf(8, 8, g(7)); setf(7, 8, g(8));
      for (let i = 9; i < 15; i++) setf(14 - i, 8, g(i));
      for (let i = 0; i < 8; i++) setf(size - 1 - i, 8, g(i));
      for (let i = 8; i < 15; i++) setf(8, size - 15 + i, g(i));
      setf(8, size - 8, true);
    }
    drawFormat(0);
    if (ver >= 7) {
      let r = ver;
      for (let i = 0; i < 12; i++) r = (r << 1) ^ ((r >>> 11) * 0x1F25);
      const b = (ver << 12) | r;
      for (let i = 0; i < 18; i++) {
        const v = ((b >>> i) & 1) === 1;
        const a = size - 11 + i % 3, c = Math.floor(i / 3);
        setf(a, c, v); setf(c, a, v);
      }
    }

    let i = 0;
    const total = all.length * 8;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      const upward = ((right + 1) & 2) === 0;
      for (let vert = 0; vert < size; vert++) {
        const y = upward ? size - 1 - vert : vert;
        for (let j = 0; j < 2; j++) {
          const x = right - j;
          if (!fn[y][x] && i < total) {
            mod[y][x] = ((all[i >>> 3] >>> (7 - (i & 7))) & 1) === 1;
            i++;
          }
        }
      }
    }

    const applyMask = m => {
      const f = MASKS[m];
      for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) if (!fn[y][x] && f(x, y) === 0) mod[y][x] = !mod[y][x];
    };
    let best = 0, bestScore = Infinity;
    for (let m = 0; m < 8; m++) {
      applyMask(m); drawFormat(m);
      const sc = penalty(mod);
      if (sc < bestScore) { best = m; bestScore = sc; }
      applyMask(m);
    }
    applyMask(best); drawFormat(best);
    return mod;
  }

  function svg(text, border) {
    border = border == null ? 3 : border;
    const m = matrix(text), n = m.length + border * 2;
    let path = '';
    m.forEach((row, y) => row.forEach((v, x) => { if (v) path += 'M' + (x + border) + ',' + (y + border) + 'h1v1h-1z'; }));
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + n + ' ' + n + '" shape-rendering="crispEdges">' +
      '<rect width="100%" height="100%" fill="#fff"/><path d="' + path + '" fill="#000"/></svg>';
  }

  global.QR = { matrix, svg };
})(typeof window !== 'undefined' ? window : globalThis);
