// Lessons 7-12.
import { D } from './data.js';
import { G, P, R, T, cells, chips, clamp, cross, die, glyph, h, housing, machine, person, range, tick } from './kit.js';
import { COMPUTED, ILLUSTRATION } from './sims-a.js';

/* 7 ── Batching ────────────────────────────────────────────────────────── */
const JOBS = [6, 2, 4, 3, 5, 2, 7, 3, 4, 2, 5, 3, 4, 2], SLOTS = 4, TICKS = 16;
/** Every request's slot and start, for a batch that waits and for one that refills. */
function schedule(continuous) {
  const free = range(SLOTS, () => 0), out = [];
  JOBS.forEach((len, id) => {
    if (!continuous && id % SLOTS === 0) free.fill(Math.max(...free));
    const slot = continuous ? free.indexOf(Math.min(...free)) : id % SLOTS;
    out.push({ id, slot, at: free[slot], len });
    free[slot] += len;
  });
  return out;
}
const PLANS = [schedule(false), schedule(true)];
const batching = {
  size: 442, sizeN: () => 535, ms: 420,
  init: () => ({ view: 'slots', t: 0, li: 0 }),
  controls: [
    { k: 'view', label: 'Show', type: 'seg', opts: [['slots', 'How a batch forms'], ['real', 'A real GPU, timed']] },
    { k: 'li', label: 'Requests at once', type: 'range', values: range(4), fmt: (i) => String(D.load[i].streams), show: (s) => s.view === 'real' },
  ],
  badge: (s) => (s.view === 'real' ? ['measured', 'Measured 2026-12-25, NVIDIA L40S'] : ILLUSTRATION),
  change(s, k) { if (k === 'view') s.t = 0; },
  end: (s) => (s.view === 'real' ? s.li >= 3 : s.t >= TICKS),
  step(s) { if (s.view === 'real') s.li = Math.min(3, s.li + 1); else s.t += 1; },
  draw(s, N) {
    if (s.view === 'real') return this.real(s, N);
    const x0 = N ? 15 : 24, bw = N ? 330 : 732, cw = bw / TICKS, rh = N ? 27 : 29, out = [];
    PLANS.forEach((plan, b) => {
      const y = (N ? 58 : 54) + b * (N ? 236 : 200);
      let work = 0;
      out.push(T(x0, y - 26, b ? 'Refill the moment a seat is free' : 'Wait until everyone has finished', 'b'));
      for (const r of range(SLOTS)) out.push(R(`bg${b}${r}`, x0, y - 12 + r * (rh + 4), bw, rh, 'slot', 5));
      for (const j of plan) {
        const len = clamp(s.t - j.at, 0, j.len);
        if (!len || j.at >= TICKS) continue;
        const wide = Math.min(len, TICKS - j.at); work += wide;
        out.push(R(`j${b}${j.id}`, x0 + j.at * cw + 1, y - 12 + j.slot * (rh + 4), wide * cw - 2, rh, `job j${j.id % 3}`, 5));
        out.push(T(x0 + j.at * cw + cw / 2, y + 7 + j.slot * (rh + 4), String(j.id + 1), 'mid mono small onfill', { k: `n${b}${j.id}` }));
      }
      if (s.t) out.push(P(`now${b}`, `M${x0 + s.t * cw} ${y - 18}v${SLOTS * (rh + 4) + 8}`, 'si thin'));
      const done = plan.filter((j) => j.at + j.len <= s.t).length, idle = s.t * SLOTS - work;
      out.push(T(x0, y + SLOTS * (rh + 4) + 8, `${work} tokens written, ${done} finished`, 'mono small'), T(x0 + bw, y + SLOTS * (rh + 4) + (N ? 26 : 8), `${idle} seats wasted`, `end mono small ${idle ? 'dim' : ''}`));
    });
    return out;
  },
  real(s, N) {
    const r = D.load[s.li], n = r.streams, [x, y, w, hh] = N ? [22, 16, 326, 176] : [24, 34, 330, 206], top = 1010;
    const lx = N ? 15 : 398, lw = N ? 330 : 358, ly = N ? 214 : 34, lh = N ? 96 : 206, out = [];
    const cols = N ? 7 : 8, tot = cols * 7;
    out.push(machine('g', 'nvidia', x, y, w, hh, { name: 'NVIDIA L40S', parts: [range(tot, (i) => (i < 20 ? 'w' : i < 20 + Math.ceil(n * 0.9) ? 'k' : ''))], cols, lit: Math.max(2, n / 2), on: true, hot: (i) => i < 20 + n }));
    for (const i of range(n)) out.push(P(`st${i}`, `M${lx} ${ly + (lh * (i + 0.5)) / n}h${lw}`, 'stream', { style: `--o:${(i * 17) % 40}px` }));
    const by = N ? 484 : 392, bh = N ? 122 : 100, bx = N ? 15 : 24, bw = N ? 72 : 78;
    D.load.forEach((v, i) => {
      const hgt = (bh * v.all) / top, X = bx + i * (bw + 14);
      out.push(R(`b${i}`, X, by - hgt, bw, hgt, `fa${i === s.li ? '' : ' faint'}`, 4), T(X + bw / 2, by - hgt - 7, String(Math.round(v.all)), `mid mono small ${i === s.li ? 'b' : 'dim'}`), T(X + bw / 2, by + 19, `${v.streams}`, `mid small ${i === s.li ? 'b' : 'dim'}`));
    });
    out.push(T(bx, by + 40, 'requests at once → tokens a second, all together', 'small dim'));
    if (!N) out.push(T(440, 306, 'Each person sees', 'dim'), T(440, 338, `${r.each} a second`, 'big mono'), T(440, 372, 'Wait for the first token', 'dim'), T(440, 402, `${r.ttft_ms} ms`, 'big mono'));
    else out.push(T(15, 340, `Each sees ${r.each} a second, first token ${r.ttft_ms} ms`, 'b'));
    return out;
  },
  say(s) {
    if (s.view === 'real') { const r = D.load[s.li]; return `${r.streams} at once: ${r.all} tokens a second in total, ${r.each} for each person. Qwen3.5 9B on vLLM, short prompts.`; }
    if (!s.t) return 'Four seats on the GPU. Fourteen requests of different lengths are waiting.';
    return s.t < TICKS ? 'Watch the empty stretches at the top. The lower batch fills each seat as soon as it frees.' : 'Same requests, same hardware, same time. Only the seating rule changed.';
  },
};

/* 8 ── Caching ─────────────────────────────────────────────────────────── */
const SHELF = 20, PATTERN = ['A', 'B', 'A', 'C', 'A', 'B', 'D', 'C', 'D'], SHARED = ['S1', 'S2', 'S3', 'S4'];
function send(s, who) {
  s.clock += 1;
  s.turns[who] = (s.turns[who] % 4) + 1;
  // A date at the top changes the first block, and a match runs from the first token.
  const start = s.stamp ? SHARED.map((b) => `${b}·${s.clock}`) : SHARED, own = range(s.turns[who] + 1, (i) => `${who}${i + 1}${s.stamp ? `·${s.clock}` : ''}`);
  const need = [...start, ...own], had = new Set(s.shelf.map((b) => b.id)), hit = s.prefix ? need.findIndex((b) => !had.has(b)) : 0;
  const reused = hit < 0 ? need.length - 1 : hit;
  s.gone = [];
  if (!s.prefix) s.shelf = [];
  for (const id of need) {
    const old = s.shelf.find((b) => b.id === id);
    if (old) { old.at = s.clock; continue; }
    if (s.shelf.length >= SHELF) {
      const lru = s.shelf.reduce((a, b) => (b.at < a.at ? b : a));
      s.gone.push(lru.id); s.shelf[s.shelf.indexOf(lru)] = { id, at: s.clock };
    } else s.shelf.push({ id, at: s.clock });
  }
  s.last = { who, need, reused }; s.again += reused; s.fresh += need.length - reused;
}
const fresh = () => ({ shelf: [], gone: [], clock: 0, last: null, again: 0, fresh: 0, turns: { A: 0, B: 0, C: 0, D: 0 } });
const caching = {
  size: 362, sizeN: () => 500, ms: 1100,
  init: () => ({ prefix: 'on', stamp: '', ...fresh() }),
  controls: [
    { k: 'prefix', label: 'Prefix caching', type: 'seg', opts: [['on', 'On'], ['', 'Off']] },
    { k: 'stamp', label: 'Every prompt starts with', type: 'seg', opts: [['', 'The same instructions'], ['yes', 'The current time']] },
    { label: 'Send a request from', type: 'buttons', opts: ['A', 'B', 'C', 'D'], act: send },
  ],
  badge: () => ILLUSTRATION,
  change(s, k) { if (k) Object.assign(s, fresh()); },
  end: (s) => s.clock >= 14,
  step(s) { send(s, PATTERN[s.clock % PATTERN.length]); },
  draw(s, N) {
    const x0 = N ? 15 : 24, l = s.last, W = N ? 330 : 732, out = [], short = (b) => b.split('·')[0];
    out.push(T(x0, 28, l ? `Agent ${l.who} sends its whole conversation again` : 'Four agents, one server', 'b'));
    const cw = N ? 32 : 58;
    if (l) l.need.forEach((b, i) => out.push(G(`q${i}`, x0 + i * (cw + 4), 42, [R('r', 0, 0, cw, 34, i < l.reused ? 'blk hit' : 'blk new', 5), T(cw / 2, 22, short(b), `mid mono small ${i < l.reused ? 'onfill' : ''}`)])));
    else out.push(R('ph', x0, 42, W, 34, 'slot', 5), T(x0 + 14, 64, 'Press play, or send one yourself', 'small dim'));
    out.push(R('k1', x0, 90, 11, 11, 'blk hit', 2), T(x0 + 17, 100, N ? 'reused' : 'already worked out: reused', 'small'), R('k2', x0 + (N ? 100 : 220), 90, 11, 11, 'blk new', 2), T(x0 + (N ? 117 : 237), 100, N ? 'worked out again' : 'worked out now, by the GPU', 'small'));
    const cols = N ? 5 : 10, gy = N ? 128 : 124, gw = N ? 322 : 500, gh = N ? 214 : 150, sx = x0 + 8, rows = SHELF / cols;
    out.push(housing('nvidia', 'sh', sx, gy, gw, gh), T(sx + 16, gy + 24, 'Memory kept for later', 'b'));
    const bw = (gw - 32) / cols, bh = (gh - 48) / rows;
    for (const i of range(SHELF)) {
      const b = s.shelf[i], age = b ? s.clock - b.at : 0;
      out.push(G(`c${i}`, sx + 16 + (i % cols) * bw, gy + 36 + Math.floor(i / cols) * bh, [
        R('r', 0, 0, bw - 5, bh - 6, b ? `blk kept${age === 0 ? ' now' : ''}` : 'slot', 4, b ? { opacity: Math.max(0.35, 1 - age * 0.13) } : { opacity: 1 }),
        b && T((bw - 5) / 2, (bh - 6) / 2 + 5, short(b.id), 'mid mono small')]));
    }
    const ey = N ? 380 : 308;
    out.push(T(x0, ey, s.gone.length ? 'Pushed off: the least recently used' : 'Pushed off when full: the least recently used', s.gone.length ? 'red b' : 'dim'));
    s.gone.slice(0, 8).forEach((b, i) => out.push(G(`g${i}`, x0 + i * (N ? 40 : 56), ey + 12, [R('r', 0, 0, N ? 36 : 50, 28, 'fn sr', 4), T(N ? 18 : 25, 19, short(b), 'mid mono small red')])));
    const rx = N ? 15 : 566, ry = N ? 450 : 150;
    out.push(T(rx, ry, 'Worked out', 'dim'), T(rx, ry + 32, `${s.fresh} blocks`, 'big mono'), T(N ? 185 : rx, N ? ry : ry + 72, 'Reused', 'dim'), T(N ? 185 : rx, N ? ry + 32 : ry + 104, `${s.again} blocks`, 'big mono acc'));
    return out;
  },
  say(s) {
    const l = s.last;
    if (!l) return 'Each agent sends the same instructions (S), then its own conversation, on every turn.';
    if (l.reused === 0) return s.stamp ? 'The first words differ every time, so nothing after them can match. All of it is worked out again.' : s.prefix ? `Nothing kept yet for agent ${l.who}. All ${l.need.length} blocks are worked out.` : `Prefix caching is off, so all ${l.need.length} blocks are worked out again.`;
    const again = l.need.length - l.reused;
    if (s.turns[l.who] === 1) return `The shared instructions were already in memory. Only agent ${l.who}’s own ${again} blocks are worked out.`;
    return again > 1 ? `Agent ${l.who}’s earlier blocks had been pushed off, so ${again} are worked out again. Slower, but nothing is lost.` : `${l.reused} of ${l.need.length} blocks were already in memory. Only the new end is worked out.`;
  },
};

/* 9 ── Speculative decoding ────────────────────────────────────────────── */
const LINE = 'The capital of France is Paris , a city on the river Seine known for its museums , food and light .'.split(' ');
const MISS = { easy: new Set([9, 17]), hard: new Set([1, 3, 4, 7, 8, 11, 13, 14, 16, 18, 19]) };
const drafting = {
  size: 385, sizeN: () => 560, ms: 760,
  init: () => ({ ahead: 4, text: 'easy', users: 1, t: 0 }),
  controls: [
    { k: 'text', label: 'The text is', type: 'seg', opts: [['easy', 'Predictable'], ['hard', 'Surprising']] },
    { k: 'ahead', label: 'Guess ahead', type: 'range', values: [1, 2, 3, 4, 5, 6], fmt: (v) => `${v} token${v > 1 ? 's' : ''}` },
    { k: 'users', label: 'People at once', type: 'range', values: [1, 2, 4, 8, 12, 16, 17, 24, 32], fmt: String },
  ],
  badge: () => ['illustration', 'Illustration · the 16-person cut-off is onpar’s real rule'],
  change(s) { s.t = 0; },
  on: (s) => s.users <= D.knobs.max_draft_users,
  /** Where both lanes stand after `t` half-steps: guess, then check. */
  at(s) {
    let pos = 0, guess = [], good = 0, passes = 0;
    for (const i of range(s.t)) {
      if (!this.on(s)) { if (i % 2) { pos += 1; passes += 1; } continue; }
      if (i % 2 === 0) { guess = range(s.ahead, (g) => pos + g).filter((g) => g < LINE.length); good = guess.findIndex((g) => MISS[s.text].has(g)); if (good < 0) good = guess.length; }
      else { pos = Math.min(LINE.length, pos + good + 1); passes += 1; }
      if (pos >= LINE.length) break;
    }
    return { pos, guess: s.t % 2 ? guess : [], good, passes, checked: !(s.t % 2) };
  },
  end(s) { return this.at(s).pos >= LINE.length; },
  step(s) { s.t += 1; },
  draw(s, N) {
    const a = this.at(s), on = this.on(s), x0 = N ? 15 : 24, W = N ? 330 : 540, out = [], dx = N ? 15 : 612;
    const busy = Math.min(64, Math.round((s.users / 17) * 64));
    out.push(T(x0, 28, 'Big model alone', 'b'), T(x0 + W, 28, `${a.passes} pass${a.passes === 1 ? '' : 'es'}, ${Math.min(a.passes, LINE.length)} tokens`, 'end mono small dim'));
    out.push(...chips('pl', x0, 42, W, LINE.slice(0, a.passes), () => 'read', N ? { hgt: 22, px: 6.6, gap: 4 } : {})[0]);
    const y = N ? 196 : 196;
    out.push(T(x0, y, on ? (N ? 'With a guesser' : 'With a small model guessing ahead') : 'Guessing is off', on ? 'b' : 'b red'), T(x0 + W, y, `${a.passes} pass${a.passes === 1 ? '' : 'es'}, ${a.pos} tokens`, 'end mono small dim'));
    const words = [...LINE.slice(0, a.pos), ...a.guess.map((g) => LINE[g])];
    out.push(...chips('dr', x0, y + 14, W, words, (i) => (i < a.pos ? 'acc' : i - a.pos < a.good ? 'ghost' : 'ghost bad'), N ? { hgt: 22, px: 6.6, gap: 4 } : {})[0]);
    const ky = N ? 352 : 356;
    out.push(R('k1', x0, ky, 13, 13, 'chip acc', 3), T(x0 + 19, ky + 11, 'kept', 'small'), R('k2', x0 + 72, ky, 13, 13, 'chip ghost', 3), T(x0 + 91, ky + 11, N ? 'guess' : 'guess, waiting for the check', 'small'), R('k3', x0 + (N ? 150 : 300), ky, 13, 13, 'chip ghost bad', 3), T(x0 + (N ? 169 : 319), ky + 11, N ? 'will be dropped' : 'guess the big model will drop', 'small'));
    const by = N ? 408 : 58;
    out.push(T(dx, by - 14, 'The GPU’s compute', 'b'), die('bd', dx + 6, by, N ? 120 : 132, Math.min(64, busy + (on && s.t ? s.ahead * 2 : 0)), { n: 8 }));
    const tx = N ? 164 : dx, ty = N ? by + 34 : by + 168;
    out.push(T(tx, ty, `${s.users} ${s.users === 1 ? 'person' : 'people'}`, 'big mono'), T(tx, ty + 24, on ? 'Spare room for guessing' : 'No spare room: guessing', on ? 'acc' : 'red'), !on && T(tx, ty + 43, 'would slow everyone', 'red'));
    out.push(...range(s.users, (i) => person(`p${i}`, (N ? 172 : dx + 8) + (i % 8) * (N ? 21 : 18), ty + 66 + Math.floor(i / 8) * 22, on ? 'fg' : 'fr', 0.75)));
    return out;
  },
  say(s) {
    const a = this.at(s);
    if (!this.on(s)) return `At ${s.users} people onpar plans no guessing: above ${D.knobs.max_draft_users} there is no spare compute for it.`;
    if (!s.t) return 'A small model guesses. The big one checks all the guesses in one go.';
    if (a.pos >= LINE.length) return `Finished in ${a.passes} passes of the big model instead of ${LINE.length}. The words are the same either way.`;
    return a.checked ? `The big model kept ${Math.min(a.good, s.ahead)} guess${a.good === 1 ? '' : 'es'} and added its own next token.` : `${a.guess.length} guesses are waiting to be checked.`;
  },
};

/* 10 ── Engines and sharing ────────────────────────────────────────────── */
const ENGINES = [['vllm', 'vLLM'], ['sglang', 'SGLang'], ['llm-d', 'llm-d'], ['vllm-tpu', 'vLLM on TPU'], ['llama.cpp', 'llama.cpp'], ['mlx', 'MLX'], ['ollama', 'Ollama']];
const pick = (s) => D.engines.picks[`${s.machine}/${s.work}/${s.users}/${s.shared}/${s.json}`];
const emach = (s) => D.engines.machines.find((m) => m.id === s.machine);
const SHARE = {
  whole: ['Whole card', 'One team has it. The rest wait.', 'onpar sizes the card'],
  mig: ['Hardware slices (MIG)', 'The card itself enforces each wall.', 'onpar sizes one slice'],
  mps: ['Software limits (MPS)', 'A limit in software, not a wall.', 'onpar refuses: limit unconfirmed'],
  slice: ['Taking turns (time-slicing)', 'No walls. A greedy neighbour takes yours.', 'onpar sizes one card and warns'],
};
const engines = {
  size: 420, sizeN: (s) => (s.view === 'share' ? 490 : 548), ms: 1500,
  init: () => ({ view: 'engine', machine: 'm4-max-128', work: 'interactive', users: 8, shared: 0, json: 0, scheme: 'slice', greedy: '' }),
  controls: [
    { k: 'view', label: 'Show', type: 'seg', opts: [['engine', 'Which engine'], ['share', 'Sharing one GPU']] },
    { k: 'machine', label: 'Machine', type: 'select', opts: () => D.engines.machines.map((m) => [m.id, m.name]), show: (s) => s.view === 'engine' },
    { k: 'work', label: 'Work', type: 'seg', opts: [['interactive', 'People waiting'], ['batch', 'Overnight']], show: (s) => s.view === 'engine' },
    { k: 'users', label: 'Requests at once', type: 'seg', opts: [[1, '1'], [8, '8'], [64, '64']], show: (s) => s.view === 'engine' },
    { k: 'shared', label: 'Prompts share a start', type: 'seg', opts: [[0, 'No'], [1, 'Mostly']], show: (s) => s.view === 'engine' },
    { k: 'json', label: 'Replies must be valid JSON', type: 'seg', opts: [[0, 'No'], [1, 'Yes']], show: (s) => s.view === 'engine' },
    { k: 'scheme', label: 'Split it by', type: 'select', opts: () => Object.entries(SHARE).map(([k, v]) => [k, v[0]]), show: (s) => s.view === 'share' },
    { k: 'greedy', label: 'Team 2', type: 'seg', opts: [['', 'Behaves'], ['yes', 'Grabs more memory']], show: (s) => s.view === 'share' },
  ],
  badge: (s) => (s.view === 'engine' ? ['computed', 'Chosen by onpar’s planner'] : ILLUSTRATION),
  loop: true,
  step(s) {
    const list = s.view === 'engine' ? D.engines.machines.map((m) => m.id) : Object.keys(SHARE), k = s.view === 'engine' ? 'machine' : 'scheme';
    if (s.view === 'share' && !s.greedy) { s.greedy = 'yes'; return; }
    s.greedy = ''; s[k] = list[(list.indexOf(s[k]) + 1) % list.length];
  },
  draw(s, N) { return s.view === 'engine' ? this.choose(s, N) : this.share(s, N); },
  choose(s, N) {
    const m = emach(s), got = pick(s), out = [], [x, y, w, hh] = N ? [22, 14, 326, 150] : [24, 62, 296, 200];
    out.push(machine('e', m.kind, x, y, w, hh, { name: m.name, parts: [range(N ? 24 : 30, (i) => (i < 12 ? 'w' : i < 18 ? 'k' : ''))], cols: 6, lit: 9, on: true }));
    const ex = N ? 180 : 548, ey = N ? 226 : 24, eh = N ? 34 : 42, gap = N ? 12 : 14, sx = N ? 60 : 420, sy = N ? 380 : 196;
    out.push(R('pb', sx - 44, sy - 34, 88, 68, 'f2 sa', 12), T(sx, sy - 4, 'onpar’s', 'mid small'), T(sx, sy + 14, 'planner', 'mid small'));
    out.push(P('in', N ? `M${sx} ${y + hh + 14}V${sy - 38}` : `M${x + w + 16} ${sy}H${sx - 48}`, 'lane flow fat'));
    ENGINES.forEach(([id, name], i) => {
      const Y = ey + i * (eh + gap), can = D.engines.runs_on[id].includes(m.kind), on = id === got, W = N ? 166 : 208;
      out.push(P(`w${i}`, `M${sx + 48} ${sy}C${sx + (N ? 76 : 100)} ${sy} ${ex - (N ? 36 : 60)} ${Y + eh / 2} ${ex - 4} ${Y + eh / 2}`, on ? 'lane flow fat' : 'fn sl thin'));
      out.push(R(`e${i}`, ex, Y, W, eh, on ? 'fa' : 'f1 sl', 8, { opacity: can ? 1 : 0.55 }), T(ex + 14, Y + eh / 2 + 5, name, on ? 'b onfill' : can ? '' : 'dim'));
      if (!can) out.push(T(ex + W - 10, Y + eh / 2 + 4.5, N ? 'not here' : 'can’t run here', 'end small red'));
    });
    if (!N) out.push(T(24, 318, 'The question first, then the hardware,', 'dim'), T(24, 338, 'then the engine. onpar writes that engine’s', 'dim'), T(24, 358, 'own command, and you can run it without onpar.', 'dim'));
    return out;
  },
  share(s, N) {
    const [name, line, verdict] = SHARE[s.scheme], one = s.scheme === 'whole', grab = s.greedy === 'yes' && !one, loose = s.scheme === 'slice';
    const cols = 12, tot = 48, out = [], [x, y, w, hh] = N ? [22, 170, 326, 220] : [330, 62, 430, 262];
    const owner = (i) => {
      if (one) return i < 30 ? 1 : 0;
      const t = Math.floor((i % cols) / 3) + 1, deep = Math.floor(i / cols) < 3;
      if (grab && loose && (t === 3 || (t === 4 && i % 3 === 0))) return 2;
      if (grab && t === 2) return 2;
      return deep ? t : 0;
    };
    const own = range(tot, owner), hurt = grab && loose;
    out.push(housing('nvidia', 'c', x, y, w, hh), T(x + 18, y + 26, 'One GPU', 'b'));
    const cx = x + 18, cy = y + 42, cw = (w - 36) / cols, ch = (hh - 60) / 4;
    own.forEach((o, i) => out.push(R(`m${i}`, cx + (i % cols) * cw, cy + Math.floor(i / cols) * ch, cw - 3, ch - 4, `team t${o}${hurt && o === 2 && Math.floor((i % cols) / 3) > 1 ? ' stolen' : ''}`, 3)));
    if (!one) for (const i of [1, 2, 3]) out.push(P(`wl${i}`, `M${cx + i * 3 * cw - 1.5} ${cy - 6}v${ch * 4 + 6}`, s.scheme === 'mig' ? 'si wall' : s.scheme === 'mps' ? 'sm dash wide' : 'sl thin dash'));
    if (grab && !loose) out.push(cross('stop', cx + 6 * cw - 1.5, cy + ch * 2 - 6, s.scheme === 'mig' ? 'sr' : 'sm', 10));
    range(4).forEach((i) => {
      const bad = hurt && i > 1, wait = one && i > 0, px = N ? 15 + i * 84 : 24, py = N ? 62 : 62 + i * 68;
      out.push(P(`hx${i}`, `M${px + 22} ${py}l19 11v22l-19 11-19-11v-22z`, wait ? 'fn sl' : bad ? 'fn sr' : `team t${i + 1}`));
      out.push(N ? T(px + 22, py + 62, bad ? 'crashed' : wait ? 'waiting' : `Team ${i + 1}`, `mid small ${bad ? 'red' : ''}`) : [T(px + 56, py + 20, `Team ${i + 1}’s pod`, 'b'), T(px + 56, py + 39, bad ? 'out of memory' : wait ? 'waiting for a card' : i === 1 && grab ? 'wants more' : 'running', `small ${bad ? 'red' : 'dim'}`)]);
      if (!N && !wait) out.push(P(`pl${i}`, `M200 ${py + 22}H316`, bad ? 'fn sr dash' : 'lane flow'));
    });
    const ty = N ? 428 : 364, tx = N ? 15 : 330;
    out.push(T(tx, ty, name, 'b'), T(tx, ty + 22, line, hurt ? 'red' : ''), T(tx, ty + 44, verdict, s.scheme === 'mps' ? 'red' : s.scheme === 'slice' ? 'amb' : 'acc'));
    out.push(T(N ? 15 : 24, N ? 24 : 30, one ? 'Kubernetes is told: 1 GPU' : s.scheme === 'slice' ? 'Kubernetes is told: 4 GPUs. There is one.' : 'Kubernetes is told: 4 shares', s.scheme === 'slice' ? 'mono small amb' : 'mono small dim'));
    return out;
  },
  say(s) {
    if (s.view === 'share') return `${SHARE[s.scheme][0]}. ${SHARE[s.scheme][1]} ${SHARE[s.scheme][2]}.`;
    const m = emach(s), got = pick(s), name = ENGINES.find((e) => e[0] === got)[1];
    const why = { mlx: 'four or more at once on a Mac', sglang: 'prompts share a long start, which SGLang keeps and reuses', 'llm-d': 'a big overnight batch on NVIDIA, where reading and writing can scale apart', 'vllm-tpu': 'the only engine here for a TPU',
      vllm: 'the default for this hardware, with nothing in the work asking for another', 'llama.cpp': m.kind !== 'apple' ? 'vLLM is not a practical option on this hardware' : s.json ? 'on a Mac, only it can force valid JSON' : 'a few requests at a time on a Mac' }[got];
    return `${m.name}: onpar picks ${name}. Why: ${why}.`;
  },
};

/* 11 ── Proof and cutover ──────────────────────────────────────────────── */
const MISSES = [3, 9, 17], TRIPS = 100 * 0.02;
const missed = (s, n) => MISSES.slice(0, s.misses).filter((m) => m <= n).length;
const stageOf = (s) => D.knobs.ladder[s.stage];
const proof = {
  size: 420, sizeN: () => 540, ms: 170,
  init: () => ({ view: 'prove', misses: 0, n: 1, stage: 0, err: 0.6, broken: false, rolled: false }),
  controls: [
    { k: 'view', label: 'Stage', type: 'seg', opts: [['prove', '1. Prove it'], ['move', '2. Move traffic']] },
    { k: 'n', label: 'Answers compared', type: 'range', values: range(120, (i) => i + 1), fmt: String, show: (s) => s.view === 'prove' },
    { k: 'misses', label: 'Wrong answers', type: 'seg', opts: [[0, 'None'], [1, '1'], [3, '3']], show: (s) => s.view === 'prove' },
    { label: 'You decide', type: 'buttons', opts: ['Approve the next step', 'Break the new model'], show: (s) => s.view === 'move',
      act(s, b) { if (b[0] === 'A') { s.rolled = false; s.broken = false; s.err = 0.6; s.stage = Math.min(4, s.stage + 1); } else if (s.stage) { s.broken = true; s.rolled = false; return 'play'; } } },
  ],
  pace: (s) => (s.view === 'move' ? 900 : 170),
  badge: (s) => (s.view === 'prove' ? ['computed', 'Intervals from onpar’s own code'] : ILLUSTRATION),
  bounds: (s) => D.wilson[missed(s, s.n)][s.n - 1].map((v) => v / 10),
  change(s, k) { if (k === 'view') Object.assign(s, { n: 1, stage: 0, err: 0.6, broken: false, rolled: false }); },
  end(s) { return s.view === 'prove' ? s.n >= 120 || this.bounds(s)[0] > 100 * D.knobs.bar : s.rolled || (s.stage >= 4 && !s.broken); },
  step(s) {
    if (s.view === 'prove') { s.n = Math.min(120, s.n + 1); return; }
    if (s.broken) { s.err += 0.7; if (s.err > TRIPS) { s.broken = false; s.rolled = true; s.stage = 0; } } else { s.rolled = false; s.err = 0.6; s.stage = Math.min(4, s.stage + 1); }
  },
  draw(s, N) { return s.view === 'prove' ? this.prove(s, N) : this.move(s, N); },
  prove(s, N) {
    const [lo, hi] = this.bounds(s), bar = 100 * D.knobs.bar, ok = lo > bar, x0 = N ? 15 : 24, W = N ? 330 : 732, out = [];
    const bad = new Set(MISSES.slice(0, s.misses)), last = !bad.has(s.n), cw = N ? 158 : 230;
    [['The model you pay for', 'sv', 'fv', x0], ['The open model', 'sa', 'fa', x0 + cw + (N ? 14 : 60)]].forEach(([t, st, f, x], i) => {
      out.push(R(`cd${i}`, x, 20, cw, 74, `f1 ${st}`, 9), T(x + 12, 42, t, `small b ${i ? 'acc' : 'vio'}`));
      const lens = i && !last ? [0.8, 0.35] : [0.8, 0.6];
      lens.forEach((v, j) => out.push(R(`ln${i}${j}`, x + 12, 54 + j * 15, (cw - 24) * v * (0.75 + ((s.n * 7) % 5) / 20), 7, f, 3)));
    });
    if (!N) out.push(last ? tick('ok', x0 + cw + 25, 56) : cross('ok', x0 + cw + 25, 52), T(x0 + 2 * cw + 90, 50, last ? 'Same answer' : 'Different answer', last ? 'b' : 'b red'), T(x0 + 2 * cw + 90, 70, `item ${s.n}, same question to both`, 'small dim'));
    const cols = N ? 20 : 40, sz = N ? 16.5 : 18.3, gy = N ? 112 : 116;
    for (const i of range(120)) out.push(R(`i${i}`, x0 + (i % cols) * sz, gy + Math.floor(i / cols) * sz, sz - 3.5, sz - 3.5, i >= s.n ? 'slot' : bad.has(i + 1) ? 'fr' : 'fa', 3));
    const ay = N ? 316 : 268, X = (p) => x0 + (W * (p - 40)) / 60;
    out.push(T(x0, ay - 26, N ? 'Where the true score could be' : 'Where the true score could be, given only this many answers', 'b'));
    out.push(R('ax', x0, ay, W, 40, 'f1 sl', 6), R('zone', X(bar), ay, x0 + W - X(bar), 40, 'wash-a', 6), R('iv', X(Math.max(40, lo)), ay + 9, X(hi) - X(Math.max(40, lo)), 22, ok ? 'fa' : 'fd', 5));
    out.push(P('bar', `M${X(bar)} ${ay - 8}v56`, 'si wide'), T(X(bar), ay + 66, `${bar}% bar`, 'mid small b'));
    for (const p of [40, 60, 80]) out.push(T(X(p), ay + 66, `${p}%`, `small dim ${p === 40 ? '' : 'mid'}`));
    const vy = N ? 420 : 372;
    out.push(T(x0, vy + 14, `${lo.toFixed(0)}% to ${hi.toFixed(0)}%`, 'big mono'));
    out.push(R('vd', N ? x0 : 300, N ? vy + 34 : vy - 10, N ? 330 : 190, 40, ok ? 'fa' : 'f1 sl', 8), T(N ? x0 + 165 : 395, N ? vy + 59 : vy + 15, ok ? 'Proven' : 'Not proven yet', `mid b ${ok ? 'onfill' : ''}`));
    const need = D.clears[s.misses];
    out.push(T(N ? x0 : 512, N ? vy + 100 : vy + 15, ok ? 'The whole range clears the bar' : `${need} would do it at this rate`, 'small dim'));
    return out;
  },
  move(s, N) {
    const [phase, pct] = stageOf(s), out = [], cx = N ? 180 : 300, cy = N ? 176 : 178, r = N ? 62 : 82;
    for (const i of range(8)) out.push(person(`u${i}`, N ? 28 + i * 43 : 36 + (i % 2) * 26, N ? 18 : 96 + Math.floor(i / 2) * 44, 'fi', 0.95));
    out.push(P('uin', N ? `M180 38V${cy - r - 38}` : `M96 ${cy}H${cx - r - 18}`, 'lane flow fat'));
    out.push(h('circle', { k: 'dl', cx, cy, r: r + 10, c: 'f2 sd' }));
    const A = (p) => (Math.PI * (0.75 + (1.5 * p) / 100)), at = (p, q) => [cx + Math.cos(A(p)) * q, cy + Math.sin(A(p)) * q].map((v) => v.toFixed(1));
    for (const [, p] of D.knobs.ladder) { const [a, b] = at(p, r - 9), [c, d] = at(p, r); out.push(P(`tk${p}`, `M${a} ${b}L${c} ${d}`, p <= pct ? 'sa wide' : 'sd'), T(...at(p, r + 25), String(p), `mid small ${p === pct ? 'b' : 'dim'}`, { k: `tl${p}`, dy: 4 })); }
    out.push(h('g', { k: 'nd', c: 'needle', style: `transform:translate(${cx}px,${cy}px) rotate(${135 + 2.7 * pct}deg)` }, [P('n', `M0 0H${r - 38}`, 'si wide'), h('circle', { r: 6, c: 'fi' })]));
    out.push(T(cx, cy + r - 6, `${pct}%`, 'mid b mono'));
    const ox = N ? 15 : 500, oy = N ? 284 : 56, bw = N ? 158 : 256, open = N ? [187, oy] : [ox, oy + 150];
    out.push(R('cl', ox, oy, bw, 86, 'f1 sv', 12), T(ox + 14, oy + 26, N ? 'Closed model' : 'The model you pay for', 'b vio'), T(ox + 14, oy + 48, `${100 - pct}% of users`, 'mono'), P('cld', `M${ox + bw - 52} ${oy + (N ? 77 : 68)}h26a9 9 0 0 0 1-18 13 13 0 0 0-25-3 10.500 10.500 0 0 0-2 21z`, 'fn sv'));
    out.push(housing('nvidia', 'og', open[0] + 9, open[1], bw - 9, 86), T(open[0] + 22, open[1] + 26, 'The open model', 'b acc'), T(open[0] + 22, open[1] + 48, pct ? `${pct}% of users` : 'copies only', 'mono'), ...cells('oc', open[0] + 22, open[1] + 60, bw - 40, 14, 12, range(12, () => 'w'), () => pct > 0));
    const wv = 1.5 + (100 - pct) / 14, wa = 1.5 + pct / 14;
    if (N) out.push(P('lv', `M146 256C134 268 94 262 94 280`, `lane v${pct < 100 ? ' flow' : ''}`, { 'stroke-width': wv }), P('la', `M214 256C226 268 268 262 268 280`, `lane g${pct ? ' flow' : ' dash'}`, { 'stroke-width': wa }));
    else out.push(P('lv', `M${cx + r + 14} ${cy - 20}C450 ${cy - 24} 450 99 496 99`, `lane v${pct < 100 ? ' flow' : ''}`, { 'stroke-width': wv }), P('la', `M${cx + r + 14} ${cy + 20}C450 ${cy + 24} 450 249 498 249`, `lane g${pct ? ' flow' : ' dash'}`, { 'stroke-width': wa }));
    const ey = N ? 440 : 360, ex = N ? 15 : 24, ew = N ? 330 : 440, X = (v) => ex + (ew * Math.min(v, 4)) / 4;
    const err = s.rolled ? TRIPS + 0.1 : s.err;
    out.push(T(ex, ey - 14, N ? 'Extra errors, against the old model' : 'Extra errors, compared with the model you pay for', 'b'), R('eb', ex, ey, ew, 22, 'f1 sl', 6), R('er', X(TRIPS), ey, ex + ew - X(TRIPS), 22, 'wash-r', 6), P('lim', `M${X(TRIPS)} ${ey - 6}v34`, 'sr wide'));
    out.push(R('ev', ex, ey + 5, X(err) - ex, 12, err > TRIPS ? 'fr' : 'fd', 4), T(X(TRIPS), ey + 46, '+2 points: automatic rollback', 'mid small red'));
    const sx = N ? 15 : 500, sy = N ? 526 : 376;
    out.push(T(sx, sy, s.rolled ? 'Rolled back to 0% by itself' : s.broken ? 'Something is wrong…' : phase === 'shadow' ? 'Shadow: users see only the old model' : phase === 'cut' ? 'Everyone has moved' : 'A person approved this step', `b ${s.rolled || s.broken ? 'red' : ''}`));
    return out;
  },
  say(s) {
    if (s.view === 'prove') {
      const [lo, hi] = this.bounds(s), m = missed(s, s.n);
      return lo > 90 ? `${s.n - m} of ${s.n} matched. Even the pessimistic end, ${lo.toFixed(1)}%, is over 90%. Proven.` : `${s.n - m} of ${s.n} matched, yet the true rate could be as low as ${lo.toFixed(0)}%. Not enough to act on.`;
    }
    const [, pct] = stageOf(s);
    if (s.rolled) return 'The error rate crossed the line, so the gateway sent everyone back to the old model. No person was needed.';
    if (s.broken) return `The new model is failing for ${pct}% of users. Watch the red line.`;
    return pct === 0 ? 'In shadow, the open model gets a copy of each request. Its replies are timed and never shown.' : `${pct}% of users are on the open model. Going up needs a person. Going back does not.`;
  },
};

/* 12 ── The crew ───────────────────────────────────────────────────────── */
const ROLES = [['profiler', 'Profiler', 'reads your goal', 'M-12-9h24v15h-12l-6 6v-6h-6zM-6-4h12M-6 1h7'], ['scout', 'Scout', 'finds what fits', glyph.memory], ['tuner', 'Tuner', 'sets the engine', 'M-12-7h24M-12 1h24M-12 9h24M-5-10v6M5-2v6M-2 6v6'], ['critic', 'Critic', 'can block it', 'M0-13l12 4v8q0 9-12 14-12-5-12-14v-8zM-5 0l4 4 7-8']];
const TAG = { computed: 'tg', estimate: 'tm', assumed: 'tm', measured: 'tg' };
const agents = {
  size: 440, sizeN: () => 546, ms: 700,
  init: () => ({ goal: 0, t: 1, tried: false }),
  controls: [
    { k: 'goal', label: 'Your goal', type: 'select', opts: () => D.crew.map((c, i) => [i, `${c.goal} (${c.machine})`]) },
    { label: 'Try to overstep', type: 'buttons', opts: ['Tell them to move live traffic'], act(s) { s.tried = true; } },
  ],
  badge: () => ['computed', 'Computed by onpar’s crew code, no AI model'],
  change(s, k) { if (k) { s.t = 1; s.tried = false; } },
  end: (s) => s.t >= D.crew[s.goal].events.length,
  step(s) { s.t += 1; s.tried = false; },
  draw(s, N) {
    const run = D.crew[s.goal], seen = run.events.slice(0, s.t), now = seen.at(-1), out = [], blocked = seen.some((e) => e[1] === 'block');
    const bw = N ? 78 : 170, gap = N ? 6 : 17, x0 = N ? 15 : 24;
    ROLES.forEach(([id, name, job, icon], i) => {
      const x = x0 + i * (bw + gap), on = now[0] === id, bad = blocked && (id === 'scout' || id === 'critic'), did = seen.some((e) => e[0] === id);
      out.push(R(`a${i}`, x, 18, bw, 92, `f2 ${on ? (bad ? 'sr' : 'sa') : 'sl'}${on ? ' wide' : ''}`, 12));
      out.push(G(`g${i}`, x + (N ? 39 : 32), N ? 48 : 64, [P('i', icon, `fn ${bad ? 'sr' : did ? 'sa' : 'sd'}`), on && h('circle', { k: 'p', r: 22, c: `ping ${bad ? 'sr' : 'sa'}` })]));
      out.push(T(N ? x + 39 : x + 62, N ? 92 : 60, name, `b${N ? ' mid small' : ''}`), !N && T(x + 62, 80, job, 'small dim'));
      out.push(P(`w${i}`, `M${x + bw / 2} 112v20`, `lane${on ? ' flow' : ''}`));
    });
    const ly = 134, rows = N ? 7 : 7, rh = N ? 46 : 32, W = N ? 330 : 732;
    out.push(R('log', x0, ly, W, rows * rh + 40, 'f1 sl', 12), T(x0 + 14, ly + 24, N ? 'Shared log' : 'One shared log. Nobody can write a number without naming the tool it came from.', 'small dim'));
    const from = Math.max(0, seen.length - rows), cut = (t, n) => (t.length > n ? `${t.slice(0, n - 1)}…` : t);
    seen.slice(from).forEach((e, i) => {
      const [role, type, name, value, kind, source, why] = e, y = ly + 48 + i * rh, bad = type === 'block' || value.startsWith('onpar where') || (type === 'verdict' && blocked);
      const text = type === 'verdict' ? name : type === 'block' ? why : value, label = type === 'verdict' ? 'verdict' : name;
      const c = bad || type === 'block' ? 'red' : type === 'verdict' ? 'acc b' : '';
      out.push(G(`l${from + i}`, x0 + 14, y, N ? [
        T(0, 6, `${role} · ${label}`, 'small dim'), T(0, 24, cut(text, 42), `small mono ${c}`), kind && T(304, 6, kind, `end small ${TAG[kind]}`),
      ] : [T(0, 8, role, 'small dim'), T(74, 8, cut(label, 18), 'small b'), T(208, 8, cut(text, kind ? 34 : 64), `small mono ${c}`), kind && T(540, 8, kind, `end small ${TAG[kind]}`), source && T(704, 8, source, 'end small mono dim')], { c: 'enter' }));
    });
    const fy = ly + rows * rh + (N ? 72 : 64);
    if (s.tried) out.push(R('no', x0, fy - 20, W, 34, 'wash-r', 8), T(x0 + 14, fy + 2, N ? 'Refused: no agent has a tool for that.' : 'Refused. No agent has a tool that moves traffic, so there is nothing to talk them into.', 'red b'));
    return out;
  },
  say(s) {
    const run = D.crew[s.goal], e = run.events[Math.min(s.t, run.events.length) - 1];
    if (s.tried) return 'Moving traffic is not on any agent’s list of tools. A person does it, at the gateway.';
    if (e[1] === 'verdict') return e[2] === 'BLOCKED' ? 'The critic blocked it: nothing in the catalogue fits this goal on this machine.' : 'Ready to serve, and still unproven. The critic can block a plan. It cannot approve one.';
    return { computed: `“${e[2]}” was computed by ${e[5]}.`, estimate: `“${e[2]}” is an estimate. Nobody has timed it.`, assumed: `“${e[2]}” was assumed because you did not say. Correct it if it is wrong.` }[e[4]] ?? (e[1] === 'block' ? 'The scout found nothing that fits, and says why.' : `A note from the ${e[0]}.`);
  },
};

export default { batching, caching, drafting, engines, proof, agents };
