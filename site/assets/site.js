// The landing page's behaviour. No framework, no build step, no third-party request.
// Every result shown here is read from assets/data/*.json, which tools/site_data.py
// writes by running onpar's own code. Nothing below makes up a number.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const root = document.documentElement;
const still = matchMedia('(prefers-reduced-motion: reduce)');
const wait = (ms) => new Promise((r) => setTimeout(r, still.matches ? 0 : ms));
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const ill = (n) => `<svg class="ill" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const load = (n) => fetch(`assets/data/${n}.json`).then((r) => { if (!r.ok) throw new Error(`${n}.json: ${r.status}`); return r.json(); });
const both = (plain, tech) => `<span class="p">${plain}</span><span class="t">${tech}</span>`;
const store = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
// Draw in CSS pixels, so type in a chart is the same size at every width.
const onWidth = (el, fn) => { let w = 0; new ResizeObserver(() => { const n = Math.round(el.clientWidth); if (n && n !== w) { w = n; fn(n); } }).observe(el); };
const once = (el, fn, margin = '0px') => { const o = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { o.disconnect(); fn(); } }, { rootMargin: margin, threshold: margin === '0px' ? 0.35 : 0 }); o.observe(el); };

/* --- theme, reading mode, copy --- */
$('#theme').addEventListener('click', () => {
  const now = root.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
  root.dataset.theme = now === 'light' ? 'dark' : 'light';
  store('onpar-theme', root.dataset.theme);
});
function setMode(m) {
  root.dataset.mode = m;
  $$('[data-set-mode]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.setMode === m)));
  document.dispatchEvent(new Event('onpar-mode'));
}
setMode(root.dataset.mode === 'tech' ? 'tech' : 'plain');
$$('[data-set-mode]').forEach((b) => b.addEventListener('click', () => { setMode(b.dataset.setMode); store('onpar-mode', b.dataset.setMode); }));

const wireCopy = (el) => $$('.copy', el).forEach((b) => {
  b.hidden = false;
  b.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(b.dataset.c); b.textContent = 'Copied'; } catch { b.textContent = 'Select it'; }
    setTimeout(() => { b.textContent = 'Copy'; }, 1600);
  });
});
wireCopy(document);
const cmd = (c, cls = '') => `<div class="cmd ${cls}"><code>${esc(c)}</code><button class="copy" type="button" data-c="${esc(c)}" hidden>Copy</button></div>`;

/* --- the settling divider: a wave that is calmer at each section, level at the end --- */
$$('.level').forEach((el) => {
  const amp = +el.dataset.amp;
  el.innerHTML = '<svg preserveAspectRatio="none"><path style="stroke:var(--violet)"/><path style="stroke:var(--accent-text)"/></svg>';
  const [svg, top, low] = [$('svg', el), ...$$('path', el)];
  let w = 0, on = false, t = 0;
  const draw = () => {
    let d = '';
    for (let x = 0; x <= w; x += 6) {
      const s = x / w, y = 62 - amp * (1 - s * 0.45) * Math.sin(x / 34 - t) * (0.6 + 0.4 * Math.sin(x / 210 + t / 5));
      d += `${x ? 'L' : 'M'}${x} ${y.toFixed(1)}`;
    }
    low.setAttribute('d', d);
  };
  const tick = () => { if (!on) return; t += 0.022; draw(); requestAnimationFrame(tick); };
  onWidth(el, (n) => { w = n; svg.setAttribute('viewBox', `0 0 ${w} 96`); top.setAttribute('d', `M0 26H${w}`); draw(); });
  new IntersectionObserver(([e]) => { const go = e.isIntersecting && !still.matches; if (go && !on) { on = true; tick(); } else if (!go) on = false; }).observe(el);
});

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
  if (still.matches || !text) return;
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

const focusHead = (el, focus) => { if (focus) $('h3', el)?.focus({ preventScroll: true }); };

function resetRail() {
  sim.run += 1;
  $$('#rail li').forEach((li) => { li.className = ''; });
  $$('.packet').forEach((p) => p.remove());
  drawWires();
}

function pickMachine(focus) {
  resetRail();
  const el = $('#stage'), chips = sim.data.machines.filter((m) => m.chip);
  el.innerHTML = `<h3 tabindex="-1">Pick your machine</h3><div class="tiles">${chips.map((m) => {
    return `<button type="button" data-m="${m.id}">${ill(m.pic)}<span>${esc(m.name)}</span></button>`;
  }).join('')}</div><div class="others"><select aria-label="Another machine"><option value="">Another machine</option>${sim.data.machines.filter((m) => !m.chip).map((m) => `<option value="${m.id}">${esc(m.name)}</option>`).join('')}</select></div>`;
  const go = (id) => { sim.machine = sim.data.machines.find((m) => m.id === id); pickGoal(true); };
  $$('[data-m]', el).forEach((b) => b.addEventListener('click', () => go(b.dataset.m)));
  $('select', el).addEventListener('change', (e) => e.target.value && go(e.target.value));
  focusHead(el, focus);
}

function pickGoal(focus) {
  resetRail();
  const el = $('#stage');
  el.innerHTML = `<h3 tabindex="-1">What are you building?</h3><div class="tiles nine">${sim.data.goals.map((g) => `<button type="button" data-g="${g.id}">${ill(g.pic)}<span>${esc(g.label)}</span></button>`).join('')}</div>
    <div class="others"><span>${esc(sim.machine.name)}</span><button type="button" class="back">Change machine</button></div>`;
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
    html: both(`A ${esc(label)} job. About ${conc.value} requests at the same moment, up to ${words(ctx.value)} words each.`,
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

function scene(el, r, live) {
  // Requests in, memory filling on the chosen machine, tokens out.
  const w = el.clientWidth, mid = w / 2, bw = Math.min(260, w * 0.46), x = mid - bw / 2, usable = sim.machine.usable;
  const share = r.need ? Math.min(1, r.need / usable) : 0, no = r.blocks.length > 0, side = Math.min(72, w * 0.17);
  const y = 52 - side / 2, lane = (a, b, on) => `<path class="${on ? 'g-l a-flow' : 'l thin'}" ${on ? '' : 'stroke-dasharray="1 7"'} d="M${a} 52H${b}"/>`;
  el.innerHTML = `<svg class="s" viewBox="0 0 ${w} 132" role="img" aria-label="${no ? `Refused on ${esc(sim.machine.name)}` : `${r.need} of ${usable} GB used on ${esc(sim.machine.name)}`}">
    <use href="#i-batch" x="0" y="${y}" width="${side}" height="${side}"/>${lane(side + 8, mid - 58, live)}
    <use href="#i-${sim.machine.pic}" x="${mid - 46}" y="0" width="92" height="92"/>${lane(mid + 58, w - side - 8, live && !no)}
    <use href="#i-tokens" x="${w - side}" y="${y}" width="${side}" height="${side}" ${live && !no ? '' : 'opacity=".25"'}/>
    <rect x="${x}" y="100" width="${bw}" height="10" rx="5" style="fill:var(--raised)"/>
    <rect class="fillbar" x="${x}" y="100" width="${no ? bw : Math.max(6, bw * share)}" height="10" rx="5" style="fill:var(--${no ? 'red' : 'accent-text'})"/>
    <text x="${mid}" y="129" text-anchor="middle">${no ? 'refused' : r.need ? `<tspan class="v">${r.need}</tspan> of ${usable} GB` : `${usable} GB for models`}</text></svg>`;
  if (live && !still.matches) $('.fillbar', el).animate([{ width: '0px' }, { width: `${no ? bw : bw * share}px` }], { duration: 900, easing: 'cubic-bezier(.2,.7,.2,1)' });
}

async function work() {
  resetRail();
  const run = sim.run, el = $('#stage'), r = read(sim.machine.id, sim.goal.id), steps = results(r);
  const full = `onpar crew "${sim.goal.goal}"`;
  el.innerHTML = `<h3 class="sr" tabindex="-1">Your plan</h3><div class="scene"></div><ul class="log">${steps.map((s) => `<li><b>${s.role[0].toUpperCase() + s.role.slice(1)}</b><div>${s.html}</div></li>`).join('')}</ul>
    <div class="end">${cmd(full, 'p')}${cmd(`uvx --from onpar ${full.replace(/^/, '')}`, 't')}<div class="acts"></div></div>`;
  focusHead(el, true);
  const sc = $('.scene', el), lines = $$('.log li', el);
  scene(sc, { blocks: [] }, false);
  // What each agent is asked is on the page before it answers.
  for (const [i, s] of steps.entries()) {
    const li = railItem(s.role);
    li.classList.add('on');
    await wait(850);
    if (run !== sim.run) return;
    lines[i].classList.add('in');
    li.classList.replace('on', s.bad ? 'stop' : 'done');
    if (s.role === 'scout' || s.bad) scene(sc, r, true);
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
}

load('crew').then((d) => {
  sim.data = d;
  pickMachine(false);
  onWidth($('#rail'), () => { drawWires(); });
  onWidth($('#stage'), () => { const s = $('.scene'); if (s && sim.goal) scene(s, read(sim.machine.id, sim.goal.id).blocks.length ? read(sim.machine.id, sim.goal.id) : withNeed(), true); });
}).catch(() => { $('#stage').innerHTML = `<p>The demo data did not load. Run it for real:</p>${cmd('onpar crew "a support chat assistant for 40 people"')}`; wireCopy($('#stage')); });
function withNeed() { const r = read(sim.machine.id, sim.goal.id); results(r); return r; }

/* --- the loop --- */
{
  const track = $('#track'), svg = $('.path', track), items = $$('.stops>li', track), nodes = items.map((li) => $('.node', li));
  let at = -1, geo = null, timer = 0;
  const H = 344, TOP = 34, GAP = 96;
  function layout(w) {
    const wide = w > 820, n = nodes.length;
    // The logo, drawn as a journey: the wave settles until it runs level with the paid model.
    const f = wide
      ? (s) => [60 + s * (w - 120), 172 + 58 * Math.exp(-2.1 * s) * Math.cos(s * Math.PI * (n - 1))]
      : (s) => [w * 0.45 + w * 0.24 * Math.exp(-2.1 * s) * Math.cos(s * Math.PI * (n - 1)), 48 + s * (n - 1) * GAP];
    let d = '';
    for (let i = 0; i <= 160; i++) { const [x, y] = f(i / 160); d += `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`; }
    const h = wide ? H : 48 + (n - 1) * GAP + 90;
    const [ex, ey] = f(1), [sx, sy] = f(0);
    svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
    svg.style.height = `${h}px`;
    svg.innerHTML = `<path class="paid" d="${wide ? `M60 ${TOP}H${w - 60}` : `M${w - 26} 20V${h - 60}`}"/>
      ${wide ? `<text x="60" y="${TOP - 13}">the model you pay for</text><path class="back" d="M${ex} ${ey + 88}V${H - 14}H${sx}V${sy + 94}"/>` : ''}
      <path class="open" d="${d}"/><path class="lit" pathLength="100" stroke-dasharray="100 100" stroke-dashoffset="100" d="${d}"/>`;
    nodes.forEach((b, i) => { const [x, y] = f(i / (n - 1)); b.style.left = `${x}px`; b.style.top = `${y}px`; });
    $('.stops', track).style.paddingTop = `${h + (wide ? 44 : 10)}px`;
    geo = n;
    if (at >= 0) $('.lit', svg).style.strokeDashoffset = 100 - (100 * at) / (n - 1);
  }
  function open(i, user) {
    if (user) clearInterval(timer);
    at = i;
    items.forEach((li, k) => li.classList.toggle('open-stop', k === i));
    nodes.forEach((b, k) => b.setAttribute('aria-expanded', String(k === i)));
    if (geo) $('.lit', svg).style.strokeDashoffset = 100 - (100 * i) / (nodes.length - 1);
  }
  nodes.forEach((b, i) => {
    b.addEventListener('click', () => {
      open(i, true);
      // On a phone the panel sits below the whole path; bring it up.
      if (innerWidth <= 820) $('.panel', items[i]).scrollIntoView({ behavior: still.matches ? 'auto' : 'smooth', block: 'center' });
    });
    b.addEventListener('keydown', (e) => {
      const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: nodes.length - 1 }[e.key];
      if (to === undefined || !nodes[to]) return;
      e.preventDefault(); nodes[to].focus(); open(to, true);
    });
  });
  onWidth(track, layout);
  open(0);
  // Hold the tallest panel's height, so stepping through never moves the page.
  onWidth(track, () => {
    const st = $('.stops', track); st.style.minHeight = '';
    const cur = at; let max = 0;
    items.forEach((_, k) => { items.forEach((li, j) => li.classList.toggle('open-stop', j === k)); max = Math.max(max, st.offsetHeight); });
    items.forEach((li, j) => li.classList.toggle('open-stop', j === cur));
    st.style.minHeight = `${max}px`;
  });
  once(track, () => { if (still.matches || at > 0) return; timer = setInterval(() => { if (at >= nodes.length - 1) { clearInterval(timer); return; } open(at + 1); }, 2600); });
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
    if (!seen) { tank.innerHTML = '<p class="says"></p><p class="hint"></p><svg class="bar" role="img"><g class="static"></g><rect class="w"/><rect class="k"/><g class="cuts"></g><rect class="o"/><rect class="over"/><g class="marks"></g></svg>'; seen = true; W = tank.clientWidth; return draw(); }
    $('.says', tank).innerHTML = ok ? `<span class="ok-t">Fits.</span> ${gb(m.usable - x.t)} GB to spare.` : `<span class="no-t">Refused.</span> Needs ${gb(x.t)} GB.`;
    $('.hint', tank).innerHTML = (long ? `<span class="est">Longer than this model was built for (${mod.max / 1024}k).</span> ` : '')
      + (ok ? both('Checked before anything is downloaded.', `${d.engines[e]} at ${quant}: ${gb(x.w)} + ${gb(x.k)} + ${gb(x.o)} = ${gb(x.t)} of ${gb(m.usable)} GB.`)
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
  const rest = () => { tell.innerHTML = both('A task passes when its whole line is past the bar.', `95% intervals for ${esc(d.candidate)} against ${esc(d.incumbent)}. A pass needs the low end at ${d.bar}% or more.`); };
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
  const FIRST = 9;
  const list = () => tiles.filter((t) => !t.hidden);
  function show() {
    let n = 0;
    tiles.forEach((t) => { const hit = filter === 'all' || t.dataset.group === filter; t.hidden = !hit || (filter === 'all' && !all && n >= FIRST); if (hit) n += 1; });
    more.hidden = filter !== 'all' || all;
    more.textContent = `Show all ${tiles.length}`;
  }
  $('.filters').hidden = false;
  $$('[data-filter]').forEach((b) => b.addEventListener('click', () => { filter = b.dataset.filter; $$('[data-filter]').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); show(); }));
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
  $('.x', box).addEventListener('click', () => box.close());
  $('.prev', box).addEventListener('click', () => go(at - 1));
  $('.next', box).addEventListener('click', () => go(at + 1));
  box.addEventListener('click', (e) => { if (e.target === box) box.close(); });
  box.addEventListener('keydown', (e) => { if ($('.next', box).hidden) return; if (e.key === 'ArrowRight') go(at + 1); if (e.key === 'ArrowLeft') go(at - 1); });
}
