// Lessons 1-6. Each simulation is state + step + draw. Sizes and speeds come from
// learn.json; anything shown only to give the idea carries an "illustration" badge.
import { D, byId, ctxLabel, size } from './data.js';
import { G, P, R, T, cells, chips, clamp, cross, die, gb, h, housing, lanes, machine, person, range, tick } from './kit.js';

const COMPUTED = ['computed', 'Computed by onpar’s solver'];
const ILLUSTRATION = ['illustration', 'Illustration, not a measurement'];
const ESTIMATE = ['estimate', 'Estimate: a ceiling, not timed'];
const shortName = (id) => byId(D.machines, id).name.replace(/ (SXM|\(.*\))$/, '');
const fill = (n, kind) => range(n, () => kind);

/* 1 ── What a model is ─────────────────────────────────────────────────── */
const EXPERTS = 36;
const WORDS = ['The', 'sky', 'looks', 'blue', 'because', 'air', 'scatters', 'light'];
function loadPlan(s) {
  const k = D.knobs, f = D.four_ways.moe, hw = byId(D.machines, s.card), unit = f.right / EXPERTS;
  const over = (w) => w * k.overhead_fraction + k.overhead_floor_gb;
  const real = f.right + over(f.right), planned = s.count === 'all' ? real : f.wrong + over(f.wrong);
  return { f, hw, unit, real, planned, slots: Math.floor(hw.usable / unit), need: EXPERTS + Math.round(over(f.right) / unit),
    accepted: planned <= hw.usable, loads: real <= hw.usable };
}
const model = {
  size: 400, sizeN: () => 520, ms: 620,
  init: () => ({ card: 'l40s', count: 'all', t: 0 }),
  controls: [
    { k: 'card', label: 'Graphics card', type: 'seg', opts: [['rtx-4090', '24 GB'], ['l40s', '48 GB'], ['h100', '80 GB']] },
    { k: 'count', label: 'Count the memory for', type: 'seg', opts: [['all', 'Every expert'], ['active', 'Only the active ones']] },
  ],
  badge: () => COMPUTED,
  change(s) { s.t = 0; },
  end: (s) => { const p = loadPlan(s); return !p.accepted ? s.t >= 1 : !p.loads ? s.t >= 6 : s.t >= 6 + WORDS.length; },
  step(s) { s.t += 1; },
  draw(s, N) {
    const p = loadPlan(s), t = p.accepted ? s.t : 0, put = Math.min(p.need, Math.round((p.need * Math.min(t, 6)) / 6));
    const kinds = range(p.slots, (i) => (i >= put ? '' : i < EXPERTS ? 'w' : 'o')), spill = Math.max(0, put - p.slots);
    const say = t > 6, live = (i) => say && i < EXPERTS && (i * 5 + t * 11) % EXPERTS < 4;
    const [x, y, w, hh] = N ? [22, 150, 330, 206] : [262, 92, 500, 232];
    const dx = N ? 14 : 24, dy = N ? 14 : 92;
    return [
      // the drive, with the model file in six shards
      R('drv', dx, dy, N ? 332 : 170, N ? 96 : 232, 'f2 sd', 9),
      T(dx + 14, dy + 24, 'On disk', 'b'), T(dx + 14, dy + 43, `${gb(p.f.right)} file`, 'dim'),
      ...range(6, (i) => {
        const fx = N ? dx + 14 + i * 52 : dx + 14, fy = N ? dy + 56 : dy + 58 + i * 26, fw = N ? 44 : 142;
        return [R(`sh${i}`, fx, fy, fw, N ? 28 : 21, `shard${i < t ? ' sent' : ''}`, 3),
          !N && T(fx + 10, fy + 15, `part ${i + 1} of 6`, `small mono ${i < t ? 'dim' : 'onshard'}`)];
      }),
      N ? P('arr', 'M180 114v24', `lane${t > 0 && t <= 6 ? ' flow' : ''}`) : P('arr', 'M198 208H250', `lane fat${t > 0 && t <= 6 ? ' flow' : ''}`),
      machine('gpu', 'nvidia', x, y, w, hh, { name: shortName(s.card), parts: [kinds], cols: N ? 9 : 12, lit: say ? 9 : 0, on: say, hot: live }),
      // the plan ticket
      R('tk', x, N ? 372 : 24, N ? 326 : 500, 44, p.accepted ? 'f1 sl' : 'f1 sr', 8),
      T(x + 14, N ? 391 : 43, `Plan: needs ${gb(p.planned)}`, 'b'), T(x + 14, N ? 407 : 59, `card can use ${gb(p.hw.usable)}`, 'small dim'),
      p.accepted ? tick('tki', x + w - (N ? 36 : 36), N ? 394 : 46) : cross('tki', x + w - 36, N ? 390 : 42),
      // what did not fit
      spill > 0 && T(x, N ? 440 : 358, `${spill} blocks have nowhere to go: out of memory`, 'red b'),
      ...cells('sp', x, N ? 450 : 368, N ? 326 : 500, 22, 20, fill(spill, 'x')),
      !p.accepted && s.t > 0 && T(x, N ? 440 : 358, 'Refused. Nothing was copied.', 'red b'),
      p.loads && p.accepted && T(x, N ? 440 : 358, say ? 'Four blocks light up per word. All 36 stay loaded.' : t ? 'Copying into the card’s memory' : 'Press play to load it', 'dim'),
      ...chips('wd', x, N ? 454 : 372, N ? 330 : 500, WORDS.slice(0, Math.max(0, t - 6)), () => 'acc')[0],
    ];
  },
  say(s) {
    const p = loadPlan(s);
    if (!p.accepted) return `Counting every expert, ${p.f.model} needs ${gb(p.real)}. This card can use ${gb(p.hw.usable)}, so it is refused before anything is copied.`;
    if (!p.loads) return s.t >= 6 ? `The plan said ${gb(p.planned)} and fits. Really it needs ${gb(p.real)}, so loading failed.` : `Counting only the active experts, the plan says ${gb(p.planned)}: looks fine. Watch it load.`;
    return s.count === 'active' ? `It loads here, but the plan was wrong: ${gb(p.planned)} planned, ${gb(p.real)} used.` : `${p.f.model} at 8 bits: ${p.f.total} billion numbers. About ${p.f.active} billion work on each word; all of them take up room.`;
  },
};

/* 2 ── Tokens ──────────────────────────────────────────────────────────── */
const ASK = { short: ['Why', 'is', 'the', 'sky', 'blue', '?'], long: range(48, () => '') };
const ANSWER = ['Air', 'scatters', 'blue', 'light', 'more', 'than', 'red', ',', 'so', 'the', 'sky', 'looks', 'blue', '.'];
const phases = (s) => ({ read: s.prompt === 'long' ? 5 : 1, write: s.answer === 'long' ? ANSWER.length : 2 });
const tokens = {
  size: 400, sizeN: () => 545, ms: 480,
  init: () => ({ prompt: 'short', answer: 'long', t: 0 }),
  controls: [
    { k: 'prompt', label: 'You send', type: 'seg', opts: [['short', 'A question'], ['long', 'A long document']] },
    { k: 'answer', label: 'It answers with', type: 'seg', opts: [['short', 'Two tokens'], ['long', 'A sentence']] },
  ],
  badge: () => ILLUSTRATION,
  change(s) { s.t = 0; },
  end: (s) => { const p = phases(s); return s.t >= p.read + p.write; },
  step(s) { s.t += 1; },
  draw(s, N) {
    const p = phases(s), reading = s.t > 0 && s.t <= p.read, out = clamp(s.t - p.read, 0, p.write), writing = out > 0;
    const prompt = ASK[s.prompt], answer = s.answer === 'long' ? ANSWER : ['Blue', '.'];
    const perPrompt = s.prompt === 'long' ? 20 : 4, kv = Math.round((perPrompt * Math.min(s.t, p.read)) / p.read) + out;
    const cols = N ? 9 : 10, total = N ? 54 : 60, w = N ? 18 : 20;
    const kinds = range(total, (i) => (i < w ? 'w' : i < w + kv ? 'k' : ''));
    const [gx, gy, gw, gh] = N ? [22, 138, 328, 194] : [236, 58, 330, 214];
    const unit = (N ? 330 : 740) / 24, x0 = N ? 15 : 20, ty = N ? 480 : 338;
    return [
      T(N ? 15 : 20, N ? 20 : 48, s.prompt === 'long' ? 'Prompt: thousands of tokens' : 'Prompt: 6 tokens', 'b'),
      ...(s.prompt === 'long'
        ? prompt.map((_, i) => R(`pl${i}`, (N ? 15 : 20) + (i % (N ? 16 : 8)) * (N ? 20.5 : 23), (N ? 32 : 62) + Math.floor(i / (N ? 16 : 8)) * 24, 18, 18, `chip ${s.t > 0 ? 'read' : ''}`, 3))
        : chips('pp', N ? 15 : 20, N ? 32 : 62, N ? 330 : 180, prompt, () => (s.t > 0 ? 'read' : ''))[0]),
      machine('g', 'nvidia', gx, gy, gw, gh, { name: 'Graphics card', parts: [kinds], cols, lit: reading ? 16 : writing && s.t < p.read + p.write + 1 ? 3 : 0, laneCount: 8, on: writing, hot: (i) => writing && i < w + kv }),
      T(gx + 18, gy + gh - 10, reading ? 'cores all busy' : writing ? 'waiting for data' : 'idle', `small ${reading ? 'acc' : 'dim'}`),
      T(N ? 15 : 592, N ? 366 : 48, `Answer: ${out} token${out === 1 ? '' : 's'}`, 'b'),
      ...chips('an', N ? 15 : 592, N ? 378 : 62, N ? 330 : 176, answer.slice(0, out), (i) => (i === out - 1 ? 'acc' : 'read'))[0],
      T(x0, ty - 12, 'Time', 'dim small'),
      R('trk', x0, ty, N ? 330 : 740, 30, 'f1 sl', 6),
      R('rd', x0, ty, unit * Math.min(s.t, p.read), 30, 'fd', 6),
      ...range(out, (i) => R(`tk${i}`, x0 + unit * (p.read + i) + 2, ty, unit - 4, 30, 'fa', 3)),
      R('kr', x0, ty + 44, 10, 10, 'fd', 2), T(x0 + 16, ty + 53, N ? 'reading, all at once' : 'reading (prefill): the whole prompt at once', 'small'),
      R('ka', x0 + (N ? 160 : 330), ty + 44, 10, 10, 'fa', 2), T(x0 + (N ? 176 : 346), ty + 53, N ? 'writing, one by one' : 'writing (decode): one token for each full read of the model', 'small'),
    ];
  },
  say(s) {
    const p = phases(s);
    if (!s.t) return 'Press play. First the model reads your prompt, then it writes.';
    if (s.t <= p.read) return 'Reading. Every token of the prompt goes through together, so the processor is busy.';
    if (s.t < p.read + p.write) return `Writing token ${s.t - p.read}. The whole model is read from memory again for each one.`;
    return p.read > p.write ? 'Done. Most of the wait was reading your document.' : 'Done. Most of the wait was writing, one token at a time.';
  },
};

/* 3 ── Where the memory goes ───────────────────────────────────────────── */
const CROWD = [1, 2, 4, 8, 16, 32, 64];
const PREC = [['fp16', '16-bit'], ['q8', '8-bit'], ['q4', '4-bit']];
const memory = {
  size: 405, sizeN: () => 565, ms: 900,
  init: () => ({ model: 'qwen3-30b-a3b', machine: 'm4-max-128', quant: 'q8', ci: 4, users: 1 }),
  controls: [
    { k: 'model', label: 'Model', type: 'select', opts: () => D.models.map((m) => [m.id, m.name]) },
    { k: 'machine', label: 'Machine', type: 'select', opts: () => D.machines.map((m) => [m.id, m.name]) },
    { k: 'quant', label: 'Stored in', type: 'seg', opts: PREC },
    { k: 'ci', label: 'Conversation length', type: 'range', values: range(7), fmt: (i) => `${ctxLabel(i)} tokens` },
    { k: 'users', label: 'People at once', type: 'range', values: CROWD, fmt: String },
  ],
  z: (s) => size(s.machine, s.model, s.quant, s.ci, s.users),
  badge: () => COMPUTED,
  end: (s) => s.users >= 64 || !size(s.machine, s.model, s.quant, s.ci, s.users).fits,
  step(s) { s.users = Math.min(64, s.users * 2); },
  draw(s, N) {
    const z = size(s.machine, s.model, s.quant, s.ci, s.users), four = s.machine === 'h100-x4';
    const total = four ? 128 : N ? 80 : 96, unit = z.has / total;
    const nw = Math.round(z.weights / unit), no = Math.max(1, Math.round(z.overhead / unit)), nk = Math.max(1, Math.round(z.kv / unit));
    const order = [...fill(Math.min(nw, total), 'w'), ...fill(Math.min(no, total), 'o'), ...fill(Math.min(nk, total), 'k')];
    const all = range(total, (i) => order[i] ?? '');
    const parts = four ? range(4, (d) => { const own = all.filter((_, i) => i % 4 === d); return own; }) : [all];
    const [x, y, w, hh] = N ? [22, 74, 326, 214] : [128, 28, 432, 296];
    const px = N ? 15 : 588, py = N ? 372 : 44, heads = Math.min(s.users, N ? 32 : 64), lost = z.need - z.has;
    const line = (i, c, name, v, cls = '') => [
      c && R(`sw${i}`, px, py + i * 27 - 10, 11, 11, c, 2.5), T(px + 18, py + i * 27, name, cls), T(px + (N ? 326 : 178), py + i * 27, gb(v), `end mono ${cls}`),
    ];
    return [
      ...range(heads, (i) => person(`u${i}`, N ? 22 + (i % 16) * 20.5 : 22 + (i % 5) * 19, (N ? 12 : 44) + Math.floor(i / (N ? 16 : 5)) * 23, z.fits ? 'fg' : 'fr', 0.85)),
      machine('m', z.hw.kind, x, y, w, hh, { name: z.hw.name, parts, cols: four ? 8 : N ? 8 : 12, lit: z.fits ? 8 : 0, on: z.fits }),
      !z.fits && T(x, N ? 326 : 366, `${gb(lost)} over: refused`, 'red b'),
      ...cells('ov', x, N ? 334 : 376, w, 15, N ? 16 : 24, fill(z.fits ? 0 : clamp(Math.round(lost / unit), 1, N ? 16 : 48), 'x')),
      line(0, 'mw', 'The model', z.weights), line(1, 'mo', 'Working space', z.overhead), line(2, 'mk', 'Conversations', z.kv),
      P('sum', `M${px} ${py + 68}h${N ? 326 : 178}`, 'sl'),
      line(3.35, null, 'Needs', z.need, z.fits ? 'b' : 'b red'), line(4.35, null, 'Can use', z.has, 'b'),
      R('vd', px, py + 142, N ? 326 : 178, 40, z.fits ? 'fa' : 'fr', 8),
      T(px + (N ? 163 : 89), py + 167, z.fits ? 'Fits' : 'Does not fit', `mid b ${z.fits ? 'onfill' : 'onred'}`),
      !N && T(px, py + 210, z.max ? `Room for ${z.max} at this length` : 'No room for even one', 'small dim'),
    ];
  },
  say(s) {
    const z = size(s.machine, s.model, s.quant, s.ci, s.users), many = `${s.users} ${s.users === 1 ? 'person' : 'people'}`;
    if (z.max === 0) return `${z.m.name} needs ${gb(z.need)} for ${many}. This machine can use ${gb(z.has)}, so it is refused.`;
    return z.fits ? `${many}, ${gb(z.need)} of ${gb(z.has)}. The model has not grown; the conversations take ${gb(z.kv)}.` : `${many} need ${gb(z.need)} and there is ${gb(z.has)}. The most this machine holds is ${z.max}.`;
  },
};

/* 4 ── Attention heads, latents, layers ────────────────────────────────── */
const VIEWS = { gqa: 'Shared notes', mla: 'Compressed notes', hybrid: 'Fewer long memories' };
const attention = {
  size: 425, sizeN: () => 470, ms: 800,
  init: () => ({ view: 'gqa', count: 'right', ci: 4 }),
  controls: [
    { k: 'view', label: 'Design', type: 'seg', opts: Object.entries(VIEWS) },
    { k: 'count', label: 'Size it', type: 'seg', opts: [['right', 'The right way'], ['wrong', 'The common wrong way']] },
    { k: 'ci', label: 'Conversation length', type: 'range', values: range(7), fmt: (i) => `${ctxLabel(i)} tokens` },
  ],
  badge: () => COMPUTED,
  end: (s) => s.ci >= 6,
  step(s) { s.ci = Math.min(6, s.ci + 1); },
  draw(s, N) {
    const f = D.four_ways[s.view], bad = s.count === 'wrong', W = N ? 330 : 500, x0 = N ? 15 : 24, out = [];
    const cap = (t, y, c = 'dim') => T(x0, y, t, c);
    if (s.view === 'gqa') {
      const step = W / 64, y1 = 74, y2 = N ? 168 : 230;
      out.push(cap(`${f.heads} attention heads, each looking for something`, 42, 'b'));
      for (const i of range(64)) {
        const g = Math.floor(i / 8), hx = x0 + step * (i + 0.5), gx = x0 + step * 8 * (g + 0.5), to = bad ? hx : gx;
        out.push(P(`ln${i}`, `M${hx} ${y1 + 5}C${hx} ${y1 + 50} ${to} ${y2 - 50} ${to} ${y2}`, `fn thin ${bad ? 'sr' : 'sa'} soft`));
        out.push(h('circle', { k: `hd${i}`, cx: hx, cy: y1, r: N ? 2 : 3, c: 'fi' }));
        const pw = bad ? step - 1.6 : step * 6;
        if (bad || i % 8 === 0) out.push(R(`pl${bad ? i : i / 8}`, to - pw / 2, y2, pw, 44, bad ? 'fr' : 'fa', 2.5));
      }
      out.push(cap(bad ? (N ? '64 sets counted. 56 of them don’t exist.' : '64 sets of notes counted. 56 of them don’t exist.') : '8 shared sets of notes (keys and values) are kept', y2 + 68, bad ? 'red' : ''));
    } else if (s.view === 'mla') {
      const nw = Math.max(5, (W * f.latent) / f.wide), y1 = 62, y2 = N ? 176 : 230;
      out.push(cap(`One layer’s notes in full: ${f.wide.toLocaleString()} numbers`, 42, 'b'));
      out.push(R('wide', x0, y1, W, 38, bad ? 'fr' : 'f0 sd', 3), ...range(48, (i) => P(`wt${i}`, `M${x0 + (W / 48) * (i + 0.5)} ${y1 + 6}v26`, `thin ${bad ? 'sb' : 'sd'}`)));
      const mid = x0 + W / 2;
      out.push(P('fun', `M${x0} ${y1 + 44}L${mid - (bad ? W / 2 : nw / 2)} ${y2 - 6}H${mid + (bad ? W / 2 : nw / 2)}L${x0 + W} ${y1 + 44}z`, bad ? 'wash-r' : 'wash-a'));
      out.push(R('lat', bad ? x0 : mid - nw / 2, y2, bad ? W : nw, 44, bad ? 'fr' : 'fa', 2));
      out.push(cap(bad ? 'Counted as if nothing were compressed' : `What is stored: ${f.latent} numbers, drawn to scale`, y2 + 68, bad ? 'red' : ''));
    } else {
      const bw = W / f.layers, top = N ? 60 : 62, H = N ? 176 : 230, tok = D.contexts[s.ci], maxT = D.contexts[6];
      out.push(cap(`${f.layers} layers. How much each one remembers:`, 42, 'b'), P('fl', `M${x0} ${top + H}h${W}`, 'sl'));
      for (const i of range(f.layers)) {
        const full = i % 6 === 5, t = full || bad ? tok : Math.min(tok, f.window), bh = Math.max(3, (H * t) / maxT);
        out.push(R(`ly${i}`, x0 + i * bw + 1, top + H - bh, bw - 2, bh, full ? 'fa' : bad ? 'fr' : 'fd', 1.5));
      }
      out.push(cap(bad ? 'All 60 charged for the whole conversation' : N ? `10 grow. 50 keep the last ${f.window.toLocaleString()} tokens.` : `10 layers grow. The other 50 keep only the last ${f.window.toLocaleString()} tokens.`, top + H + 24, bad ? 'red' : ''));
      if (!N) out.push(cap('Which ten layers is schematic; the count is the model’s.', top + H + 44, 'dim small'));
    }
    // both answers, to scale
    const cx = N ? 15 : 572, cy = N ? 300 : 60, H = N ? 118 : 262, a = f.right[s.ci], b = f.wrong[s.ci], ht = Math.max(2, (H * a) / b);
    const cw = N ? 90 : 72;
    out.push(T(cx, cy - 18, N ? 'Memory for one person, to scale' : 'Memory, one person', 'b'));
    [[ht, a, 'fa', 'right', 'really'], [H, b, 'fr', 'wrong', 'wrongly']].forEach(([bh, v, c, id, label], i) => {
      const bx = cx + i * (cw + 24), on = s.count === id;
      out.push(R(`fr${id}`, bx, cy, cw, H, 'fn sl', 6), R(`br${id}`, bx, cy + H - bh, cw, bh, `${c}${on ? '' : ' faint'}`, 4));
      out.push(T(bx + cw / 2, cy + H + 22, gb(v), `mid mono b${id === 'wrong' ? ' red' : ''}`), T(bx + cw / 2, cy + H + 41, label, 'mid small dim'));
    });
    const tx = N ? 236 : cx, ty = N ? cy + 50 : cy + H + 74;
    out.push(T(tx, ty, `${Math.round(b / a)}× too much`, 'red b'), T(tx, ty + 19, 'if counted wrong', 'small dim'));
    return out;
  },
  say(s) {
    const f = D.four_ways[s.view], a = gb(f.right[s.ci]), b = gb(f.wrong[s.ci]);
    const why = { gqa: `${f.heads} heads share ${f.kv_heads} sets of notes`, mla: 'the notes are squeezed into one short list', hybrid: `only ${f.full} of ${f.layers} layers keep growing` }[s.view];
    return s.count === 'right' ? `${f.model}: ${why}, so one ${ctxLabel(s.ci)} conversation takes ${a}.` : `Counted the wrong way it looks like ${b} instead of ${a}. A model that fits gets turned away.`;
  },
};

/* 5 ── Quantisation ────────────────────────────────────────────────────── */
// 40 made-up weights, bell-shaped like real ones; snapping uses evenly spaced levels.
const SAMPLE = range(40, (i) => +(0.86 * Math.sin(i * 2.4) * Math.cos(i * 0.71) ** 2 + 0.07 * Math.sin(i * 9.1)).toFixed(4));
const LEVELS = { fp16: 65536, q8: 256, q4: 16 }, KEPT = { fp16: 16, q8: 8, q4: 4 };
const snap = (v, q) => Math.round((v + 1) / (2 / (LEVELS[q] - 1))) * (2 / (LEVELS[q] - 1)) - 1;
const loaded = (s) => (s.engine === 'published' ? 'fp16' : s.quant);
const quantisation = {
  size: 408, sizeN: () => 542, ms: 1300,
  init: () => ({ quant: 'q8', engine: 'file' }),
  controls: [
    { k: 'quant', label: 'You ask for', type: 'seg', opts: PREC },
    { k: 'engine', label: 'The engine loads', type: 'seg', opts: [['file', 'A converted file'], ['published', 'The model as published']] },
  ],
  badge: () => ['computed', 'Sizes computed · dots are an illustration'],
  end: (s) => s.quant === 'q4',
  step(s) { s.quant = { fp16: 'q8', q8: 'q4', q4: 'fp16' }[s.quant]; },
  draw(s, N) {
    const q = loaded(s), kept = KEPT[q], refused = s.engine === 'published' && s.quant !== 'fp16', x0 = N ? 15 : 24;
    const bw = N ? 13 : 13.5, rows = N ? 4 : 6, vals = [3, 8, 14, 21, 27, 34].slice(0, rows).map((i) => SAMPLE[i]);
    const out = [T(x0, 30, N ? 'Each weight, in bits' : 'Six of the model’s weights, bit by bit', 'b')];
    vals.forEach((v, r) => {
      const y = 48 + r * 31, z = snap(v, q);
      out.push(T(x0 + 50, y + 15, v.toFixed(3), 'end mono small dim'));
      const word = Math.round((v + 1) * 32767.5);
      for (const b of range(16)) out.push(R(`b${r}-${b}`, x0 + 60 + b * bw, y, bw - 2, 20, `bit${b < kept ? ((word >> (15 - b)) & 1 ? ' one' : ' zero') : ' gone'}`, 2));
      out.push(T(x0 + 60 + 16 * bw + 8, y + 15, z.toFixed(3), `mono small ${Math.abs(z - v) > 0.004 ? 'b' : ''}`));
    });
    // snapping plot
    const [px, py, pw, ph] = N ? [15, 214, 330, 150] : [424, 48, 332, 176], Y = (v) => py + ph / 2 - (v * ph) / 2;
    out.push(T(px, py - 14, N ? 'Forty weights, snapped' : 'Forty weights, snapped to what can be stored', 'b'), R('pf', px, py, pw, ph, 'f1 sl', 6));
    for (const i of range(16)) out.push(P(`lv${i}`, `M${px} ${Y(-1 + (i * 2) / 15)}h${pw}`, `thin sl${kept === 4 ? '' : ' faint'}`));
    SAMPLE.forEach((v, i) => {
      const x = px + 10 + (i * (pw - 20)) / 39, z = snap(v, q);
      out.push(P(`er${i}`, `M${x} ${Y(v)}V${Y(z)}`, 'fn si'), h('circle', { k: `tr${i}`, cx: x, cy: Y(v), r: 3, c: 'fn sd thin' }), h('circle', { k: `sn${i}`, cx: x, cy: Y(z), r: 2.8, c: 'fa' }));
    });
    const err = SAMPLE.reduce((a, v) => a + Math.abs(v - snap(v, q)), 0) / 40;
    out.push(T(px, py + ph + 20, `Average miss: ${err < 0.0001 ? 'too small to see' : err.toFixed(3)}`, 'small'), T(px + pw, py + ph + 20, `${LEVELS[q].toLocaleString()} levels`, 'end small dim'));
    // the whole file
    const m = byId(D.models, 'llama-3.1-8b'), gy = N ? 412 : 290, cols = N ? 20 : 38, n = Math.round(m.weights[q] * 2), tot = N ? 40 : 38;
    out.push(T(x0, gy, `All 8 billion of them: ${gb(m.weights[q])}`, 'b'), T(N ? 345 : 756, gy, N ? '' : 'Llama 3.1 8B in a graphics card’s memory', 'end small dim'));
    out.push(housing('nvidia', 'qh', x0 + 8, gy + 18, N ? 320 : 724, N ? 72 : 56), cells('qc', x0 + 20, gy + 32, N ? 296 : 700, N ? 46 : 28, cols, range(tot, (i) => (i < n ? 'w' : ''))));
    out.push(refused ? T(x0, gy + (N ? 118 : 104), N ? 'Asked for less. This engine loads 16 bits.' : 'You asked for fewer bits. This engine loads what was published: 16. onpar refuses the request instead of pretending.', 'red') :
      T(x0, gy + (N ? 118 : 104), q === 'fp16' ? 'As published.' : `${(m.weights.fp16 / m.weights[q]).toFixed(1)}× smaller than published.`, 'dim'));
    return out;
  },
  say(s) {
    const q = loaded(s), m = byId(D.models, 'llama-3.1-8b');
    if (s.engine === 'published' && s.quant !== 'fp16') return `vLLM and SGLang load the file as published, so it still takes ${gb(m.weights.fp16)}. Pick an engine that reads converted files, or a repo published smaller.`;
    return { fp16: `16 bits each: ${gb(m.weights.fp16)}. This is how most models are published.`, q8: `8 bits each: ${gb(m.weights.q8)}, half the size. The rounding is tiny.`, q4: `4-bit: ${gb(m.weights.q4)}. Sixteen levels, so the rounding shows. (onpar charges 4.5 bits: the file carries scale factors too.)` }[q];
  },
};

/* 6 ── Speed ───────────────────────────────────────────────────────────── */
const speedQ = (id) => (id === 'qwen3.5-9b' ? 'fp16' : 'q8');
const speedOf = (s) => size(s.machine, s.model, speedQ(s.model), s.ci, 1);
const timed = (s) => s.machine === D.measured.machine && s.model === D.measured.model;
const speed = {
  size: 400, sizeN: () => 450, ms: 260,
  init: () => ({ machine: 'm4-max-128', model: 'llama-3.1-8b', ci: 0, t: 10 }),
  controls: [
    { k: 'machine', label: 'Machine', type: 'select', opts: () => D.machines.filter((m) => m.id !== 'h100-x4').map((m) => [m.id, `${m.name}: ${m.bw.toLocaleString()} GB/s`]) },
    { k: 'model', label: 'Model', type: 'select', opts: () => ['llama-3.1-8b', 'qwen3.5-9b', 'qwen3-30b-a3b', 'llama-3.3-70b'].map((i) => [i, `${byId(D.models, i).name}, ${speedQ(i) === 'q8' ? 8 : 16}-bit`]) },
    { k: 'ci', label: 'Conversation length', type: 'range', values: range(7), fmt: (i) => `${ctxLabel(i)} tokens` },
  ],
  z: speedOf,
  badge: (s) => (timed(s) ? ['measured', 'Estimate beside a real measurement'] : ESTIMATE),
  loop: true,
  step(s) { s.t = s.t >= 14 ? 0 : s.t + 1; },
  draw(s, N) {
    const z = speedOf(s), ok = z.max > 0, active = z.m.active / z.m.params, per = z.weights * active + z.kv;
    const total = N ? 60 : 72, nw = clamp(Math.round((z.weights / z.has) * total), 1, total), hot = Math.max(1, Math.round(nw * active));
    const nk = Math.max(1, Math.round((z.kv / z.has) * total)), kinds = range(total, (i) => (i < nw ? 'w' : i < nw + nk ? 'k' : ''));
    const scale = [1, 2, 5, 10].find((v) => z.tps / v <= (N ? 120 : 160)), full = ok ? Math.max(1, Math.round(z.tps / scale)) : 0;
    const shown = Math.round((full * Math.min(s.t, 10)) / 10), cols = N ? 24 : 40, L = clamp(Math.round(z.hw.bw / 130), 1, 20);
    const [x, y, w, hh] = N ? [20, 14, 330, 216] : [24, 20, 470, 240], dx = N ? 15 : 24, dy = N ? 356 : 316, step = N ? 13.7 : 11.6;
    const rx = N ? 15 : 532, ry = N ? 262 : 44;
    return [
      machine('s', z.hw.kind, x, y, w, hh, { name: z.hw.name, parts: [ok ? kinds : fill(total, 'x')], cols: N ? 6 : 9, lit: ok ? 5 : 0, laneCount: L, on: ok, hot: (i) => ok && (i < hot || (i >= nw && i < nw + nk)) }),
      ...(N ? [] : [
        T(rx, ry, 'To write one token it reads', 'dim'), T(rx, ry + 30, ok ? gb(per) : 'nothing', 'big mono'),
        T(rx, ry + 66, 'Its memory can deliver', 'dim'), T(rx, ry + 96, `${z.hw.bw.toLocaleString()} GB/s`, 'big mono'),
        T(rx, ry + 132, 'So at best, tokens a second', 'dim'),
      ]),
      N && T(rx, ry, ok ? `Reads ${gb(per)} for each token` : 'It does not fit here', 'dim'),
      T(rx, N ? ry + 32 : ry + 166, ok ? `about ${z.tps < 10 ? z.tps.toFixed(1) : Math.round(z.tps)}` : 'does not fit', `big mono ${ok ? 'amb' : 'red'}`),
      timed(s) && T(rx, N ? ry + 56 : ry + 194, `timed: ${D.measured.tps}`, 'mono acc b'),
      T(dx, dy - 12, N ? `One second (● = ${scale} token${scale > 1 ? 's' : ''})` : `One second of writing. Each dot is ${scale === 1 ? 'one token' : `${scale} tokens`}.`, 'b'),
      ...range(full, (i) => h('circle', { k: `d${i}`, cx: dx + 5 + (i % cols) * step, cy: dy + 8 + Math.floor(i / cols) * (N ? 15 : 17), r: N ? 4.2 : 4.6, c: `dot${i < shown ? ' on' : ''}` })),
    ];
  },
  say(s) {
    const z = speedOf(s);
    if (!z.max) return `${z.m.name} needs ${gb(z.need)}; this machine can use ${gb(z.has)}. No speed to talk about.`;
    if (timed(s)) return `Estimate at this length: ${z.tps}. On 2026-12-25 a stopwatch read ${D.measured.tps} tokens a second on an L40S with a short prompt. That run is what set onpar’s NVIDIA figure, so the match is no independent proof.`;
    const moe = z.m.active < z.m.params ? ` Only ${z.m.active} of ${z.m.params} billion weights are read per token, so it is quick for its size.` : '';
    return `About ${z.tps < 10 ? z.tps.toFixed(1) : Math.round(z.tps)} tokens a second on ${z.hw.name}: an estimate, not timed.${moe}`;
  },
};

export default { model, tokens, memory, attention, quantisation, speed };
export { ILLUSTRATION, COMPUTED };
