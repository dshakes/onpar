// Lessons 13-16.
import { D, byId } from './data.js';
import { G, P, R, T, cells, chips, clamp, cross, die, gb, h, housing, lanes, machine, para, range, tick } from './kit.js';
import { ILLUSTRATION } from './sims-a.js';

const mark = (k, x, y, ok) => (ok ? tick(k, x, y) : cross(k, x, y - 4));
const ticket = (k, x, y, w, hgt, good) => R(k, x, y, w, hgt, `f1 ${good === undefined ? 'sl' : good ? 'sa' : 'sr'}`, 8);

/* 13 ── Pre-training, post-training, inference ─────────────────────────── */
const STAGES = {
  pre: { name: 'Pre-training', who: 'The lab, once', from: 'Text, with the next word hidden', ask: 'The sky is …', tries: ['seven', 'green', 'blue'], want: 'blue' },
  post: { name: 'Post-training', who: 'The lab. Sometimes you', from: 'Questions with good answers', ask: 'Capital of France?', tries: ['Capital of Spain?', 'It is a city', 'Paris.'], want: 'Paris.' },
  run: { name: 'Inference', who: 'You, all day', from: 'A question from your user', ask: 'Capital of France?', tries: ['Paris.', 'Paris.', 'Paris.'], want: 'Paris.' },
};
const HAVE = [0, 50, 150, 200, 1000, 5000], nextOf = (list, v) => list[Math.min(list.length - 1, list.indexOf(v) + 1)];
const ORDER = ['pre', 'post', 'run'], TURNS = 6;
const advice = (s) => D.train.grid[`${s.gap}/${s.have}`];
const DESTS = [['prompt', 'Fix the prompt', 'free, and easy to undo'], ['lora', 'Train an adapter', 'on your own captured answers'], ['stay', 'Leave it where it is', 'with the paid model']];
const training = {
  size: 400, sizeN: (s) => (s.view === 'worth' ? 470 : 560), ms: 700,
  init: () => ({ view: 'life', stage: 'pre', t: 0, gap: 12, have: 0 }),
  controls: [
    { k: 'view', label: 'Show', type: 'seg', opts: [['life', 'How a model is made'], ['worth', 'Should you train it?']] },
    { k: 'stage', label: 'Stage', type: 'seg', opts: ORDER.map((id) => [id, STAGES[id].name]), show: (s) => s.view === 'life' },
    { k: 'gap', label: 'Points below the bar', type: 'range', values: [2, 5, 8, 12, 15, 20, 30, 35, 40, 50], fmt: String, show: (s) => s.view === 'worth' },
    { k: 'have', label: 'Real answers captured', type: 'range', values: HAVE, fmt: (v) => v.toLocaleString('en'), show: (s) => s.view === 'worth' },
  ],
  badge: (s) => (s.view === 'life' ? ILLUSTRATION : ['computed', 'onpar’s own rule, from posttrain.py']),
  change(s, k) { if (k !== 'gap' && k !== 'have') s.t = 0; },
  end: (s) => (s.view === 'worth' ? s.have >= 5000 : s.stage === 'run' && s.t >= TURNS),
  step(s) {
    if (s.view === 'worth') { s.have = nextOf(HAVE, s.have); return; }
    s.t += 1;
    if (s.t > TURNS && s.stage !== 'run') { s.stage = ORDER[ORDER.indexOf(s.stage) + 1]; s.t = 0; }
  },
  draw(s, N) { return s.view === 'worth' ? this.worth(s, N) : this.life(s, N); },
  life(s, N) {
    const S = STAGES[s.stage], at = ORDER.indexOf(s.stage), learning = s.stage !== 'run', busy = s.t > 0, out = [];
    // the road: three stages, one of them onpar's
    const W = N ? 330 : 732, x0 = N ? 15 : 24, sw = (W - 16) / 3;
    ORDER.forEach((id, i) => out.push(
      R(`st${id}`, x0 + i * (sw + 8), 14, sw, 50, i === at ? 'wash-a sa' : 'f1 sl', 9),
      T(x0 + i * (sw + 8) + sw / 2, 36, STAGES[id].name, `mid b${N ? ' small' : ''}`), T(x0 + i * (sw + 8) + sw / 2, 53, N ? STAGES[id].who.split(/[.,]/)[0] : STAGES[id].who, 'mid small dim')));
    out.push(P('brk', `M${x0 + 2 * (sw + 8)} 74v6h${sw}v-6`, 'fn sa'), T(x0 + 2 * (sw + 8) + sw / 2, 97, 'onpar works here', 'mid small acc b'));
    // the hardware: rows of racks, or one card
    const [hx, hy, hw, hhh] = N ? [22, 136, 150, 168] : [30, 140, 206, 210];
    out.push(T(hx - (N ? 7 : 6), hy - 12, s.stage === 'pre' ? 'Rows of racks' : s.stage === 'post' ? 'A smaller machine' : 'Your machine', 'b'));
    if (s.stage === 'pre') range(3, (r) => {
      const w = hw / 3 - 8, x = hx + r * (hw / 3);
      out.push(R(`rk${r}`, x, hy, w, hhh, 'f2 sd', 5));
      range(6, (u) => out.push(R(`ru${r}${u}`, x + 5, hy + 8 + u * ((hhh - 12) / 6), w - 10, (hhh - 12) / 6 - 5, 'f0 sd thin', 2),
        ...range(4, (d) => R(`rl${r}${u}${d}`, x + 9 + d * ((w - 16) / 4), hy + 13 + u * ((hhh - 12) / 6), (w - 16) / 4 - 3, (hhh - 12) / 6 - 15, `core${busy && (r * 5 + u * 3 + d + s.t) % 4 ? ' on' : ''}`, 1))));
    });
    else out.push(housing('nvidia', 'hs', hx + 4, hy + 6, hw - 12, hhh - 26), die('hd', hx + (hw - (N ? 96 : 118)) / 2 - 2, hy + (N ? 26 : 34), N ? 96 : 118, busy ? 11 : 0));
    // the model: its numbers, nudged or frozen
    const mx = N ? 192 : 288, my = hy, mw = N ? 150 : 200;
    const nudged = (i) => learning && busy && (i * 11 + s.t * 7) % 5 === 0;
    out.push(T(mx, my - 12, 'The model’s numbers', 'b'),
      R('mb', mx - 7, my - 5, mw + 14, hhh - 28, `fn ${learning ? 'sl' : 'sa'}`, 7), cells('mc', mx, my + 2, mw, hhh - 42, N ? 7 : 9, range(N ? 49 : 63, () => 'w')),
      ...range(N ? 49 : 63, (i) => { const c = N ? 7 : 9, cw = (mw - 3 * (c - 1)) / c, rows = 7, ch = Math.min(26, (hhh - 42 - 3 * (rows - 1)) / rows); return nudged(i) && R(`nu${i}`, mx + (i % c) * (cw + 3), my + 2 + Math.floor(i / c) * (ch + 3), cw, ch, 'mk', 2.5); }),
      T(mx - 6, my + hhh - 4, learning ? (busy ? 'nudged after every guess' : 'waiting for a guess') : 'frozen: nothing changes', `small ${learning ? 'dim' : 'acc b'}`));
    // the lesson in front of it
    const ex = N ? 15 : 530, ey = N ? 342 : 140, ew = N ? 330 : 226, n = Math.min(2, Math.floor(Math.max(0, s.t - 1) / 2)), said = S.tries[n], right = said === S.want;
    out.push(T(ex, ey - 12, S.from, 'b'), R('eq', ex, ey, ew, 40, 'chip read', 9), T(ex + 14, ey + 25, S.ask, 'mono'),
      T(ex, ey + 66, busy ? 'The model says' : 'The model has not answered yet', 'small dim'),
      R('ea', ex, ey + 76, ew, 40, busy ? `f1 ${right ? 'sa' : learning ? 'sr' : 'sl'}` : 'slot', 9), busy && T(ex + 14, ey + 101, said, 'mono'), busy && mark('em', ex + ew - 28, ey + 96, right),
      T(ex, ey + 142, learning ? `Wanted: ${S.want}` : 'Nobody marks it', 'small dim'),
      busy && T(ex, ey + 166, learning ? (right ? 'Close. Nudge a little.' : 'Wrong. Nudge the numbers.') : 'Sent. Numbers untouched.', learning && !right ? 'red b' : 'acc b'));
    return out;
  },
  worth(s, N) {
    const [go, why] = advice(s), score = Math.round(100 * D.knobs.bar) - s.gap, x0 = N ? 15 : 24, W = N ? 330 : 732, at = (v) => x0 + (W * v) / 100, out = [];
    out.push(T(x0, 28, N ? 'One kind of question it got wrong' : 'One kind of question the open model keeps getting wrong', 'b'),
      R('tr', x0, 48, W, 20, 'slot', 6), R('sc', x0, 48, (W * score) / 100, 20, 'mw', 6), R('gp', at(score), 48, (W * s.gap) / 100, 20, 'wash-r', 0), P('br', `M${at(90)} 40v36`, 'si wide'),
      T(at(90), 94, 'the bar, 90', 'end small b'), T(x0, 94, `right ${score} times in 100`, 'small dim'));
    const cy = 122, cols = N ? 25 : 50, full = Math.min(50, Math.ceil(s.have / 100)), dw = W / cols;
    out.push(T(x0, cy, `${s.have.toLocaleString('en')} real answers captured`, 'b'), T(x0 + W, cy, N ? 'each is up to 100' : 'each block is up to 100', 'end small dim'),
      ...range(50, (i) => R(`cp${i}`, x0 + (i % cols) * dw, cy + 12 + Math.floor(i / cols) * 17, dw - 3, 13, i < full ? 'blk kept' : 'slot', 2)));
    const y = N ? 194 : 186, dw3 = N ? 330 : 236;
    DESTS.forEach(([id, name, sub], i) => {
      const on = id === go, x = N ? x0 : x0 + i * 248, yy = N ? y + i * 60 : y;
      out.push(R(`d${id}`, x, yy, dw3, N ? 52 : 84, on ? 'wash-a sa' : 'f1 sl', 10), T(x + 16, yy + (N ? 22 : 34), name, on ? 'b' : 'dim'), T(x + 16, yy + (N ? 40 : 56), sub, 'small dim'), on && tick(`dt${id}`, x + dw3 - 30, yy + (N ? 28 : 34)));
    });
    out.push(...para('why', x0, N ? 398 : 306, N ? 46 : 100, `onpar says: ${why.replaceAll(' — ', ': ')}.`, 'dim'));
    return out;
  },
  say(s) {
    if (s.view === 'worth') return { prompt: 'A small gap is usually a missing instruction. Read the failures and fix the prompt first.', lora: `The gap is real and there is enough of your own data to try. onpar writes the steps and trains nothing.${s.gap > D.train.plausible ? ' At this size it often fails.' : ''}`, stay: s.have === 0 && s.gap <= 35 ? 'Nothing captured, so there is nothing to learn from.' : s.gap > 35 ? 'Too far behind. onpar advises against paying to train.' : 'Too few examples. It would memorise them and learn nothing.' }[advice(s)[0]];
    if (!s.t) return { pre: 'It starts by guessing hidden words. Every number in it is still wrong.', post: 'It can finish a sentence. Now it is shown how to answer.', run: 'The numbers are frozen. This is the part you pay for every day, and the part onpar works on.' }[s.stage];
    if (s.stage === 'run') return 'It answers without learning. Asking it a million questions leaves the same file.';
    return s.stage === 'pre' ? 'Guess, compare, nudge. A real run repeats this over an enormous amount of text.' : 'Same loop, new material: good answers instead of raw text.';
  },
};

/* 14 ── LoRA and adapters ──────────────────────────────────────────────── */
const RANKS = [4, 8, 16, 20, 32, 48, 64], SIDE = 4096, FULL = SIDE * SIDE, num = (n) => n.toLocaleString('en');
const wants = (s) => range(s.users, (i) => i % s.adapters);
/** Which round each request runs in: a round holds `cap` different adapters at most. */
const rounds = (s) => wants(s).map((a) => Math.floor(a / s.cap));
const planned = (s) => D.lora.cap[s.adapters - 1][s.users - 1];
const adapters = {
  size: 400, sizeN: (s) => (s.view === 'size' ? 480 : 575), ms: 1100,
  init: () => ({ view: 'size', rank: 4, adapters: 8, users: 6, cap: 1, t: 0 }),
  controls: [
    { k: 'view', label: 'Show', type: 'seg', opts: [['size', 'What an adapter is'], ['serve', 'Eight teams, one model']] },
    { k: 'rank', label: 'Rank it was trained at', type: 'range', values: RANKS, fmt: String, show: (s) => s.view === 'size' },
    { k: 'adapters', label: 'Adapters', type: 'range', values: [1, 2, 4, 8], fmt: String, show: (s) => s.view === 'serve' },
    { k: 'users', label: 'Requests at once', type: 'range', values: range(8, (i) => i + 1), fmt: String, show: (s) => s.view === 'serve' },
    { k: 'cap', label: 'Adapters per batch', type: 'range', values: range(8, (i) => i + 1), fmt: String, show: (s) => s.view === 'serve' },
  ],
  badge: (s) => (s.view === 'size' ? ['computed', 'Arithmetic, for one layer of 4,096 by 4,096'] : ['illustration', 'Illustration · the cap is onpar’s real rule']),
  change(s) { s.t = 0; },
  end: (s) => (s.view === 'size' ? s.rank >= 64 : s.t > Math.max(...rounds(s))),
  step(s) { if (s.view === 'serve') s.t += 1; else s.rank = nextOf(RANKS, s.rank); },
  draw(s, N) { return s.view === 'size' ? this.shape(s, N) : this.serve(s, N); },
  shape(s, N) {
    const q = N ? 214 : 284, x0 = N ? 15 : 40, y0 = 52, thin = 5 + (s.rank / 64) * 22, own = 2 * SIDE * s.rank, out = [];
    out.push(T(x0, 32, 'The big model’s layer: frozen', 'b'), cells('w', x0, y0, q, q, 12, range(144, () => 'w')));
    const ax = x0 + q + (N ? 28 : 60), sx = ax + thin + 14;
    out.push(T(N ? ax : ax - 6, 32, 'The adapter', 'b acc'), T(ax - (N ? 21 : 34), y0 + q / 2 + 6, '+', 'big'),
      R('la', ax, y0, thin, q, 'mk', 3), T(sx, y0 + q / 2 + 4, '×', 'b'), R('lb', sx + 16, y0 + q / 2 - thin / 2, N ? 50 : 150, thin, 'mk', 3),
      T(sx + 16, y0 + q / 2 + thin / 2 + 18, N ? `rank ${s.rank}` : `two thin strips, ${s.rank} wide`, 'small dim'));
    const tx = N ? 15 : 600, ty = N ? 306 : 78, gap = N ? 0 : 92, at = (i) => (N ? [tx + (i % 2) * 176, ty + Math.floor(i / 2) * 78] : [tx, ty + i * gap]);
    [['Frozen numbers', num(FULL), ''], ['Adapter’s numbers', num(own), 'acc'], ['Share of the layer', `${((100 * own) / FULL).toFixed(1)}%`, 'acc']].forEach(([a, b, c], i) => {
      const [x, y] = at(i); out.push(T(x, y, a, 'dim'), T(x, y + 30, b, `big mono ${c}`, N || i < 2 ? { style: 'font-size:21px' } : {}));
    });
    const load = D.lora.loads_at[s.rank], lx = N ? 191 : x0, ly = N ? 384 : 374;
    out.push(...para('ld', lx, ly, N ? 24 : 90, load === s.rank ? `vLLM accepts rank ${s.rank} as it is.` : `vLLM has no rank ${s.rank}, so onpar asks for ${load}: up, never down.`, load === s.rank ? 'dim' : 'amb'));
    return out;
  },
  serve(s, N) {
    const x0 = N ? 15 : 24, r = rounds(s), last = Math.max(...r), out = [], done = (i) => r[i] < s.t - 1 || s.t > last, now = (i) => r[i] === s.t - 1 && !done(i);
    // requests waiting, each for one team's adapter
    out.push(T(x0, 28, `${s.users} request${s.users > 1 ? 's' : ''}, arriving together`, 'b'));
    const qw = N ? 78 : 62;
    range(s.users, (i) => out.push(G(`rq${i}`, x0 + (N ? (i % 4) * 84 : (i % 2) * 70), 44 + Math.floor(i / (N ? 4 : 2)) * 42, [
      R('r', 0, 0, qw, 33, done(i) ? 'chip read' : now(i) ? 'chip acc' : 'chip', 7), T(12, 21, `team ${wants(s)[i] + 1}`, `small${now(i) ? ' onfill' : done(i) ? ' dim' : ''}`)])));
    // the card: one frozen model, and a rack of adapters
    const [x, y, w, hh] = N ? [22, 146, 326, 250] : [196, 44, 340, 268], on = s.t > 0 && s.t <= last + 1, live = new Set(wants(s).filter((_, i) => now(i) || (on && r[i] === s.t - 1)));
    out.push(housing('nvidia', 'hs', x, y, w, hh), T(x + 18, y + 25, 'One card', 'b'), die('d', x + 18, y + 48, 76, on ? 3 + live.size * 2 : 0), lanes('ln', x + 102, x + 126, y + 50, 72, 4, on),
      T(x + 130, y + 38, 'The model, loaded once', 'small dim'), cells('m', x + 130, y + 46, w - 148, 78, 9, range(27, () => 'w'), (i) => on && (i * 5 + s.t) % 4 === 0),
      T(x + 18, y + 160, `${s.adapters} adapter${s.adapters > 1 ? 's' : ''}, kept beside it`, 'small dim'));
    const aw = (w - 36) / 8;
    range(8, (a) => out.push(R(`ad${a}`, x + 18 + a * aw, y + 170, aw - 6, 50, a < s.adapters ? (live.has(a) ? 'mk' : 'blk kept') : 'slot', 4), a < s.adapters && T(x + 18 + a * aw + (aw - 6) / 2, y + 200, String(a + 1), `mid mono ${live.has(a) ? 'onfill' : ''}`)));
    // the clock
    const tx = N ? 15 : 566, ty = N ? 432 : 58;
    out.push(T(tx, ty, 'Turns needed', 'dim'), T(tx, ty + 32, String(last + 1), `big mono ${last ? 'red' : 'acc'}`),
      ...range(last + 1, (i) => R(`tn${i}`, tx + i * 24, ty + 46, 19, 11, i < s.t ? 'mk' : 'slot', 3)));
    const px = N ? 185 : tx, py = N ? ty : ty + 98, want = planned(s);
    out.push(T(px, py, 'onpar would set', 'dim'), T(px, py + 32, String(want), 'big mono acc'), T(px, py + 54, s.cap === want ? 'and so have you' : `you have ${s.cap}`, `small ${s.cap === want ? 'acc' : 'dim'}`));
    out.push(...para('nt', N ? 15 : tx, N ? ty + 88 : ty + 190, N ? 46 : 27, s.cap > want ? 'More slots than requests to fill them. Each one still costs memory.' : last ? 'The card has room. The setting is what makes them queue.' : 'Everyone rides in the same batch.', last || s.cap > want ? 'amb' : 'dim'));
    return out;
  },
  say(s) {
    if (s.view === 'size') return `${num(FULL)} numbers stay as they are. The adapter adds ${num(2 * SIDE * s.rank)} of its own.`;
    const n = Math.max(...rounds(s)) + 1;
    if (!s.t) return s.cap === 1 && s.adapters > 1 ? 'Each team has its own adapter. This server mixes one adapter per batch.' : `Up to ${s.cap} different adapters can share a batch.`;
    return s.t > n - 1 && n === 1 ? 'All of them ran together, over one copy of the model.' : s.t > n ? `Finished in ${n} turns.` : `Turn ${s.t} of ${n}. ${n - s.t ? 'The other teams wait, though the card has room.' : 'The last ones are running.'}`;
  },
};

/* 15 ── TPUs and other accelerators ────────────────────────────────────── */
const chip = (s) => byId(D.chips.machines, s.chip), spot = (s) => D.chips.fits[`${s.chip}/${s.model}`];
const ENGINE = { 'vllm-tpu': 'vLLM, TPU version', vllm: 'vLLM', 'llama.cpp': 'llama.cpp', mlx: 'MLX', ollama: 'Ollama', sglang: 'SGLang', 'llm-d': 'llm-d' };
const CHIP = { 'tpu-v5e-8': 'TPU v5e', 'tpu-v6e-8': 'TPU v6e', 'tpu-v5p-4': 'TPU v5p', h100: 'NVIDIA H100', mi300x: 'AMD MI300X', 'm4-max-128': 'Apple M4 Max', 'cpu-64': 'Processor only' };
const BITS = { fp16: '16-bit', fp8: '8-bit', q8: '8-bit', q4: '4-bit' };
const accelerators = {
  size: 400, sizeN: () => 540, ms: 480,
  init: () => ({ chip: 'tpu-v6e-8', model: 'llama-3.3-70b', t: 0 }),
  controls: [
    { k: 'chip', label: 'Hardware', type: 'select', opts: () => D.chips.machines.map((m) => [m.id, CHIP[m.id]]) },
    { k: 'model', label: 'Model', type: 'select', opts: () => D.chips.models.map((m) => [m.id, m.name.replace(/ \(.*/, '')]) },
  ],
  badge: () => ['computed', 'Computed by onpar where, 32k context, one request'],
  change(s) { s.t = 0; },
  end: (s) => s.t >= (spot(s).ok ? 9 : 1),
  step(s) { s.t += 1; },
  draw(s, N) {
    const m = chip(s), f = spot(s), tpu = m.kind === 'tpu', out = [], [x, y, w, hh] = N ? [22, 48, 322, 268] : [32, 52, 476, 268];
    const per = m.chips > 1 ? 64 / m.chips : 64, used = f.ok ? Math.round((64 * f.need) / m.usable) : 0, put = Math.round((used * Math.min(s.t, 6)) / 6), run = f.ok && s.t > 6;
    out.push(T(N ? 15 : 24, 28, tpu ? `One host: ${m.chips} chips of ${m.each} GB, wired together` : `${CHIP[m.id]}: ${m.each} GB`, 'b'));
    if (tpu) {
      const cols = m.chips === 8 && !N ? 4 : 2, rows = m.chips / cols, cw = (w - 24) / cols, chh = (hh - 24) / rows, d = Math.min(chh - 30, N ? 34 : m.chips === 8 ? 40 : 66);
      out.push(R('bd', x, y, w, hh, 'f2 sd', 9));
      // the links between chips, under them
      range(rows, (r) => out.push(P(`lh${r}`, `M${x + 12 + cw / 2} ${y + 12 + (r + 0.5) * chh}H${x + 12 + (cols - 0.5) * cw}`, `lane fat${run ? ' flow' : ''}`)));
      range(cols, (c) => out.push(P(`lv${c}`, `M${x + 12 + (c + 0.5) * cw} ${y + 12 + chh / 2}V${y + 12 + (rows - 0.5) * chh}`, `lane fat${run ? ' flow' : ''}`)));
      range(m.chips, (i) => {
        const cx = x + 16 + (i % cols) * cw, cy = y + 16 + Math.floor(i / cols) * chh, mine = clamp(Math.floor(put / m.chips) + (i < put % m.chips ? 1 : 0), 0, per);
        out.push(R(`cb${i}`, cx, cy, cw - 8, chh - 8, 'f1 sl', 7), die(`cd${i}`, cx + 12, cy + (chh - 8 - d) / 2, d, run ? 5 : 0, { n: 3 }),
          cells(`cm${i}-`, cx + d + 25, cy + 9, cw - d - 41, chh - 26, per > 8 ? 4 : 2, range(per, (j) => (j < mine ? 'w' : '')), (j) => run && (j + s.t + i) % 3 === 0));
      });
    } else out.push(machine('mc', m.kind === 'amd' ? 'nvidia' : m.kind, x, y, w, hh - 8, { parts: [range(64, (i) => (i < put ? 'w' : ''))], cols: 8, lit: run ? 7 : 0, on: run, hot: (i) => run && (i * 7 + s.t * 5) % 16 < 5 }));
    // the verdict
    const tx = N ? 15 : 544, ty = N ? 356 : 58, tw = N ? 330 : 212, second = N ? 185 : tx;
    out.push(ticket('tk', tx - (N ? 0 : 4), ty - 6, tw, 54, f.ok), T(tx + 12, ty + 17, f.ok ? 'It fits' : 'It does not fit', f.ok ? 'b acc' : 'b red'), T(tx + 12, ty + 36, f.ok ? `${gb(f.need)} of ${gb(m.usable)} usable` : `${gb(m.usable)} usable, on one host`, 'small dim'), mark('tm', tx + tw - 34, ty + 20, f.ok));
    if (f.ok) out.push(T(tx, ty + 78, 'Engine', 'dim'), T(tx, ty + 99, ENGINE[f.engine], 'b'), T(second, N ? ty + 78 : ty + 130, 'Precision', 'dim'), T(second, N ? ty + 99 : ty + 151, BITS[f.quant], 'b'));
    else out.push(...para('rs', tx, ty + 78, N ? 46 : 28, f.reason.replace(' — ', ': ').split(';')[0].replace(/^w/, 'W').replace(/fp16/, '16-bit').replace(/fp8/, '8-bit').replace(/KV at (\S+) ctx x1 does/, 'the notes for one long chat do'), ''));
    if (tpu) out.push(...para('ex', tx, N ? ty + 134 : ty + 192, N ? 46 : 28, m.experimental ? 'vLLM lists this generation as experimental.' : f.ok ? 'vLLM recommends this generation.' : 'A second host would not help: their memory does not add up.', m.experimental ? 'amb' : 'dim'));
    if (!N) out.push(T(32, 356, !f.ok ? 'Nothing was copied.' : tpu ? 'The model is dealt out evenly, so every chip works on every word.' : m.kind === 'cpu' ? 'Same sums, far fewer units to do them.' : 'One chip, one pool of memory.', 'dim'));
    return out;
  },
  say(s) {
    const m = chip(s), f = spot(s), name = CHIP[m.id];
    if (!f.ok) return s.t ? `Refused before anything was copied. ${name} cannot hold this model${m.kind === 'tpu' ? ' on one host' : ''}.` : 'Will it load? Press play.';
    if (s.t <= 6) return m.chips > 1 ? 'Each chip takes an equal share of the model.' : 'The model is copied into the chip’s own memory.';
    return m.kind === 'tpu' ? 'Running. Only one of onpar’s seven engines can drive a TPU.' : `Running on ${ENGINE[f.engine]}, at ${BITS[f.quant]}.`;
  },
};

/* 16 ── Kernels and plugins ────────────────────────────────────────────── */
const GROUP = {
  'vllm.general_plugins': ['A kernel, or a new model', 'nothing: it registers itself'],
  'vllm.platform_plugins': ['A new kind of chip', 'the name of its class, or None'],
  'vllm.stat_logger_plugins': ['A metrics logger', 'nothing to call: it is the class'],
  'vllm.io_processor_plugins': ['Prompt and output handling', 'the name of its class'],
  'vllm.endpoint_plugins': ['An extra web address', 'the routes to add'],
};
const COMPARED = [10, 20, 35, 53, 70, 90, 120], WORKERS = 4, low = (s) => D.wilson[s.misses][s.n - 1][0] / 10, high = (s) => D.wilson[s.misses][s.n - 1][1] / 10;
const holds = (s) => (s.claim === 'same' ? s.misses === 0 : low(s) > 100 * D.knobs.bar);
const kernels = {
  size: 400, sizeN: (s) => (s.view === 'plug' ? 520 : 500), ms: 900,
  init: () => ({ view: 'plug', group: 'vllm.general_plugins', twice: 'yes', t: 0, claim: 'drift', misses: 1, n: 10 }),
  controls: [
    { k: 'view', label: 'Show', type: 'seg', opts: [['plug', 'Plugging it in'], ['prove', 'Proving it']] },
    { k: 'group', label: 'What you are adding', type: 'select', opts: () => Object.keys(D.plugins).map((g) => [g, GROUP[g][0]]), show: (s) => s.view === 'plug' },
    { k: 'twice', label: 'Safe to load twice', type: 'seg', opts: [['yes', 'Yes'], ['', 'No']], show: (s) => s.view === 'plug' },
    { k: 'claim', label: 'The author claims', type: 'seg', opts: [['same', 'Identical output'], ['drift', 'Tiny differences']], show: (s) => s.view === 'prove' },
    { k: 'misses', label: 'Answers that got worse', type: 'range', values: [0, 1, 2, 3, 4], fmt: String, show: (s) => s.view === 'prove' },
    { k: 'n', label: 'Answers compared', type: 'range', values: COMPARED, fmt: String, show: (s) => s.view === 'prove' },
  ],
  badge: (s) => (s.view === 'plug' ? ILLUSTRATION : ['computed', 'Computed by onpar’s interval code']),
  change(s, k) { if (k === 'view' || k === 'group' || k === 'twice') s.t = 0; },
  off: (s) => s.group === 'vllm.endpoint_plugins',
  end(s) { return s.view === 'prove' ? s.n >= 120 : s.t >= (this.off(s) ? 1 : WORKERS + 1); },
  step(s) { if (s.view === 'plug') s.t += 1; else s.n = nextOf(COMPARED, s.n); },
  draw(s, N) { return s.view === 'plug' ? this.plug(s, N) : this.prove(s, N); },
  plug(s, N) {
    const off = this.off(s), out = [], [px, py, pw] = N ? [15, 40, 330] : [24, 104, 214], loaded = off ? 0 : clamp(s.t, 0, WORKERS), ok = (i) => i < loaded && (s.twice || i === 0), bad = (i) => i < loaded && !ok(i);
    out.push(T(px, py - 12, 'Your package', 'b'), R('pk', px, py, pw, N ? 86 : 176, 'wash-a sa', 10), T(px + 16, py + 26, GROUP[s.group][0], 'b'), T(px + 16, py + 48, s.group, 'mono small'),
      T(px + 16, py + (N ? 71 : 84), N ? `returns ${GROUP[s.group][1]}` : 'It must return', 'small dim'), !N && [...para('rt', px + 16, py + 104, 26, GROUP[s.group][1], '')]);
    // vLLM, with one process per card
    const [x, y, w, hh] = N ? [22, 178, 322, 280] : [330, 58, 420, 286], cw = (w - 36) / 2, chh = (hh - 48) / 2;
    out.push(T(x - (N ? 7 : 6), y - 12, 'vLLM, one process per card', 'b'), R('vb', x, y, w, hh, 'f2 sd', 9));
    range(WORKERS, (i) => {
      const cx = x + 12 + (i % 2) * (cw + 12), cy = y + 14 + Math.floor(i / 2) * (chh + 18), d = N ? 46 : 66;
      out.push(R(`wb${i}`, cx, cy, cw, chh, `f1 ${bad(i) ? 'sr' : ok(i) ? 'sa' : 'sl'}`, 8), T(cx + 12, cy + 22, `Process ${i + 1}`, 'small b'), die(`wd${i}`, cx + 14, cy + 36, d, ok(i) ? 9 : 0),
        R(`ws${i}`, cx + d + 32, cy + 36, cw - d - 46, 32, ok(i) ? 'mk' : bad(i) ? 'wash-r' : 'slot', 5), T(cx + d + 32 + (cw - d - 46) / 2, cy + 56, ok(i) ? 'loaded' : bad(i) ? 'failed' : 'empty', `mid small ${ok(i) ? 'onfill' : bad(i) ? 'red' : 'dim'}`),
        bad(i) && cross(`wx${i}`, cx + cw - 22, cy + 11));
    });
    const on = !off && s.t > 0 && s.t <= WORKERS;
    out.push(N ? P('go', 'M290 129v44', `lane fat${on ? ' flow' : ''}`) : P('go', 'M322 192H246', `lane fat${on ? ' flow' : ''}`, { transform: 'rotate(180 284 192)' }));
    const by = N ? 484 : 374, bx = N ? 15 : 24;
    if (s.t) out.push(...para('ms', bx, by, N ? 46 : 100, off ? 'Not loaded. vLLM leaves this kind off until you turn it on.' : !s.twice && loaded > 1 ? 'The second process ran the same code again, and it broke.' : loaded === WORKERS ? 'Loaded everywhere. That proves nothing about its answers yet.' : 'Every process loads it for itself.', off || (!s.twice && loaded > 1) ? 'red b' : 'acc b'));
    return out;
  },
  prove(s, N) {
    const x0 = N ? 15 : 24, W = N ? 330 : 732, out = [], good = holds(s), half = N ? 330 : 356, cols = N ? 30 : 30;
    const cw = half / cols, wrong = new Set(range(s.misses, (i) => Math.min(s.n - 1, 3 + i * 2)));
    [['The stock kernel', () => false], ['Your kernel', (i) => wrong.has(i)]].forEach(([name, bad], b) => {
      const x = N ? x0 : x0 + b * 376, y = N ? 28 + b * 84 : 28;
      out.push(T(x, y, name, 'b'), T(x + half, y, b ? `${s.misses} worse` : 'the baseline', `end small ${b && s.misses ? 'red' : 'dim'}`),
        ...range(120, (i) => R(`a${b}${i}`, x + (i % cols) * cw, y + 12 + Math.floor(i / cols) * 13, cw - 2.5, 10, i >= s.n ? 'slot' : bad(i) ? 'mx' : b ? 'mk' : 'mw', 2)));
    });
    // the interval, on a scale from 60 to 100
    const y = N ? 236 : 158, at = (v) => x0 + (W * (clamp(v, 60, 100) - 60)) / 40, exact = s.claim === 'same';
    out.push(T(x0, y, exact ? 'The claim is “identical”, so one difference ends it' : 'How often it is as good, allowing for luck', 'b'));
    if (!exact) out.push(R('ax', x0, y + 30, W, 12, 'slot', 6), R('iv', at(low(s)), y + 30, at(high(s)) - at(low(s)), 12, good ? 'mk' : 'mx', 6), P('br', `M${at(90)} ${y + 20}v32`, 'si wide'), T(at(90), y + 70, 'the bar, 90%', 'mid small b'), T(x0, y + 70, '60%', 'small dim'), T(x0 + W, y + 70, '100%', 'end small dim'));
    else out.push(...range(2, (i) => G(`eq${i}`, x0 + i * (N ? 150 : 170), y + 20, [R('r', 0, 0, N ? 116 : 130, 40, i && s.misses ? 'f1 sr' : 'f1 sa', 8), T(N ? 58 : 65, 25, i && s.misses ? 'different' : 'the same', `mid mono ${i && s.misses ? 'red' : 'acc'}`)])), T(x0 + (N ? 133 : 150), y + 46, s.misses ? '≠' : '=', 'mid b'));
    const ky = N ? 336 : 264;
    out.push(ticket('tk', x0, ky, W, 58, good), T(x0 + 16, ky + 24, good ? 'The answers hold up' : exact ? 'The claim is false' : 'Not proven', good ? 'b acc' : 'b red'), T(x0 + 16, ky + 43, exact ? (good ? 'on everything you compared' : 'no statistics needed') : `at worst ${low(s).toFixed(1)}%, and it must beat 90%`, 'small dim'), mark('tm', x0 + W - 40, ky + 28, good));
    out.push(...para('sp', x0, ky + 86, N ? 46 : 104, 'Speed is a separate question. Time it at your own number of users: gains measured one request at a time often vanish under load.', 'dim'));
    return out;
  },
  say(s) {
    if (s.view === 'prove') return s.claim === 'same' ? (s.misses ? `${s.misses} of ${s.n} answers differ. “Identical” is false, however fast it is.` : `Nothing differed in ${s.n} answers.`) : holds(s) ? `${s.n - s.misses} of ${s.n} as good. Even the cautious reading clears the bar.` : `${s.n - s.misses} of ${s.n} as good. Luck could still explain that, so it isn’t proven.`;
    if (!s.t) return 'A kernel is the small program that does the sums on the chip. A plugin is how you swap one in without editing the engine.';
    if (this.off(s)) return 'Installed, found, and ignored. This kind has to be switched on.';
    return !s.twice && s.t > 1 ? 'With one card this would have looked fine. It broke when there were more.' : s.t > WORKERS ? 'It loads. Now find out whether it changed the answers.' : `Process ${s.t} of ${WORKERS} loads your code.`;
  },
};

export default { training, adapters, accelerators, kernels };
