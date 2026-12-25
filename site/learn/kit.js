// A keyed SVG renderer and the hardware every lesson is drawn with.
// All art here is original and generic: no vendor marks, no product likenesses.

const NS = 'http://www.w3.org/2000/svg';

/** h('rect', {k:'key', c:'class', x:1}, kids | text) */
export const h = (tag, at = {}, kids) => ({ tag, at, kids });

/** Patch `host` to match `nodes`, reusing elements by key so CSS transitions run. */
export function paint(host, nodes) {
  const old = new Map();
  for (const el of [...host.children]) old.set(el.__k, el);
  let i = 0, at = null;
  for (const n of nodes.flat(Infinity)) {
    if (!n) continue;
    const key = n.at.k ?? `${n.tag}${i}`;
    i += 1;
    let el = old.get(key);
    if (!el || el.tagName !== n.tag) {
      el?.remove();
      el = document.createElementNS(NS, n.tag);
      el.__k = key;
      el.__a = {};
    }
    old.delete(key);
    for (const a in el.__a) if (!(a in n.at)) el.removeAttribute(a === 'c' ? 'class' : a);
    for (const a in n.at) {
      if (a === 'k' || el.__a[a] === n.at[a]) continue;
      if (a === 'style') el.style.cssText = n.at[a];
      else el.setAttribute(a === 'c' ? 'class' : a, n.at[a]);
    }
    el.__a = n.at;
    if (Array.isArray(n.kids)) paint(el, n.kids);
    else if (n.kids !== undefined && el.textContent !== String(n.kids)) el.textContent = n.kids;
    const next = at ? at.nextSibling : host.firstChild;
    if (el !== next) host.insertBefore(el, next);
    at = el;
  }
  for (const el of old.values()) el.remove();
}

export const T = (x, y, text, c = '', at = {}) => h('text', { x, y, c: `t ${c}`, ...at }, text);
export const R = (k, x, y, width, height, c, rx = 3, at = {}) =>
  h('rect', { k, x, y, width: Math.max(0, width), height: Math.max(0, height), rx, c, ...at });
export const P = (k, d, c, at = {}) => h('path', { k, d, c, ...at });
export const G = (k, x, y, kids, at = {}) =>
  h('g', { k, style: `transform:translate(${x}px,${y}px)`, ...at }, kids);

export const range = (n, f = (i) => i) => Array.from({ length: Math.max(0, n) }, (_, i) => f(i));
export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const gb = (v) => (v >= 100 ? v.toFixed(0) : v.toFixed(1)) + ' GB';

/** A grid of memory cells. `kinds[i]` is a class suffix: w k o x, or '' for empty. */
export function cells(k, x, y, w, hgt, cols, kinds, lit = () => false) {
  const rows = Math.ceil(kinds.length / cols);
  const gx = 3, cw = (w - gx * (cols - 1)) / cols, ch = Math.min(26, (hgt - gx * (rows - 1)) / rows);
  return kinds.map((kind, i) =>
    R(`${k}${i}`, x + (i % cols) * (cw + gx), y + Math.floor(i / cols) * (ch + gx), cw, ch,
      `cell m${kind || 'e'}${lit(i) ? ' lit' : ''}`, 2.5));
}

/** A processor: pins, package, and an n×n array of compute units, `lit` of them working. */
export function die(k, x, y, s, lit = 0, { n = 4, label } = {}) {
  const pad = s * 0.14, u = (s - pad * 2) / n, pins = range(6);
  return [
    ...pins.flatMap((i) => {
      const p = s * (0.15 + i * 0.14);
      return [
        P(`${k}t${i}`, `M${x + p} ${y - 5}v5M${x + p} ${y + s}v5`, 'sd thin'),
        P(`${k}l${i}`, `M${x - 5} ${y + p}h5M${x + s} ${y + p}h5`, 'sd thin'),
      ];
    }),
    R(`${k}b`, x, y, s, s, 'f0 sd', 6),
    ...range(n * n, (i) => R(`${k}c${i}`, x + pad + (i % n) * u + 1.5, y + pad + Math.floor(i / n) * u + 1.5,
      u - 3, u - 3, `core${(i * 7) % (n * n) < lit ? ' on' : ''}`, 1.5)),
    label && T(x + s / 2, y + s + 19, label, 'mid dim', { k: `${k}n` }),
  ];
}

/** Data lanes from memory to processor. They move only while `on`. */
export const lanes = (k, x1, x2, y, hgt, n, on) =>
  range(n, (i) => P(`${k}${i}`, `M${x2} ${y + (hgt * (i + 0.5)) / n}H${x1}`, `lane${on ? ' flow' : ''}`));

/** The housing: a graphics card, a laptop, a desktop board. Contents go inside. */
export function housing(kind, k, x, y, w, hgt) {
  if (kind === 'apple')
    return [
      R(`${k}lid`, x, y, w, hgt, 'f2 sd', 12),
      R(`${k}scr`, x + 8, y + 8, w - 16, hgt - 16, 'f1 sl', 6),
      P(`${k}base`, `M${x - 14} ${y + hgt + 3}h${w + 28}l-9 11h-${w + 10}z`, 'f2 sd'),
      P(`${k}notch`, `M${x + w / 2 - 24} ${y + hgt + 3}q2 5 8 5h32q6 0 8-5`, 'fn sd thin'),
    ];
  if (kind === 'cpu')
    return [
      R(`${k}brd`, x, y, w, hgt, 'f2 sd', 5),
      ...[[7, 7], [w - 7, 7], [7, hgt - 7], [w - 7, hgt - 7]].map(([a, b], i) =>
        h('circle', { k: `${k}s${i}`, cx: x + a, cy: y + b, r: 2.5, c: 'fn sd thin' })),
    ];
  const fingers = Math.floor((w * 0.5) / 8);
  return [
    P(`${k}brk`, `M${x - 9} ${y - 7}h6v${hgt + 20}h-6z`, 'f2 sd'),
    R(`${k}pcb`, x, y, w, hgt, 'f2 sd', 7),
    R(`${k}pwr`, x + w - 46, y - 5, 30, 6, 'f0 sd thin', 1.5),
    ...range(fingers, (i) => R(`${k}f${i}`, x + 26 + i * 8, y + hgt, 5, 8, 'finger', 1)),
  ];
}

/**
 * A machine with its memory drawn as cells. `parts` holds one list of cells per
 * device, so a four-card node is the same call with four lists.
 */
export function machine(k, kind, x, y, w, hgt, { name, parts, cols = 10, lit = 0, laneCount = 6, on = false, hot }) {
  const many = parts.length > 1, gap = 20;
  const cw = many ? (w - gap) / 2 : w, chh = many ? (hgt - gap - 6) / 2 : hgt;
  return parts.flatMap((kinds, d) => {
    const cx = x + (many ? (d % 2) * (cw + gap) : 0), cy = y + (many ? Math.floor(d / 2) * (chh + gap + 6) : 0);
    const key = `${k}${d}`, top = many ? 12 : 32;
    const s = clamp(Math.min(chh - top - 28, cw * 0.24), 30, 104);
    const dy = cy + top + (chh - top - s) / 2 - 4, mx = cx + 20 + s + (many ? 16 : 34);
    return [
      housing(kind, key, cx, cy, cw, chh),
      name && !many && T(cx + 18, cy + 24, name, 'b', { k: `${key}nm` }),
      lanes(`${key}ln`, cx + 20 + s + 6, mx - 5, dy, s, many ? 3 : laneCount, on),
      die(`${key}d`, cx + 18, dy, s, lit, {}),
      cells(`${key}m`, mx, cy + top, cx + cw - mx - 16, chh - top - 16, cols, kinds, hot),
    ];
  });
}

export const person = (k, x, y, c = 'fi', s = 1) =>
  h('g', { k, style: `transform:translate(${x}px,${y}px) scale(${s})`, c }, [
    h('circle', { cx: 0, cy: 0, r: 4.5 }), h('path', { d: 'M-8 15a8 8.5 0 0 1 16 0z' }),
  ]);

/** A run of word chips that wraps inside `w`. Returns [nodes, bottom y]. */
export function chips(k, x, y, w, words, cls = () => '', { hgt = 25, px = 7.1, gap = 5 } = {}) {
  let cx = x, cy = y;
  const out = words.map((word, i) => {
    const cw = Math.max(10, word.length * px + (word ? 13 : 0));
    if (cx + cw > x + w) { cx = x; cy += hgt + gap; }
    const g = G(`${k}${i}`, cx, cy, [
      R('r', 0, 0, cw, hgt, `chip ${cls(i)}`, 5),
      word && T(cw / 2, hgt / 2 + 4.5, word, `mid mono ${cls(i)}`),
    ]);
    cx += cw + gap;
    return g;
  });
  return [out, cy + hgt];
}

/** Text broken into lines of at most `chars`. */
export function para(k, x, y, chars, text, c = '', lead = 18) {
  const out = [''];
  for (const word of text.split(' ')) { if ((out.at(-1) + word).length >= chars) out.push(''); out[out.length - 1] += (out.at(-1) ? ' ' : '') + word; }
  return out.map((line, i) => T(x, y + i * lead, line, c, { k: `${k}${i}` }));
}

export const tick = (k, x, y, c = 'sa') => P(k, `M${x} ${y}l4 4 7-9`, `fn ${c} wide`);
export const cross = (k, x, y, c = 'sr', s = 8) => P(k, `M${x} ${y}l${s} ${s}m0-${s}l-${s} ${s}`, `fn ${c} wide`);

/** Small line icons, one per lesson, on a 40×40 field centred at 0,0. */
export const glyph = {
  model: 'M-13-11h26v7h-26zM-13-3h26v7h-26zM-13 5h26v7h-26zM7-7.5h2M7.500 .5h2M7.500 8.500h2',
  tokens: 'M-15-6h7v12h-7zM-5-6h9v12h-9zM7-6h5v12h-5M15-8v16',
  memory: 'M-14-10h28v18h-28zM-9 12v-4M-3 12v-4M3 12v-4M9 12v-4M-9-5v8M-3-5v8M3-5v8M9-5v8',
  attention: 'M-13-11v3M-7-11v3M7-11v3M13-11v3M-13-8q0 9 6 11M-7-8v11M7-8v11M13-8q0 9-6 11M-12 3h10v8h-10zM2 3h10v8h-10z',
  quantisation: 'M-14 11h6v-20h-6zM-4 11h6v-12h-6zM6 11h6v-6h-6z',
  speed: 'M-14 8a14 14 0 1 1 28 0M0 8l7-10M-14 8h3M11 8h3M0-6v3',
  batching: 'M-15-10h13v6h-13zM1-10h14v6h-14zM-15-2h20v6h-20zM8-2h7v6h-7zM-15 6h8v6h-8zM-4 6h19v6h-19z',
  caching: 'M-14 12h28M-14 0h28M-11-11h6v11h-6zM-2-8h6v8h-6zM-11 4h6v8h-6zM5 4h6v8h-6z',
  drafting: 'M-14-6h22m-6-5l6 5-6 5M-14 7h10m-5-5l5 5-5 5M4 7h2M10 7h2',
  engines: 'M-6-6h12v12h-12zM-3-11v5M3-11v5M-3 6v5M3 6v5M-11-3h5M-11 3h5M6-3h5M6 3h5',
  proof: 'M-14-9h28M-9 2h18M-9-2v8M9-2v8M4-12v24',
  training: 'M-15-9h11v7h-11zM-15 3h11v7h-11zM-4-5h6l5 5M-4 6h6l5-5M7-4h8v8h-8z',
  adapters: 'M-14-11h16v22h-16zM-9-11v22M-4-11v22M-14-4h16M-14 4h16M6-11h3v22h-3zM12-3h4v6h-4z',
  accelerators: 'M-15-10h8v8h-8zM-4-10h8v8h-8zM7-10h8v8h-8zM-15 3h8v8h-8zM-4 3h8v8h-8zM7 3h8v8h-8zM-7-6h3M4-6h3M-7 7h3M4 7h3M-11-2v5M0-2v5M11-2v5',
  kernels: 'M-14-9h10v18h-10zM-4-4h6M-4 4h6M5-9h9v18h-9zM5-4h-3M5 4h-3M-11-3h4M-11 3h4',
  agents: 'M-10-8h20v14h-20zM-4-2v3M4-2v3M0-8v-5M-14-3v5M14-3v5M-5 11h10',
};
