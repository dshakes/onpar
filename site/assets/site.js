// The landing page's behaviour. No framework, no build step, no third-party request.
// Every result shown here is read from assets/data/*.json, which tools/site_data.py
// writes by running onpar's own code. Nothing below makes up a number.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const root = document.documentElement;
const still = matchMedia('(prefers-reduced-motion: reduce)');
// Motion can also be stopped here, by the button in the footer or from the palette.
const calm = () => still.matches || root.classList.contains('calm');
const wait = (ms) => new Promise((r) => setTimeout(r, calm() ? 0 : ms));
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const ill = (n) => `<svg class="ill" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const load = (n) => fetch(`assets/data/${n}.json`).then((r) => { if (!r.ok) throw new Error(`${n}.json: ${r.status}`); return r.json(); });
const both = (plain, tech) => `<span class="p">${plain}</span><span class="t">${tech}</span>`;
const store = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
// Draw in CSS pixels, so type in a chart is the same size at every width.
const onWidth = (el, fn) => { let w = 0; new ResizeObserver(() => requestAnimationFrame(() => { const n = Math.round(el.clientWidth); if (n && n !== w) { w = n; fn(n); } })).observe(el); };
const once = (el, fn, margin = '0px') => { const o = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { o.disconnect(); fn(); } }, { rootMargin: margin, threshold: margin === '0px' ? 0.35 : 0 }); o.observe(el); };

/* --- theme, reading mode, copy --- */
// A change of the whole page is one crossfade where the browser can, and instant where it cannot.
function change(fn, kind = 'fade') {
  if (!document.startViewTransition || calm() || document.hidden) { fn(); return; }
  root.dataset.vt = kind;
  document.startViewTransition(fn).finished.finally(() => { delete root.dataset.vt; });
}
function flipTheme() {
  const now = root.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
  const b = $('#theme').getBoundingClientRect();
  root.style.setProperty('--tx', `${b.left + b.width / 2}px`); root.style.setProperty('--ty', `${b.top + b.height / 2}px`);
  change(() => { root.dataset.theme = now === 'light' ? 'dark' : 'light'; }, 'theme');
  store('onpar-theme', now === 'light' ? 'dark' : 'light');
}
$('#theme').addEventListener('click', flipTheme);
function setMode(m) {
  root.dataset.mode = m;
  $$('[data-set-mode]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.setMode === m)));
  document.dispatchEvent(new Event('onpar-mode'));
}
setMode(root.dataset.mode === 'tech' ? 'tech' : 'plain');
const pickMode = (m) => { change(() => setMode(m)); store('onpar-mode', m); };
$$('[data-set-mode]').forEach((b) => b.addEventListener('click', () => pickMode(b.dataset.setMode)));

function setCalm(on) {
  root.classList.toggle('calm', on);
  $('#calm').setAttribute('aria-pressed', String(on));
  // An animation inside a picture file can only be stopped by showing the still one.
  $$('.mark').forEach((m) => { m.dataset.moving ??= m.getAttribute('src'); m.src = on ? `assets/brand/mark${m.matches('.for-dark') ? '-on-dark' : ''}.svg` : m.dataset.moving; });
  store('onpar-calm', on ? '1' : '');
  document.dispatchEvent(new Event('onpar-calm'));
}
$('#calm').hidden = still.matches;
$('#calm').addEventListener('click', () => setCalm(!root.classList.contains('calm')));
try { if (localStorage.getItem('onpar-calm')) setCalm(true); } catch {}

const wireCopy = (el) => $$('.copy', el).forEach((b) => {
  b.hidden = false;
  b.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(b.dataset.c); b.textContent = 'Copied'; } catch { b.textContent = 'Select it'; }
    setTimeout(() => { b.textContent = 'Copy'; }, 1600);
  });
});
wireCopy(document);
const cmd = (c, cls = '') => `<div class="cmd ${cls}"><code>${esc(c)}</code><button class="copy" type="button" data-c="${esc(c)}" hidden>Copy</button></div>`;

/* --- light, depth, and rest --- */
{
  // One listener for every card: it tells the one under the pointer where the light is.
  let lit = null, pull = null;
  const hero = $('.hero');
  if (matchMedia('(hover: hover) and (pointer: fine)').matches) addEventListener('pointermove', (e) => {
    const on = e.target instanceof Element ? e.target : null, card = on?.closest('.glow'), btn = on?.closest('.copy,.more');
    if (card !== lit) { lit?.classList.remove('lit-up'); card?.classList.add('lit-up'); lit = card; }
    if (card) { const b = card.getBoundingClientRect(); card.style.setProperty('--x', `${e.clientX - b.left}px`); card.style.setProperty('--y', `${e.clientY - b.top}px`); }
    if (still.matches) return;
    if (btn !== pull) { pull?.style.removeProperty('--mx'); pull?.style.removeProperty('--my'); pull = btn; }
    if (btn) { const b = btn.getBoundingClientRect(); btn.style.setProperty('--mx', `${((e.clientX - b.left) / b.width - 0.5) * 8}px`); btn.style.setProperty('--my', `${((e.clientY - b.top) / b.height - 0.5) * 6}px`); }
    if (hero.contains(on)) { hero.style.setProperty('--px', ((e.clientX / innerWidth) * 2 - 1).toFixed(2)); hero.style.setProperty('--py', ((e.clientY / innerHeight) * 2 - 1).toFixed(2)); }
  }, { passive: true });
  // Nothing off screen moves.
  const nap = new IntersectionObserver((es) => es.forEach((e) => e.target.classList.toggle('asleep', !e.isIntersecting)), { rootMargin: '80px' });
  $$('main>section').forEach((s) => nap.observe(s));
  // A figure counts up the first time it is seen, and only then.
  $$('[data-count]').forEach((el) => {
    if (still.matches) return;
    const to = +el.dataset.count, digits = (el.dataset.count.split('.')[1] || '').length, end = el.textContent;
    once(el, () => {
      const t0 = performance.now();
      const step = (now) => { const k = Math.min(1, (now - t0) / 900); el.textContent = k < 1 ? (to * (1 - (1 - k) ** 3)).toLocaleString('en', { minimumFractionDigits: digits, maximumFractionDigits: digits }) : end; if (k < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step);
    });
  });
}

/* --- the simulator --- */
const ROLES = ['profiler', 'scout', 'tuner', 'critic'];
const sim = { data: null, machine: null, goal: null, run: 0 };
const railItem = (r) => $(`[data-agent=${r}]`);

function drawWires() {
  const rail = $('#rail'), svg = $('.wires');
  const box = rail.getBoundingClientRect();
  const at = ROLES.map((r) => { const b = $('.orb', railItem(r)).getBoundingClientRect(); return [b.left - box.left + b.width / 2, b.width / 2]; });
  svg.innerHTML = at.slice(1).map(([x, r], i) => `<path d="M${at[i][0] + r + 6} ${r}H${x - r - 6}"/>`).join('');
  sim.at = at;
}

async function send(i, text, run) {
  // One agent hands the next what it worked out.
  $$('.wires path')[i]?.classList.add('lit');
  if (calm() || !text) return;
  const p = document.createElement('span');
  p.className = 'packet';
  p.textContent = text;
  p.setAttribute('aria-hidden', 'true');
  $('#rail').append(p);
  const half = p.offsetWidth / 2, limit = $('#rail').clientWidth - p.offsetWidth;
  const x = (n) => Math.max(0, Math.min(limit, sim.at[n][0] - half));
  await p.animate(
    [{ transform: `translateX(${x(i)}px) scale(.6)`, opacity: 0 }, { transform: `translateX(${x(i)}px)`, opacity: 1, offset: 0.18 },
     { transform: `translateX(${x(i + 1)}px)`, opacity: 1, offset: 0.84 }, { transform: `translateX(${x(i + 1)}px) scale(.6)`, opacity: 0 }],
    { duration: 1000, easing: 'cubic-bezier(.5,0,.2,1)' }).finished;
  p.remove();
  return run === sim.run;
}

const focusHead = (el, focus) => { if (focus) $('h2', el)?.focus({ preventScroll: true }); };

function resetRail() {
  sim.run += 1;
  $('#sim-said').textContent = '';
  $$('#rail li').forEach((li) => { li.className = ''; });
  $$('.packet').forEach((p) => p.remove());
  drawWires();
}

function pickMachine(focus) {
  resetRail();
  light(null);
  const el = $('#stage'), chips = sim.data.machines.filter((m) => m.chip);
  el.innerHTML = `<div class="top-row"><h2 tabindex="-1">Pick your machine</h2><select aria-label="Another machine"><option value="">Another machine</option>${sim.data.machines.filter((m) => !m.chip).map((m) => `<option value="${m.id}">${esc(m.name)}</option>`).join('')}</select></div><div class="tiles">${chips.map((m) => {
    return `<button type="button" data-m="${m.id}">${ill(m.pic)}<span>${esc(m.name)}</span></button>`;
  }).join('')}</div>`;
  const go = (id) => { sim.machine = sim.data.machines.find((m) => m.id === id); pickGoal(true); };
  $$('[data-m]', el).forEach((b) => b.addEventListener('click', () => go(b.dataset.m)));
  $('select', el).addEventListener('change', (e) => e.target.value && go(e.target.value));
  focusHead(el, focus);
}

function pickGoal(focus) {
  resetRail();
  light({ blocks: [] });
  const el = $('#stage');
  el.innerHTML = `<div class="top-row"><h2 tabindex="-1">What are you building?</h2><button type="button" class="back">Change machine</button></div><div class="tiles nine">${sim.data.goals.map((g) => `<button type="button" data-g="${g.id}">${ill(g.pic)}<span>${esc(g.label)}</span></button>`).join('')}</div>`;
  $$('[data-g]', el).forEach((b) => b.addEventListener('click', () => { sim.goal = sim.data.goals.find((g) => g.id === b.dataset.g); work(); }));
  $('.back', el).addEventListener('click', () => pickMachine(true));
  focusHead(el, focus);
}

// A run's events, unpacked. `get` returns the last fact by that name.
function read(machine, goal) {
  const d = sim.data;
  const events = d.runs[`${machine}/${goal}`].map(([r, t, n, v, k, w]) => ({
    role: d.roles[r], type: d.types[t], name: d.words[n], kind: d.kinds[k], why: d.words[w],
    value: Array.isArray(v) ? v.map((i) => d.words[i]) : v,
  }));
  const get = (n) => events.findLast((e) => e.type === 'fact' && e.name === n);
  return { events, get, blocks: events.filter((e) => e.type === 'block'), verdict: events.findLast((e) => e.type === 'verdict') };
}
const one = (e) => (Array.isArray(e?.value) ? e.value[0] : e?.value);
const assumed = (e) => (e?.kind === 'assumed' ? ' <span class="pill">assumed</span>' : '');
const estimate = '<span class="pill est">estimate, not measured</span>';
const words = (tokens) => (Math.round((tokens * 0.75) / 100) * 100).toLocaleString('en');
const ENGINE = { vllm: 'vLLM', sglang: 'SGLang', mlx: 'MLX', 'llama.cpp': 'llama.cpp', 'vllm-tpu': 'vLLM for TPU', 'llm-d': 'llm-d', ollama: 'Ollama' };

function results(r) {
  // One entry per agent that ran: what it printed, and what it passes on.
  const out = [], blockedBy = (role) => r.blocks.find((b) => b.role === role);
  const use = one(r.get('use case')), conc = r.get('concurrency'), ctx = r.get('context');
  const label = sim.goal.label.toLowerCase();
  if (blockedBy('profiler')) {
    out.push({ role: 'profiler', bad: true, html: both(`<b class="no-t">Refused.</b> A search index works differently, and onpar does not size those models.`, `<b class="no-t">BLOCKED</b> ${esc(blockedBy('profiler').why)}`) });
    return out;
  }
  out.push({ role: 'profiler', pass: `${use} · ${conc.value} at once`,
    html: both(`A ${esc(label)} job. About ${conc.value} request${conc.value === 1 ? '' : 's'} at the same moment, up to ${words(ctx.value)} words each.`,
      `use case ${esc(use)} · workload ${esc(one(r.get('workload')))} · concurrency ${conc.value}${assumed(conc)} · context ${ctx.value}${assumed(ctx)}`) });
  if (blockedBy('scout')) {
    out.push({ role: 'scout', bad: true, html: both(`<b class="no-t">Nothing fits.</b> None of the ${Object.keys(sim.data.models).length} models onpar knows can do this job on this machine.`, `<b class="no-t">BLOCKED</b> ${esc(blockedBy('scout').why)}`) });
    return out;
  }
  const cand = r.get('candidate'), [id, quant] = one(cand).split(' at '), name = sim.data.models[id];
  const [need, free] = cand.why.match(/[\d.]+/g).map(Number), tps = r.get('decode tok/s'), fits = r.get('fits').value.length;
  Object.assign(r, { need, free, name });
  out.push({ role: 'scout', pass: `${name.replace(/ \(.*/, '')} · ${quant}`,
    html: both(`<b>${esc(name.replace(/ \(.*/, ''))}</b> fits with ${free} GB to spare. ${tps ? `<span class="est">About ${Math.round(tps.value)} word-pieces a second</span> ${estimate}` : ''}`,
      `<b>${esc(id)}</b> at ${esc(quant)} · ${esc(cand.why)} · ${fits} of ${Object.keys(sim.data.models).length} fit${tps ? ` · <span class="est">${tps.value} tok/s</span> ${estimate}` : ''}`) });
  const eng = r.get('engine'), knobs = r.get('settings').value;
  out.push({ role: 'tuner', pass: `${one(eng)} · ${knobs.length} settings`,
    html: both(`Runs on <b>${ENGINE[one(eng)] || esc(one(eng))}</b>, with ${knobs.length} settings chosen for this job.`,
      `<b>${esc(one(eng))}</b> · ${esc(knobs.join(' · '))}`) });
  const bad = blockedBy('tuner');
  out.push({ role: 'critic', bad: !!bad,
    html: bad ? both('<b class="no-t">Blocked.</b> This machine cannot meet what the job asks for.', `<b class="no-t">BLOCKED</b> ${esc(bad.why)}`)
      : both('<b class="ok-t">Ready to start.</b> Not proven yet: only your own requests can show it matches the paid model.', `<b class="ok-t">${esc(r.verdict.name)}</b> · ${esc(r.verdict.why)}`) });
  return out;
}

const CELLS = $$('.n-cell').sort((a, b) => a.dataset.i - b.dataset.i), TAG = $('#tag'), RESTING = TAG.innerHTML, NODE = $('#node'), DRAWN = NODE.getAttribute('aria-label'), RECORDED = CELLS.map((c) => c.getAttribute('class'));
function light(r) {
  // The machine behind the panel shows the answer: its memory, filled as far as the plan fills it.
  const no = !!r?.blocks.length, usable = sim.machine?.usable, lit = r?.need ? Math.min(CELLS.length, Math.ceil((CELLS.length * r.need) / usable)) : 0;
  $('#rig').classList.toggle('no', no);
  NODE.setAttribute('aria-label', !r ? DRAWN : `${sim.machine.name}. ${no ? 'Refused' : r.need ? `${r.need} of ${usable} GB of memory filled` : `${usable} GB for models`}.`);
  CELLS.forEach((c, i) => c.setAttribute('class', r ? `n-cell${i < lit || no ? ' on' : ''}` : RECORDED[i]));
  TAG.innerHTML = !r ? RESTING : `<b>${esc(sim.machine.name)}</b><span>${no ? '<span class="no-t">Refused</span>' : r.need ? `${r.need} of ${usable} GB, worked out` : `${usable} GB for models`}</span>`;
}

async function work() {
  resetRail();
  const run = sim.run, el = $('#stage'), r = read(sim.machine.id, sim.goal.id), steps = results(r);
  const full = `onpar crew "${sim.goal.goal}"`;
  el.innerHTML = `<h2 class="sr" tabindex="-1">Your plan</h2><ul class="log">${steps.map((s) => `<li><b>${s.role[0].toUpperCase() + s.role.slice(1)}</b><div>${s.html}</div></li>`).join('')}</ul>
    <div class="end">${cmd(full, 'p')}${cmd(`uvx --from onpar ${full.replace(/^/, '')}`, 't')}<div class="acts"></div></div>`;
  focusHead(el, true);
  const lines = $$('.log li', el);
  light({ blocks: [] });
  // What each agent is asked is on the page before it answers.
  for (const [i, s] of steps.entries()) {
    const li = railItem(s.role);
    li.classList.add('on');
    await wait(850);
    if (run !== sim.run) return;
    lines[i].classList.add('in');
    li.classList.replace('on', s.bad ? 'stop' : 'done');
    if (s.role === 'scout' || s.bad) light(r);
    if (s.bad) { ROLES.slice(ROLES.indexOf(s.role) + 1).forEach((x) => railItem(x).classList.add('off')); break; }
    if (i < steps.length - 1 && (await send(i, s.pass, run)) === false) return;
    if (run !== sim.run) return;
  }
  const acts = $('.acts', el);
  acts.innerHTML = '<button type="button" data-a="goal">Another job</button><button type="button" data-a="machine">Another machine</button>';
  if (r.blocks.length) {
    const alt = sim.data.machines.filter((m) => m.usable > sim.machine.usable && !read(m.id, sim.goal.id).blocks.length).sort((a, b) => a.usable - b.usable)[0];
    if (alt) {
      acts.insertAdjacentHTML('afterbegin', `<button type="button" class="go">Try ${esc(alt.name)}</button>`);
      $('.go', acts).addEventListener('click', () => { sim.machine = alt; work(); });
    }
  }
  $('[data-a=goal]', acts).addEventListener('click', () => pickGoal(true));
  $('[data-a=machine]', acts).addEventListener('click', () => pickMachine(true));
  wireCopy(el);
  $('.end', el).classList.add('in');
  // Told to a screen reader once, at the end: the heading above took the focus at the start.
  $('#sim-said').textContent = r.blocks.length ? `Refused by the ${steps.at(-1).role}. ${$('.log li:last-child .p', el)?.textContent || ''}` : `Plan ready: ${r.name}. Not proven yet.`;
}

load('crew').then((d) => {
  sim.data = d;
  pickMachine(false);
  onWidth($('#rail'), () => { drawWires(); });
}).catch(() => { $('#stage').innerHTML = `<p>The demo data did not load. Run it for real:</p>${cmd('onpar crew "a support chat assistant for 40 people"')}`; wireCopy($('#stage')); });

/* --- the replay: the recorded session, typed at a human pace --- */
load('replay').then((d) => {
  const box = $('#replay'), pre = $('pre', box), deck = $('.deck', box), bar = $('input', deck), btn = $('.play', deck);
  // When each line appears, in ms. A typed line takes time per key; an agent takes a moment to think.
  let at = 500;
  const typed = (l) => /^(\$ |  › )/.exec(l)?.[1];
  const beats = d.lines.map((l) => {
    const from = at, head = typed(l);
    at += head ? 700 + (l.length - head.length) * 130 + 450 : /^  [✓⚠] /.test(l) ? 850 : l.trim() ? 55 : 30;
    return { l, from, head };
  });
  const total = at + 1200;
  const paint = (l) => esc(l).replace(/^( {2}[✓◐])/, '<span class="hot">$1</span>').replace(/^( {2}⚠)|(\bestimate\b|\(roofline estimate, not measured\)|^ {2}Not proven:)/g, (m) => `<span class="est">${m}</span>`)
    .replace(/(█+)/, '<span class="hot">$1</span>').replace(/^( {2}(?:What do you|What next|Your plan|Four agents).*)$/, '<span class="hd">$1</span>').replace(/^( {4}\d)( {2}.*?)( {2,}.*)?$/, (m, n, a, z = '') => `<span class="hot">${n}</span>${a}<span class="dim">${z}</span>`);
  const html = beats.map((b) => paint(b.l));
  let t = 0, last = 0, on = false, shown = '';
  function draw() {
    let out = '';
    for (const [i, b] of beats.entries()) {
      if (t < b.from) break;
      if (i) out += '\n';
      if (b.head) { const n = Math.max(0, Math.floor((t - b.from - 700) / 130)), next = beats[i + 1]; const done = next && t >= next.from; out += `<span class="dim">${esc(b.head)}</span><span class="hot">${esc(b.l.slice(b.head.length).slice(0, n))}</span>${done ? '' : '<i class="cur"></i>'}`; } else out += html[i];
    }
    if (out !== shown) { pre.innerHTML = shown = out; pre.scrollTop = pre.scrollHeight; }
    bar.value = (1000 * t) / total; bar.style.setProperty('--at', `${(100 * t) / total}%`);
    bar.setAttribute('aria-valuetext', `${Math.round(t / 1000)} of ${Math.round(total / 1000)} seconds`);
  }
  const tick = (now) => { if (!on) return; t = Math.min(total, t + Math.min(100, now - last)); last = now; draw(); if (t >= total) play(false); else requestAnimationFrame(tick); };
  function play(go) {
    if (go && t >= total) t = 0;
    if (go && !on) { last = performance.now(); requestAnimationFrame(tick); }
    on = go; deck.classList.toggle('playing', go); btn.setAttribute('aria-label', go ? 'Pause the recording' : 'Play the recording');
  }
  btn.addEventListener('click', () => play(!on));
  bar.addEventListener('input', () => { play(false); t = (bar.value / 1000) * total; draw(); });
  deck.hidden = false;
  if (calm()) { t = total; draw(); pre.scrollTop = 0; } else { draw(); once(box, () => { if (!calm()) play(true); }); }
  document.addEventListener('onpar-calm', () => { if (calm()) play(false); });
  // It waits when it is out of sight.
  let held = false;
  new IntersectionObserver(([e]) => { if (!e.isIntersecting && on) { play(false); held = true; } else if (e.isIntersecting && held) { held = false; play(true); } }).observe(box);
}).catch(() => { $('#replay pre').textContent = 'The recording did not load.'; });

/* --- what you get: each tile walks its own series of figures --- */
$$('.bento [data-steps]').forEach((el, k) => {
  if (still.matches) return;
  const steps = JSON.parse(el.dataset.steps), tile = el.closest('.tile'), big = $('b', el), say = $('span', el);
  const show = {
    'b-mem': ([n, w, c, o]) => {
      const top = +el.dataset.top, sum = w + c + o, usable = +el.dataset.usable;
      [w, c, o].forEach((v, i) => { $$('.b-bar i', el)[i].style.width = `${(100 * v) / top}%`; });
      el.classList.toggle('no', sum > usable); big.textContent = `${n} at once`;
      say.textContent = sum > usable ? `refused, needs ${sum.toFixed(1)} GB` : `${sum.toFixed(1)} of ${usable} GB`;
    },
    'b-proof': ([n, low]) => { $('i', el).style.left = `${low}%`; el.classList.toggle('yes', low >= +el.dataset.bar); big.textContent = `${n} of ${n} right`; say.textContent = `at least ${low}%`; },
    'b-dial': (v, i) => { $$('.d', el).forEach((d, j) => d.classList.toggle('on', j < i)); $('.n', el).style.transform = `rotate(${v * 1.8 - 90}deg)`; big.textContent = `${v}%`; },
  }[el.className];
  let i = 0;
  setInterval(() => { if (document.hidden || calm() || tile.closest('.asleep')) return; show(steps[i], i); i = (i + 1) % steps.length; }, 1700 + k * 230);
  show(steps[0], 0);
});
$$('.bento .b-dial').forEach((el) => { if (still.matches) $('.n', el).style.transform = 'rotate(-45deg)'; });

/* --- the loop --- */
{
  const sect = $('#loop'), track = $('#track'), svg = $('.path', track), items = $$('.stops>li', track), nodes = items.map((li) => $('.node', li)), last = nodes.length - 1;
  const roomy = matchMedia('(min-width: 1081px) and (min-height: 780px)');
  let at = -1, geo = null, timer = 0, pinned = false;
  const mark = (share) => { const l = $('.lit', svg); if (l) l.style.strokeDashoffset = 100 - 100 * share; };
  function layout(w) {
    const wide = w > 820, n = nodes.length, H = pinned ? 312 : 344, TOP = pinned ? 28 : 34;
    // The open model's path settles until it runs level with the paid one.
    const gap = nodes[0].offsetHeight + 8; // the disc and its label, so no step covers the next
    const f = wide
      ? (s) => [60 + s * (w - 120), (pinned ? 152 : 172) + 58 * Math.exp(-2.1 * s) * Math.cos(s * Math.PI * (n - 1))]
      : (s) => [w * 0.45 + w * 0.24 * Math.exp(-2.1 * s) * Math.cos(s * Math.PI * (n - 1)), 48 + s * (n - 1) * gap];
    let d = '';
    for (let i = 0; i <= 160; i++) { const [x, y] = f(i / 160); d += `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`; }
    const h = wide ? H : 48 + (n - 1) * gap + 90;
    const [ex, ey] = f(1), [sx, sy] = f(0);
    svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
    svg.style.height = `${h}px`;
    svg.innerHTML = `<path class="paid" d="${wide ? `M60 ${TOP}H${w - 60}` : `M${w - 26} 20V${h - 60}`}"/>
      ${wide ? `<text x="60" y="${TOP - 11}">your paid model</text><path class="back" d="M${ex} ${ey + 88}V${H - 10}H${sx}V${sy + 94}"/>` : ''}
      <path class="open" d="${d}"/><path class="lit" pathLength="100" stroke-dasharray="100 100" stroke-dashoffset="100" d="${d}"/>`;
    nodes.forEach((b, i) => { const [x, y] = f(i / (n - 1)); b.style.left = `${x}px`; b.style.top = `${y}px`; });
    $('.stops', track).style.paddingTop = `${h + (wide ? (pinned ? 26 : 44) : 10)}px`;
    geo = n;
    if (at >= 0) mark(at / last);
  }
  function open(i) {
    if (i === at) return;
    at = i;
    items.forEach((li, k) => li.classList.toggle('open-stop', k === i));
    nodes.forEach((b, k) => b.setAttribute('aria-expanded', String(k === i)));
    if (geo && !pinned) mark(i / last);
  }
  // How far the pinned section has to travel, and where a step sits on that way.
  const travel = () => sect.offsetHeight - innerHeight;
  const seat = (i) => sect.offsetTop + ((i + 0.02) / (last + 0.5)) * travel();
  function walk() {
    if (!pinned) return;
    const p = Math.max(0, Math.min(1, (scrollY - sect.offsetTop) / travel())) * (last + 0.5);
    open(Math.min(last, Math.round(p)));
    mark(Math.min(1, p / last));
  }
  function go(i, smooth = true) {
    clearInterval(timer);
    if (pinned) scrollTo({ top: seat(i), behavior: smooth ? 'smooth' : 'instant' }); else open(i);
  }
  nodes.forEach((b, i) => {
    b.addEventListener('click', () => {
      go(i);
      // On a phone the panel sits below the whole path; bring it up.
      if (innerWidth <= 820) $('.panel', items[i]).scrollIntoView({ behavior: still.matches ? 'auto' : 'smooth', block: 'center' });
    });
    b.addEventListener('keydown', (e) => {
      const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: last }[e.key];
      if (to === undefined || !nodes[to]) return;
      e.preventDefault(); nodes[to].focus({ preventScroll: true }); go(to, false);
    });
  });
  // Hold the tallest panel's height, so stepping through never moves the page.
  function hold() {
    const st = $('.stops', track); st.style.minHeight = '';
    if (pinned) return;
    let max = 0;
    items.forEach((_, k) => { items.forEach((li, j) => li.classList.toggle('open-stop', j === k)); max = Math.max(max, st.offsetHeight); });
    items.forEach((li, j) => li.classList.toggle('open-stop', j === at));
    st.style.minHeight = `${max}px`;
  }
  function arrange() {
    pinned = roomy.matches && !still.matches;
    sect.classList.toggle('pinned', pinned);
    layout(Math.round(track.clientWidth)); hold(); walk();
  }
  open(0);
  arrange();
  onWidth(track, arrange);
  [roomy, still].forEach((m) => m.addEventListener('change', arrange));
  let due = 0;
  addEventListener('scroll', () => { if (!due) due = requestAnimationFrame(() => { due = 0; walk(); }); }, { passive: true });
  // A link to one step opens that step.
  const linked = () => { const i = items.findIndex((li) => `#${li.id}` === location.hash); if (i >= 0) { if (!pinned) track.scrollIntoView(); go(i, false); } };
  addEventListener('hashchange', linked);
  document.addEventListener('click', (e) => { const a = e.target.closest?.('a[href^="#stop-"]'); if (a && a.hash === location.hash) linked(); });
  linked();
  once(track, () => { if (pinned || calm() || at > 0) return; timer = setInterval(() => { if (pinned || at >= last) { clearInterval(timer); return; } open(at + 1); }, 2600); });
  track.addEventListener('pointerdown', () => clearInterval(timer));
  track.addEventListener('focusin', () => clearInterval(timer));
}

/* --- the memory explorer --- */
once($('#mem'), async () => {
  let d;
  try { d = await load('memory'); } catch { $('.tank').textContent = 'The sizing data did not load. Try: onpar fit'; return; }
  const [sm, sq] = [$('#m-machine'), $('#m-model')], [rc, rn] = [$('#m-ctx'), $('#m-conc')], tank = $('.tank');
  const opt = (x, on) => `<option value="${x.id}"${x.id === on ? ' selected' : ''}>${esc(x.name)}</option>`;
  sm.innerHTML = [...d.machines].sort((a, b) => a.name.localeCompare(b.name)).map((m) => opt(m, 'rtx-5090')).join('');
  sq.innerHTML = [...d.models].sort((a, b) => a.name.localeCompare(b.name)).map((m) => opt(m, 'gpt-oss-20b')).join('');
  let quant = null, W = 0, seen = false;
  const PLAIN = { fp16: 'Full', fp8: 'High', q8: 'High', q4: 'Light' }, ORDER = ['fp16', 'fp8', 'q8', 'q4'];
  const engineOf = (m, c, n) => (m.engine.length > 1 ? m.engine[c * d.concurrency.length + n] : m.engine[0]);
  // The one sum this page does: three of the solver's own numbers, checked in site_data.py.
  const need = (mod, e, q, c, n) => { const p = mod.parts[e]?.[q]; return p && { w: p[0], o: p[1], k: mod.kv[c][n], t: p[0] + p[1] + mod.kv[c][n] }; };
  const best = (mod, m, c, n) => { const e = engineOf(m, c, n); return Object.keys(mod.parts[e]).map((q) => need(mod, e, q, c, n)).some((x) => x.t <= m.usable); };
  const gb = (x) => (x >= 100 ? x.toFixed(0) : x.toFixed(1));
  function draw() {
    const m = d.machines.find((x) => x.id === sm.value), mod = d.models.find((x) => x.id === sq.value), c = +rc.value, n = +rn.value;
    const e = engineOf(m, c, n), can = Object.keys(mod.parts[e]), all = ORDER.filter((q) => Object.values(mod.parts).some((p) => p[q]));
    if (!can.includes(quant)) quant = can.filter((q) => need(mod, e, q, c, n).t <= m.usable).sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b))[0] || can.at(-1);
    $('#m-quant').innerHTML = all.map((q) => `<button type="button" data-q="${q}" aria-pressed="${q === quant}" ${can.includes(q) ? '' : `disabled title="${d.engines[e]} does not load ${q} for this model"`}>${both(PLAIN[q], q)}</button>`).join('');
    $$('#m-quant button').forEach((b) => b.addEventListener('click', () => { quant = b.dataset.q; draw(); $(`#m-quant [data-q=${quant}]`).focus(); }));
    const ctx = d.contexts[c], conc = d.concurrency[n];
    $('#o-ctx').innerHTML = both(`${words(ctx)} words`, `${ctx / 1024}k`);
    $('#o-conc').textContent = conc;
    rc.setAttribute('aria-valuetext', `${ctx} tokens`); rn.setAttribute('aria-valuetext', `${conc} at once`);
    const x = need(mod, e, quant, c, n), ok = x.t <= m.usable, long = ctx > mod.max;
    const next = ok ? null : [...d.machines].sort((a, b) => a.usable - b.usable).find((z) => best(mod, z, c, n));
    const max = Math.max(x.t, m.usable) * 1.02, s = (v) => (v / max) * W, lim = s(m.usable), y = 96, h = 74;
    if (!seen) { tank.innerHTML = '<p class="says" role="status"></p><p class="hint"></p><svg class="bar" role="img"><g class="static"></g><rect class="w"/><rect class="k"/><g class="cuts"></g><rect class="o"/><rect class="over"/><g class="marks"></g></svg>'; seen = true; W = tank.clientWidth; return draw(); }
    $('.says', tank).innerHTML = ok ? `<span class="ok-t">Fits.</span> ${gb(m.usable - x.t)} GB to spare.` : `<span class="no-t">Refused.</span> Needs ${gb(x.t)} GB.`;
    $('.hint', tank).innerHTML = (long ? `<span class="est">Longer than this model was built for (${mod.max / 1024}k).</span> ` : '')
      + (ok ? both('', `${d.engines[e]} at ${quant}: ${gb(x.w)} + ${gb(x.k)} + ${gb(x.o)} = ${gb(x.t)} of ${gb(m.usable)} GB.`)
        : `This machine has ${gb(m.usable)} GB for models. ${next ? `The smallest one here that would do: <b>${esc(next.name)}</b>.` : 'No machine in the catalogue would do.'}`);
    const svg = $('svg.bar', tank), set = (q, a) => Object.entries(a).forEach(([k, v]) => $(q, svg).setAttribute(k, v));
    svg.setAttribute('viewBox', `0 0 ${W} 250`);
    svg.setAttribute('aria-label', `${mod.name} on ${m.name}: weights ${gb(x.w)}, conversations ${gb(x.k)}, overhead ${gb(x.o)}, usable ${gb(m.usable)} gigabytes. ${ok ? 'Fits' : 'Refused'}.`);
    const a = s(x.w), b = s(x.w + x.k), z = s(x.t);
    set('.w', { x: 0, y, width: Math.max(0, a - 1.5), height: h, style: 'fill:var(--accent-text)' });
    set('.k', { x: a, y, width: Math.max(0, b - a - 1.5), height: h, style: 'fill:var(--accent-text);opacity:.55' });
    set('.o', { x: b, y, width: Math.max(0, z - b), height: h, style: 'fill:var(--ink2);opacity:.6' });
    set('.over', { x: ok ? z : lim, y, width: ok ? 0 : Math.max(0, z - lim), height: h, style: 'fill:var(--red)' });
    // One slice of conversation memory per request being answered.
    $('.cuts', svg).innerHTML = (b - a) / conc > 5 ? Array.from({ length: conc - 1 }, (_, i) => { const q = a + ((b - a) * (i + 1)) / conc; return `<path d="M${q} ${y}v${h}" style="stroke:var(--bg);stroke-width:1.5"/>`; }).join('') : '';
    $('.static', svg).innerHTML = `<use href="#i-${m.pic}" x="${Math.min(lim, W) - 78}" y="4" width="70" height="70"/><rect x="0" y="${y}" width="${lim}" height="${h}" style="fill:var(--surface)"/>`;
    const lab = [['Model', 'Weights', x.w, 0, 'accent-text', 1], ['Conversations', 'KV cache', x.k, a, 'accent-text', 0.55], ['Working room', 'Overhead', x.o, b, 'ink2', 0.6]];
    const col = Math.min(170, W / 3);
    const tech = root.dataset.mode === 'tech';
    $('.marks', svg).innerHTML = `<path d="M${lim} ${y - 14}V${y + h + 10}" style="stroke:var(--${ok ? 'ink' : 'red'});stroke-width:3;stroke-linecap:round"/>`
      + lab.map(([p, t, v, , color, o], i) => `<rect x="${i * col}" y="203" width="12" height="12" rx="3" style="fill:var(--${color});opacity:${o}"/><text x="${i * col + 20}" y="214">${tech ? t : p}</text><text class="v" x="${i * col + 20}" y="238">${gb(v)} GB</text>`).join('');
  }
  [sm, sq].forEach((el) => el.addEventListener('change', () => { if (el === sq) quant = null; draw(); }));
  [rc, rn].forEach((el) => el.addEventListener('input', draw));
  document.addEventListener('onpar-mode', draw);
  draw();
  onWidth(tank, (w) => { W = w; draw(); });
}, '600px');

/* --- the proof --- */
load('proof').then((d) => {
  const el = $('#chart');
  let shown = still.matches;
  el.innerHTML = '<svg></svg><p class="tell" aria-live="polite"></p>';
  const svg = $('svg', el), tell = $('.tell', el);
  const rest = () => { tell.innerHTML = both('Past the bar: proven.', `95% intervals for ${esc(d.candidate)} against ${esc(d.incumbent)}. A pass needs the low end at ${d.bar}% or more.`); };
  const say = (t) => {
    const how = t.proven ? '<b class="ok-t">Proven.</b>' : t.needs ? `<b>Not proven.</b> It needs ${t.needs} graded requests at this rate.` : '<b>Not proven.</b> More requests would not help at this rate.';
    tell.innerHTML = `<b>${esc(root.dataset.mode === 'tech' ? t.name : t.plain)}</b>: ${t.rate}% over ${t.n} ${t.n === 1 ? 'request' : 'requests'}, so between ${t.low}% and ${t.high}%. ${how}`;
  };
  function draw(w) {
    const wide = w > 620, left = wide ? 250 : 0, right = 26, rowH = wide ? 50 : 60, top = 56, H = top + d.tasks.length * rowH + 6;
    const X = (v) => left + ((v - 20) / 80) * (w - left - right), tech = root.dataset.mode === 'tech';
    svg.setAttribute('viewBox', `0 0 ${w} ${H}`); svg.setAttribute('height', H);
    svg.innerHTML = `<path d="M${X(100)} 40V${H}" style="stroke:var(--violet);stroke-width:3"/><path d="M${X(d.bar)} 40V${H}" style="stroke:var(--ink);stroke-width:2;stroke-dasharray:2 6;stroke-linecap:round"/>
      <rect x="${X(d.bar)}" y="40" width="${X(100) - X(d.bar)}" height="${H - 40}" style="fill:var(--accent-text);opacity:.1"/>
      <text class="ax" x="${w}" y="14" text-anchor="end" style="fill:var(--violet)">${tech ? esc(d.incumbent) : 'the paid model'}</text>
      <text class="ax" x="${X(d.bar) - 8}" y="32" text-anchor="end">${d.bar}% bar</text>`
      + d.tasks.map((t, i) => {
        const y = top + i * rowH + rowH / 2 + (wide ? 0 : 9), c = t.proven ? 'accent-text' : 'ink2', name = tech ? t.name : t.plain;
        return `<g class="row" tabindex="0" role="img" data-i="${i}" aria-label="${esc(name)}: ${t.rate}% over ${t.n}, interval ${t.low} to ${t.high}. ${t.proven ? 'Proven' : 'Not proven'}.">
          <rect class="hit" x="${wide ? -12 : -6}" y="${top + i * rowH + 1}" width="${w + (wide ? 12 : 6)}" height="${rowH - 2}" rx="10"/>
          <text x="0" y="${wide ? y + 5 : y - 14}" ${t.proven ? 'style="fill:var(--accent-text);font-weight:600"' : ''}>${esc(name.length > 34 ? `${name.slice(0, 33)}…` : name)}</text>
          <path class="iv" pathLength="1" d="M${X(t.low)} ${y}H${X(t.high)}" style="stroke:var(--${c});stroke-width:${t.proven ? 7 : 4};stroke-linecap:round;stroke-dasharray:1 1;stroke-dashoffset:${shown ? 0 : 1};transition:stroke-dashoffset 900ms ${i * 90}ms cubic-bezier(.2,.7,.2,1)"/>
          <circle cx="${X(t.rate)}" cy="${y}" r="${t.proven ? 9 : 7}" style="fill:var(--${t.proven ? c : 'bg'});stroke:var(--${c});stroke-width:3"/></g>`;
      }).join('');
    $$('.row', svg).forEach((g) => { const t = d.tasks[+g.dataset.i]; ['pointerenter', 'focus'].forEach((ev) => g.addEventListener(ev, () => say(t))); ['pointerleave', 'blur'].forEach((ev) => g.addEventListener(ev, rest)); });
  }
  let width = 0;
  onWidth(el, (w) => { width = w; draw(w); });
  document.addEventListener('onpar-mode', () => { rest(); if (width) draw(width); });
  rest();
  once(el, () => { shown = true; $$('.iv', svg).forEach((p) => { p.style.strokeDashoffset = 0; }); });
  const cells = $('#cells');
  cells.setAttribute('viewBox', '0 0 200 200');
  cells.innerHTML = Array.from({ length: 100 }, (_, i) => `<rect x="${(i % 10) * 20 + 2}" y="${Math.floor(i / 10) * 20 + 2}" width="16" height="16" rx="4.5" style="fill:var(--${i >= 100 - d.movable ? 'accent-text' : 'violet'})${i >= 100 - d.movable ? '' : ';opacity:.75'}"/>`).join('');
}).catch(() => {});

/* --- the evidence wall and its lightbox --- */
{
  const tiles = $$('#wall .shot'), box = $('#light'), more = $('#more');
  let filter = 'all', all = false, at = 0;
  const FIRST = matchMedia('(max-width: 560px)').matches ? 4 : 9; // one column on a phone
  const list = () => tiles.filter((t) => !t.hidden);
  function show() {
    let n = 0;
    tiles.forEach((t) => { const hit = filter === 'all' || t.dataset.group === filter; t.hidden = !hit || (filter === 'all' && !all && n >= FIRST); if (hit) n += 1; });
    more.hidden = filter !== 'all' || all;
    more.textContent = `Show all ${tiles.length}`;
  }
  $('.filters').hidden = false;
  $$('[data-filter]').forEach((b) => b.addEventListener('click', () => {
    // Tiles that stay glide to their new place; the browser does it from their names.
    tiles.forEach((t, i) => { t.style.viewTransitionName = `shot-${i}`; });
    change(() => { filter = b.dataset.filter; $$('[data-filter]').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); show(); });
    setTimeout(() => tiles.forEach((t) => { t.style.viewTransitionName = ''; }), 700);
  }));
  more.addEventListener('click', () => { const next = tiles[FIRST]; all = true; show(); $('button', next).focus({ preventScroll: true }); });
  show();

  const fill = (img, about) => { $('.big', box).replaceChildren(Object.assign(img.cloneNode(), { loading: 'eager' })); $('.about', box).innerHTML = about; };
  const go = (i) => { const l = list(); at = (i + l.length) % l.length; fill($('img', l[at]), `<b>${$('figcaption b', l[at]).innerHTML}</b>${$('.cap', l[at]).innerHTML}`); };
  tiles.forEach((t) => $('.zoom', t).addEventListener('click', () => { box.classList.remove('single'); $$('.prev,.next', box).forEach((b) => { b.hidden = false; }); go(list().indexOf(t)); box.showModal(); }));
  // The loop's pictures open alone, with the wall's caption for the same recording.
  $$('.panel .zoom').forEach((b) => b.addEventListener('click', () => {
    const img = $('img', b), same = tiles.find((t) => $('img', t).getAttribute('src') === img.getAttribute('src'));
    $$('.prev,.next', box).forEach((x) => { x.hidden = true; });
    fill(img, same ? `<b>${$('figcaption b', same).innerHTML}</b>${$('.cap', same).innerHTML}` : esc(img.alt));
    box.showModal();
  }));
  $$('[data-open]').forEach((b) => b.addEventListener('click', () => {
    const same = tiles.find((t) => $('img', t).getAttribute('src').endsWith(b.dataset.open));
    $$('.prev,.next', box).forEach((x) => { x.hidden = true; });
    fill($('img', same), `<b>${$('figcaption b', same).innerHTML}</b>${$('.cap', same).innerHTML}`);
    box.showModal();
  }));
  $('.x', box).addEventListener('click', () => box.close());
  $('.prev', box).addEventListener('click', () => go(at - 1));
  $('.next', box).addEventListener('click', () => go(at + 1));
  box.addEventListener('click', (e) => { if (e.target === box) box.close(); });
  box.addEventListener('keydown', (e) => { if ($('.next', box).hidden) return; if (e.key === 'ArrowRight') go(at + 1); if (e.key === 'ArrowLeft') go(at - 1); });
}

/* --- the small machines: one stop for the Tab key, then the arrows --- */
{
  const all = $$('.hw-small li');
  const at = (i) => { const to = all[(i + all.length) % all.length]; all.forEach((li) => { li.tabIndex = li === to ? 0 : -1; }); to.focus({ preventScroll: true }); to.scrollIntoView({ block: 'nearest' }); };
  all.forEach((li, i) => {
    li.addEventListener('click', () => at(i)); // a tap does not focus an item by itself in every browser
    li.addEventListener('keydown', (e) => { const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: all.length - 1 }[e.key]; if (to !== undefined) { e.preventDefault(); at(to); } });
  });
}

/* --- the palette --- */
{
  const box = $('#palette'), input = $('input', box), ul = $('#found'), btn = $('#find');
  const goTo = (h) => () => { location.href = h; };
  const items = [
    ...[['How it works', '#loop'], ['Start', '#start'], ['What you get', '#get'], ['Will it fit?', '#memory'], ['Proof', '#proof'], ['Evidence', '#evidence'], ['Machines and engines', '#hardware'], ['Status', '#limits'], ['Install', '#install']].map(([n, h]) => ({ n, k: 'Section', go: goTo(h) })),
    { n: 'Copy the install command', k: 'Command', go: async () => { try { await navigator.clipboard.writeText('pip install onpar'); } catch { location.hash = '#install'; } } },
    { n: 'Switch light and dark', k: 'Command', go: flipTheme },
    { n: 'Read it in plain words', k: 'Command', go: () => pickMode('plain') },
    { n: 'Read it in technical words', k: 'Command', go: () => pickMode('tech') },
    { n: 'Pause or resume motion', k: 'Command', go: () => $('#calm').click() },
    { n: 'Demos', k: 'Docs', go: goTo('demos/') },
    { n: 'Trust: every claim, checked', k: 'Docs', go: goTo('trust/') },
    { n: 'All lessons', k: 'Learn', go: goTo('learn/') },
    { n: 'Documentation', k: 'Docs', go: goTo('docs/') },
    { n: 'Reference', k: 'Docs', go: goTo('lab/') },
    { n: 'Is it ready?', k: 'Docs', go: goTo('docs/95-ga-readiness/') },
    { n: 'Source on GitHub', k: 'Docs', go: goTo('https://github.com/dshakes/onpar') },
  ];
  let hits = [], at = 0, asked = false;
  function draw() {
    const q = input.value.trim().toLowerCase().split(/\s+/);
    hits = items.filter((x) => q.every((w) => `${x.n} ${x.k} ${x.also || ''}`.toLowerCase().includes(w)));
    at = Math.max(0, Math.min(at, hits.length - 1));
    ul.innerHTML = hits.map((x, i) => `<li role="option" id="hit-${i}" aria-selected="${i === at}"><span>${esc(x.n)}</span><i>${x.k}</i></li>`).join('') || '<li class="none" role="option" aria-disabled="true" aria-selected="false">Nothing by that name</li>';
    if (hits.length) { input.setAttribute('aria-activedescendant', `hit-${at}`); ul.children[at].scrollIntoView({ block: 'nearest' }); } else input.removeAttribute('aria-activedescendant');
  }
  const run = (x) => { box.close(); x?.go(); };
  function open() {
    if ($('dialog[open]')) return;
    input.value = ''; at = 0; draw(); box.showModal(); input.focus();
    // The lessons' names come from the course itself, the first time they are needed.
    if (!asked) { asked = true; import('../learn/lessons.js').then((m) => { items.push(...m.default.map((l, i) => ({ n: `${i + 1}. ${l.title}`, k: 'Lesson', also: `${l.id} ${l.short}`, go: goTo(`learn/#${l.id}`) }))); draw(); }).catch(() => {}); }
  }
  btn.hidden = false;
  if (!/Mac|iPhone|iPad/.test(navigator.platform)) $('kbd', btn).textContent = 'Ctrl K';
  btn.addEventListener('click', open);
  addEventListener('keydown', (e) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); if (box.open) box.close(); else open(); } });
  input.addEventListener('input', () => { at = 0; draw(); });
  box.addEventListener('keydown', (e) => {
    const n = hits.length, to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: n - 1 }[e.key];
    if (e.key === 'Tab') e.preventDefault(); // one field: focus stays in it
    else if (e.key === 'Enter') { e.preventDefault(); run(hits[at]); } else if (to !== undefined && n) { e.preventDefault(); at = (to + n) % n; draw(); }
  });
  ul.addEventListener('click', (e) => { const li = e.target.closest('[id^=hit-]'); if (li) run(hits[+li.id.slice(4)]); });
  ul.addEventListener('pointermove', (e) => { const li = e.target.closest('[id^=hit-]'); if (li && +li.id.slice(4) !== at) { at = +li.id.slice(4); $$('li', ul).forEach((x, i) => x.setAttribute('aria-selected', String(i === at))); input.setAttribute('aria-activedescendant', li.id); } });
  box.addEventListener('click', (e) => { if (e.target === box) box.close(); });
}
