// The course shell: routes, progress, controls, playback, the guide and the check.
import { D, load } from './data.js';
import { G, P, R, T, chips, clamp, glyph, h, machine, paint, range } from './kit.js';
import LESSONS from './lessons.js';
import A from './sims-a.js';
import B from './sims-b.js';
import C from './sims-c.js';

const SIMS = { ...A, ...B, ...C }, main = document.getElementById('main'), $ = (s, r = main) => r.querySelector(s);
const still = matchMedia('(prefers-reduced-motion: reduce)'), slim = matchMedia('(max-width: 760px)');
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const KEY = 'onpar-learn';
let saved = { done: {}, seen: {}, mode: 'plain' };
try { saved = { ...saved, ...JSON.parse(localStorage.getItem(KEY)) }; } catch {}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch {} };
const list = (o) => (typeof o === 'function' ? o() : o).map((v) => (Array.isArray(v) ? v : [v, v]));

let timer = 0, stopView = () => {};
const status = (id) => (saved.done[id] ? 'done' : saved.seen[id] ? 'seen' : 'new');
const statusWord = { done: 'completed', seen: 'started', new: 'not started' };

/* ── The course map ──────────────────────────────────────────────────── */
function mapSvg(N) {
  const cols = N ? 2 : 4, W = N ? 360 : 1120, gx = W / cols, gy = N ? 150 : 172, top = N ? 62 : 70, r = N ? 38 : 44;
  const at = LESSONS.map((_, i) => { const row = Math.floor(i / cols), c = i % cols; return [gx * ((row % 2 ? cols - 1 - c : c) + 0.5), top + row * gy]; });
  const seg = (i) => { const [a, b] = at[i], [c, d] = at[i + 1]; if (b === d) return `L${c} ${d}`; const k = (a > W / 2 ? 1 : -1) * (N ? 70 : 172); return `C${a + k} ${b} ${c + k} ${d} ${c} ${d}`; };
  const road = `M${at[0].join(' ')}${range(LESSONS.length - 1, seg).join('')}`, next = LESSONS.findIndex((l) => !saved.done[l.id]);
  return [`0 0 ${W} ${top + gy * (Math.ceil(LESSONS.length / cols) - 1) + 100}`, [
    P('road', road, 'road'),
    ...range(LESSONS.length - 1, (i) => saved.done[LESSONS[i].id] && P(`s${i}`, `M${at[i].join(' ')}${seg(i)}`, 'road done')),
    h('circle', { k: 'token', r: 5, c: 'traveller', style: `offset-path:path('${road}')` }),
    ...LESSONS.map((l, i) => {
      const st = status(l.id), [x, y] = at[i];
      return h('a', { k: l.id, href: `#${l.id}`, c: `stop ${st}${i === next ? ' next' : ''}`, 'aria-label': `${i + 1}. ${N ? l.short : l.title}, ${l.min} min, ${statusWord[st]}` }, [
        G('g', x, y, [
          i === next && h('circle', { k: 'halo', r: r + 7, c: 'halo' }), h('circle', { k: 'disc', r, c: 'disc' }),
          h('path', { k: 'ic', d: glyph[l.id], c: 'fn ic', transform: `scale(${N ? 1.25 : 1.45})` }),
          st === 'done' && h('circle', { k: 'okc', cx: r * 0.72, cy: -r * 0.72, r: 12, c: 'fa ring' }), st === 'done' && P('ok', `M${r * 0.72 - 5} ${-r * 0.72}l4 4 6-8`, 'fn tickd'),
          T(0, r + 24, `${i + 1}. ${N ? l.short : l.title} `, 'mid stopname'), T(0, r + 42, `${l.min} min`, 'mid small dim'),
        ]),
      ]);
    }),
  ]];
}
/** The hero: one card answering, drawn with the same parts as the lessons. */
const SAY = ['A', 'model', 'reads', 'its', 'whole', 'memory', 'for', 'every', 'word', '.'];
function heroSvg(t) {
  const out = t % 14, n = clamp(out - 1, 0, SAY.length), kinds = range(60, (i) => (i < 30 ? 'w' : i < 34 ? 'o' : i < 38 + n * 2 ? 'k' : ''));
  return [machine('h', 'nvidia', 20, 16, 480, 230, { name: 'A graphics card, answering', parts: [kinds], cols: 10, lit: out < 2 ? 16 : 4, laneCount: 9, on: out > 0 && n < SAY.length, hot: (i) => out > 0 && (i * 7 + t * 13) % 60 < 22 && i < 38 }),
    T(37, 288, 'the model', 'small', { k: 'a' }), R('ka', 20, 278, 11, 11, 'mw', 2), T(130, 288, 'its notes', 'small', { k: 'b' }), R('kb', 113, 278, 11, 11, 'mk', 2), T(225, 288, 'reading memory', 'small', { k: 'c' }), P('kc', 'M200 284h18', 'lane flow'),
    ...chips('s', 20, 306, 500, SAY.slice(0, n), (i) => (i === n - 1 ? 'acc' : 'read'))[0]];
}
function showMap() {
  const n = Object.keys(saved.done).length, next = LESSONS.find((l) => !saved.done[l.id]) ?? LESSONS[0], total = LESSONS.reduce((a, l) => a + l.min, 0);
  document.title = 'Learn how AI models run | onpar';
  main.className = 'map';
  main.innerHTML = `
    <section class="hero"><div>
      <h1>See how AI models really run</h1>
      <p class="lead">Sixteen machines you can operate. Fill a GPU until it refuses, watch words stream out of memory, move traffic and watch it roll back.</p>
      <div class="cta">
        <a class="btn primary" href="#${n ? next.id : 'model'}" data-mode="${n ? saved.mode : 'plain'}">${n ? `Continue: ${esc(next.title)}` : 'Start here, no tech background needed'}</a>
        <a class="btn" href="#memory" data-mode="tech">I’m technical, show me the memory maths</a>
      </div>
      <p class="meta">${LESSONS.length} lessons, about ${total} minutes. ${n ? `${n} done.` : 'Your progress stays in this browser.'}</p>
    </div><figure class="heroart"><svg viewBox="0 0 530 346" role="img" aria-label="Illustration: a graphics card reads the model from its memory once for each word it writes"></svg><figcaption class="badge illustration">Illustration</figcaption>${still.matches ? '' : '<button type="button" class="btn small" id="calm" aria-pressed="false">Pause motion</button>'}</figure></section>
    <section aria-labelledby="path"><h2 id="path">Your path</h2><div class="mapwrap"></div>
    <p class="jump"><span>Skip to:</span> <a href="#memory">Will it fit?</a><a href="#speed">Why is it slow?</a><a href="#engines">Sharing a GPU</a><a href="#proof">Can I trust it?</a><a href="#agents">What do the agents do?</a><a href="#training">Should I train one?</a>${n ? '<button type="button" id="again">Clear my progress</button>' : ''}</p></section>`;
  const draw = () => { const [box, nodes] = mapSvg(slim.matches), s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); s.setAttribute('viewBox', box); s.setAttribute('role', 'group'); s.setAttribute('aria-label', `Course map, ${LESSONS.length} lessons in order`); paint(s, nodes); $('.mapwrap').replaceChildren(s); };
  draw(); slim.addEventListener('change', draw);
  let calm = false, t = still.matches ? 9 : 0; const art = $('.heroart svg'), tick = () => paint(art, heroSvg(t++));
  tick(); if (!still.matches) timer = setInterval(() => document.hidden || calm || tick(), 620);
  $('#calm')?.addEventListener('click', (e) => { calm = !calm; e.target.setAttribute('aria-pressed', calm); main.classList.toggle('calm', calm); });
  $('#again')?.addEventListener('click', () => { saved.done = {}; saved.seen = {}; save(); route(); });
  stopView = () => { slim.removeEventListener('change', draw); clearInterval(timer); };
}

/* ── A lesson ────────────────────────────────────────────────────────── */
const controlHtml = (c, i) => {
  if (c.type === 'buttons') return `<div class="ctl" data-i="${i}" role="group" aria-label="${esc(c.label)}"><span class="lab">${esc(c.label)}</span><div class="row">${c.opts.map((o) => `<button type="button" class="btn small" data-act="${esc(o)}">${esc(o)}</button>`).join('')}</div></div>`;
  if (c.type === 'select') return `<label class="ctl" data-i="${i}"><span class="lab">${esc(c.label)}</span><select>${list(c.opts).map(([, n], j) => `<option value="${j}">${esc(n)}</option>`).join('')}</select></label>`;
  if (c.type === 'range') return `<label class="ctl" data-i="${i}"><span class="lab">${esc(c.label)} <output></output></span><input type="range" aria-label="${esc(c.label)}" min="0" max="${c.values.length - 1}" step="1"></label>`;
  return `<fieldset class="ctl" data-i="${i}"><legend class="lab">${esc(c.label)}</legend><div class="seg">${list(c.opts).map(([, n], j) => `<label><input type="radio" name="c${i}" value="${j}"><span>${esc(n)}</span></label>`).join('')}</div></fieldset>`;
};
const captureHtml = (c) => `<figure class="term"><figcaption><span>${esc(c.caption)}</span><time datetime="${c.date}">${c.date}</time></figcaption><pre tabindex="0" role="group" aria-label="Recorded output: ${esc(c.caption)}">${c.cmd ? `<span class="cmd">$ ${esc(c.cmd)}</span>${c.cmd_recorded ? '' : '<span class="note"># the recording holds the output; this is the command that prints it</span>'}\n` : ''}${esc(c.text)}</pre><a href="https://github.com/dshakes/onpar/blob/main/${c.file}">Excerpt, log prefixes trimmed. Read the whole recording</a></figure>`;

function showLesson(i) {
  const L = LESSONS[i], sim = SIMS[L.id], prev = LESSONS[i - 1], next = LESSONS[i + 1], caps = D.captures[L.id];
  let s = sim.init(), playing = false, checking = false;
  saved.seen[L.id] = 1; save();
  document.title = `${L.title} | Learn | onpar`;
  main.className = 'lesson';
  main.innerHTML = `
  <nav class="rail" aria-label="Lessons"><ol>${LESSONS.map((l, j) => `<li><a href="#${l.id}" class="${status(l.id)}"${j === i ? ' aria-current="page"' : ''}><i>${j + 1}</i><span>${esc(l.short)}</span><b class="vh">, ${statusWord[status(l.id)]}</b></a></li>`).join('')}</ol></nav>
  <article>
    <div class="head"><h1>${esc(L.title)}</h1><p class="meta">Lesson ${i + 1} of ${LESSONS.length}, ${L.min} minutes</p></div>
    <div class="stage">
      <figure class="sim"><span class="badge"></span><svg role="img"></svg><figcaption class="say" aria-live="polite"></figcaption>
        <div class="panel"><div class="transport"><button type="button" class="btn primary" id="play"></button><button type="button" class="btn" id="step">Step</button><button type="button" class="btn" id="reset">Reset</button></div>
        <div class="controls">${sim.controls.map(controlHtml).join('')}</div></div>
      </figure>
      <aside><fieldset class="seg mode"><legend class="vh">Explain this lesson</legend>${[['plain', 'In plain words'], ['tech', 'With the maths']].map(([v, n]) => `<label><input type="radio" name="mode" value="${v}"${saved.mode === v ? ' checked' : ''}><span>${n}</span></label>`).join('')}</fieldset><div class="text"></div><p class="vh" id="told" role="status"></p>
        ${L.way ? `<div class="way"><strong>${esc(L.way[0])} to get it wrong</strong><p>${esc(L.way[1])}</p><button type="button" class="btn small" id="way">Show me the mistake</button></div>` : ''}
        <section class="guide" aria-labelledby="gh"><h2 id="gh"><svg viewBox="-20 -20 40 40" width="30" height="30" aria-hidden="true"><path d="${glyph.agents}" class="fn sa"/></svg>Ask why</h2>
          ${L.asks.map(([q, a], j) => `<div class="ask"><button type="button" aria-expanded="false" aria-controls="an${j}" data-ask="${j}">${esc(q)}</button><p id="an${j}" hidden>${esc(a)}</p></div>`).join('')}
          <p class="honest">Guided, not a chatbot: these answers were written in advance.</p></section>
      </aside>
    </div>
    <section class="check" aria-labelledby="ck"><h2 id="ck">Your turn</h2><p class="q">${esc(L.check.q)}</p><button type="button" class="btn primary" id="try">Set it up</button><p class="fb" role="status"></p></section>
    <section class="yours" aria-labelledby="om"><h2 id="om">On your machine</h2><div class="terms">${caps ? caps.map(captureHtml).join('') : `<figure class="term"><figcaption><span>Try it: this lesson has no recorded terminal session</span></figcaption><pre tabindex="0" role="group" aria-label="The command to try"><span class="cmd">$ onpar crew "${esc(D.crew[0].goal)}"</span># the simulation above replays what this computes for the machine named,\n# worked out when this page’s data was built (onpar ${D.meta.version}, ${D.meta.generated})</pre></figure>`}</div></section>
    <nav class="pager" aria-label="Previous and next">${prev ? `<a class="btn" href="#${prev.id}">Back: ${esc(prev.title)}</a>` : '<a class="btn" href="#">Course map</a>'}${next ? `<a class="btn primary" href="#${next.id}">Next: ${esc(next.title)}</a>` : '<a class="btn primary" href="#">Finish: back to the map</a>'}</nav>
  </article>`;
  const svg = $('.sim svg'), sayEl = $('.say'), badge = $('.badge'), fb = $('.fb');
  const shown = (c) => !c.show || c.show(s), ended = () => !sim.loop && !!sim.end?.(s);

  function render() {
    const N = slim.matches, [w, hh] = N ? [360, sim.sizeN(s)] : [780, sim.size];
    svg.setAttribute('viewBox', `0 0 ${w} ${hh}`);
    paint(svg, sim.draw(s, N));
    const words = sim.say(s), [kind, text] = sim.badge(s);
    if (sayEl.textContent !== words) sayEl.textContent = words;
    svg.setAttribute('aria-label', words);
    badge.className = `badge ${kind}`; badge.textContent = text;
    for (const el of main.querySelectorAll('.ctl')) {
      const c = sim.controls[el.dataset.i];
      el.hidden = !shown(c);
      if (c.type === 'range') { const at = c.values.indexOf(s[c.k]), text = c.fmt(s[c.k]); $('input', el).value = at; $('input', el).setAttribute('aria-valuetext', text); $('output', el).textContent = text; } else if (c.type !== 'buttons') {
        const at = list(c.opts).findIndex(([v]) => v === s[c.k]);
        if (c.type === 'select') $('select', el).value = at; else $(`input[value="${at}"]`, el).checked = true;
      }
    }
    $('#play').textContent = playing ? 'Pause' : !still.matches ? 'Play' : sim.loop ? 'Next' : 'Skip to end';
    $('#step').setAttribute('aria-disabled', ended()); // not `disabled`: that would drop keyboard focus
  }
  // Screen readers hear each state when stepping, and only the last one when playing.
  // Reduced motion never runs a clock: Play goes straight to the end, or one step on where there is none.
  function play(on) {
    if (on && still.matches) {
      if (ended()) s = again();
      let n = sim.loop || !sim.end ? 1 : 500; while (n-- && !sim.end?.(s)) sim.step(s);
      on = false;
    }
    clearTimeout(timer); playing = on; sayEl.setAttribute('aria-live', on ? 'off' : 'polite');
    if (on) { if (ended()) s = again(); beat(); }
    render();
  }
  /** Play at the end starts over with the reader's own settings, or just their view if those are the end. */
  function again() {
    const mine = Object.fromEntries(sim.controls.filter((c) => c.k && c.k !== 'stage').map((c) => [c.k, s[c.k]])), n = Object.assign(sim.init(), mine);
    return sim.end(n) ? Object.assign(sim.init(), 'view' in s && { view: s.view }) : n;
  }
  function beat() {
    timer = setTimeout(() => {
      if (!document.hidden) sim.step(s);
      if (!sim.loop && sim.end?.(s)) return play(false);
      render(); beat();
    }, sim.pace?.(s) ?? sim.ms);
  }
  function put(set) {
    const { send, play: go, ...rest } = set, act = sim.controls.find((c) => c.type === 'buttons')?.act;
    s = Object.assign(sim.init(), rest);
    for (const who of send ?? '') act(s, who);
    play(!!go);
  }
  function judge() {
    if (!checking) return;
    const z = sim.z?.(s), ok = L.check.test(s, z, D);
    fb.className = `fb ${ok ? 'yes' : 'no'}`; fb.textContent = ok ? L.check.ok : L.check.hint(s, z, D);
    if (ok) { checking = false; saved.done[L.id] = 1; save(); $(`.rail a[href="#${L.id}"]`).className = 'done'; $('#try').textContent = 'Do it again'; }
  }
  const touched = (k, go) => { play(!!go); judge(); };
  $('.controls').addEventListener('input', (e) => {
    const c = sim.controls[e.target.closest('.ctl').dataset.i], j = +e.target.value;
    s[c.k] = c.type === 'range' ? c.values[j] : list(c.opts)[j][0];
    sim.change?.(s, c.k);
    // A new prompt or machine replays by itself; reduced motion leaves that to the reader.
    touched(c.k, !checking && 't' in s && !still.matches && sim.replay !== false && c.type !== 'range');
  });
  $('.controls').addEventListener('click', (e) => { const b = e.target.closest('[data-act]'); if (b) touched('', sim.controls[b.closest('.ctl').dataset.i].act(s, b.dataset.act) === 'play'); });
  $('#play').onclick = () => play(!playing);
  $('#step').onclick = () => { if (ended()) return; play(false); sim.step(s); render(); };
  $('#reset').onclick = () => { s = sim.init(); play(false); };
  $('#way')?.addEventListener('click', () => put(L.way[2]));
  $('#try').onclick = () => { put(L.check.start); checking = true; fb.className = 'fb'; fb.textContent = 'Ready. Use the controls on the simulation.'; svg.closest('figure').scrollIntoView({ block: 'nearest', behavior: still.matches ? 'auto' : 'smooth' }); };
  $('.guide').addEventListener('click', (e) => {
    const b = e.target.closest('[data-ask]'); if (!b) return;
    const open = b.getAttribute('aria-expanded') === 'true';
    for (const o of main.querySelectorAll('[data-ask]')) { o.setAttribute('aria-expanded', 'false'); $(`#an${o.dataset.ask}`).hidden = true; }
    if (!open) { b.setAttribute('aria-expanded', 'true'); $(`#an${b.dataset.ask}`).hidden = false; checking = false; put(L.asks[b.dataset.ask][2]); }
  });
  const text = () => { $('.text').innerHTML = L[saved.mode === 'tech' ? 'tech' : 'plain']; };
  $('.mode').addEventListener('change', (e) => { saved.mode = e.target.value; save(); text(); $('#told').textContent = saved.mode === 'tech' ? 'The explanation below now has the maths.' : 'The explanation below is now in plain words.'; });
  text(); render(); slim.addEventListener('change', render);
  if (!still.matches) play(true);
  stopView = () => { clearTimeout(timer); slim.removeEventListener('change', render); };
  const cur = $('.rail [aria-current]'), ol = $('.rail ol'); ol.scrollLeft = cur.offsetLeft - ol.clientWidth / 2 + 30;
}

/* ── Wiring ──────────────────────────────────────────────────────────── */
let first = true;
function route() {
  stopView(); clearTimeout(timer); clearInterval(timer);
  const i = LESSONS.findIndex((l) => l.id === location.hash.slice(1));
  document.getElementById('maplink').toggleAttribute('hidden', i < 0);
  if (i < 0) showMap(); else showLesson(i);
  if (!first) { scrollTo(0, 0); main.focus({ preventScroll: true }); }
  first = false;
}
document.addEventListener('click', (e) => {
  const m = e.target.closest?.('[data-mode]'); if (m) { saved.mode = m.dataset.mode; save(); }
  if (e.target.closest?.('[data-skip]')) { e.preventDefault(); main.focus(); }
});
addEventListener('hashchange', route);
try { await load(); if (saved.mode !== 'tech') saved.mode = 'plain'; route(); } catch (e) {
  main.innerHTML = `<p class="nojs">The lesson data did not load (${esc(e.message)}). The written version is in the <a href="../docs/">docs</a>.</p>`;
}
