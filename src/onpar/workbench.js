/* The page behind `onpar ui`. One rule holds this file together: text from
   anywhere else (a model, a repo name, an engine's log, a receipt) is only ever
   put on screen as text. `h` is the one way an element is made, and it appends
   strings as text nodes. The server's policy refuses the other ways as well. */
'use strict';

const $ = id => document.getElementById(id);
const GB = 1024 ** 3;

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'click') el.addEventListener('click', v);
    else if (['class', 'open', 'value', 'max', 'disabled', 'aria-label', 'tabindex'].includes(k))
      el.setAttribute(k, v === true ? '' : v);
    else throw new Error(`attribute ${k} is not allowed`);
  }
  el.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== '').map(
    k => k instanceof Node ? k : String(k)));
  return el;
}
const put = (id, ...kids) => $(id).replaceChildren(...kids.flat().filter(Boolean));
const p = (text, cls) => h('p', {class: cls}, text);
const gb = bytes => (bytes / GB).toFixed(1) + ' GB';
const usd = n => '$' + Number(n).toLocaleString(undefined, {maximumFractionDigits: n < 100 ? 2 : 0});

/* A command the person could type instead of pressing the button. */
function cmd(text, label = 'In a terminal') {
  if (!text) return null;
  const code = h('code', {}, text);
  const copy = h('button', {class: 'quiet', 'aria-label': `Copy: ${label}`, click: async () => {
    try { await navigator.clipboard.writeText(text); copy.textContent = 'Copied'; }
    catch { getSelection().selectAllChildren(code); copy.textContent = 'Selected'; }
    setTimeout(() => { copy.textContent = 'Copy'; }, 1500);
  }}, 'Copy');
  return h('div', {}, h('div', {class: 'dim'}, label), h('div', {class: 'cmd'}, code, copy));
}

/* ── talking to the server ─────────────────────────────────────────────────
   The key arrives in the fragment, which browsers do not send. It is taken out
   of the address bar and kept in this variable, nowhere else. */
const key = new URLSearchParams(location.hash.slice(1)).get('token') || '';
history.replaceState(null, '', location.pathname);

async function call(path, body, signal) {
  const init = {cache: 'no-store', signal, headers: {Authorization: `Bearer ${key}`}};
  if (body !== undefined) {
    init.method = 'POST';
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  const r = await fetch(path, init);
  if (r.ok) return r;
  const j = await r.json().catch(() => ({}));
  throw Object.assign(new Error(j.error || `HTTP ${r.status}`), {info: j});
}
const get = async (path, q = {}) => (await call(`${path}?${new URLSearchParams(q)}`)).json();
const post = async (path, body = {}) => (await call(path, body)).json();

function complain(e) {
  const next = e?.info?.next_step;
  $('alert').textContent = e ? e.message + (next ? ` Next: ${next}` : '') : '';
  $('alert').hidden = !e;
}
/* Run something a button started: one at a time per button, errors on screen. */
const press = fn => async event => {
  event?.preventDefault?.();
  const button = event?.submitter || event?.currentTarget;
  const lock = button instanceof HTMLButtonElement ? button : null;
  complain(null);
  if (lock) lock.disabled = true;
  try { await fn(event); } catch (e) { if (e.name !== 'AbortError') complain(e); }
  finally { if (lock) lock.disabled = false; paint(); }
};

/* ── where we are ──────────────────────────────────────────────────────────── */
let screen = 'home';
let now = {state: 'stopped'};
const SETUP_ON = ['explore', 'download', 'deploy', 'cost'];
const LOAD = {home, explore, prove, optimize: suggest, use: snippets};

function go(name) {
  screen = name;
  for (const s of document.querySelectorAll('[data-screen]')) s.hidden = s.dataset.screen !== name;
  for (const b of document.querySelectorAll('[data-go]')) {
    if (b.dataset.go === name) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  }
  $('setup').hidden = !SETUP_ON.includes(name);
  $('main').scrollTop = 0;
  paint();
  return LOAD[name]?.().catch(complain);
}

const setup = () => Object.fromEntries(new FormData($('setup')));
function choose(body) {
  for (const [name, value] of Object.entries(body || {})) {
    const field = $('setup').elements[name];
    if (!field) continue;
    const v = value ?? '';
    if (field.tagName === 'SELECT' && ![...field.options].some(o => o.value === String(v)))
      field.append(new Option(String(v), String(v)));
    field.value = v;
  }
}

/* ── home ──────────────────────────────────────────────────────────────────── */
async function home() {
  const [d, s] = await Promise.all([get('/api/home'), get('/api/posture')]);
  $('machine').textContent = d.machine;
  put('next', stepCard(d.next));
  put('disk', d.on_disk.length ? h('div', {class: 'scroll'}, h('table', {},
    h('tr', {}, h('th', {}, 'Model'), h('th', {}, 'Precision'), h('th', {class: 'n'}, 'Size'), h('th', {}, '')),
    d.on_disk.map(m => h('tr', {}, h('td', {}, m.name), h('td', {}, m.quant),
      h('td', {class: 'n'}, gb(m.bytes)),
      h('td', {}, h('button', {class: 'quiet', click: () => { choose(m); go('deploy'); }}, 'Choose'))))))
    : p('No catalogue model has a complete copy here yet.', 'dim'));
  put('posture', h('div', {class: 'card'},
    p(`Answers only on ${s.bound_to}, and only to this window: every request needs a key made when onpar started. ` +
      `Refused so far: ${s.turned_away}. Telemetry: ${s.telemetry}.`),
    s.outbound.length ? h('div', {class: 'scroll'}, h('table', {},
      h('tr', {}, ['Time', 'Contacted', 'Why', 'By'].map(t => h('th', {}, t))),
      s.outbound.map(o => h('tr', {}, [o.at, o.host, o.why, o.by].map(t => h('td', {}, t))))))
      : p('Nothing outside this computer has been contacted since it opened.'),
    s.limits.map(t => p(t, 'dim'))));
}

/* ── steps: a plan the person starts one piece at a time ───────────────────── */
const VERB = {deploy: 'Start this', plan: 'Check it', measure: 'Measure', stop: 'Stop it'};
const DO = {deploy: b => deploy(b), plan: () => check(), measure: () => measure(), stop: () => stop()};

function stepBody(s) {
  return [h('b', {}, s.label), s.why ? p(s.why, 'dim') : null, cmd(s.command),
    h('p', {}, h('button', {class: s.action ? '' : 'quiet', click: press(async () => {
      choose(s.body);
      await go(s.screen);
      if (s.action) await DO[s.action](s.body);
    })}, VERB[s.action] || 'Open'))];
}
const stepCard = s => h('div', {class: 'card'}, stepBody(s));

/* The sentence goes to a fixed table on the server. What it does not recognise
   goes to the build conversation, which asks one question back. */
let buildState = '';
async function ask(text) {
  const crew = text.match(/^\s*crew\s*[:,]\s*(.+)$/i);
  if (crew) return crewTurn(crew[1]);
  const r = buildState ? {intent: null} : await get('/api/goal', {say: text});
  if (!r.intent) return buildTurn(text);
  showPlan(h('b', {}, r.goal), p(r.say),
    h('ol', {class: 'steps'}, r.steps.map(s => h('li', {}, stepBody(s)))));
}
function showPlan(...kids) {
  put('plan-body', ...kids);
  $('plan').hidden = false;
  $('main').scrollTop = 0;
}

async function buildTurn(text) {
  const r = await get('/api/build', {
    say: text, state: buildState,
    // The page and the hardware are the same machine, so asking is a wasted question.
    machine: buildState ? '' : 'detect',
  });
  buildState = r.done ? '' : r.state;
  showPlan(p(r.said, 'said'),
    r.evidence.length ? [h('div', {class: 'who'}, 'Understood'), r.evidence.map(e => p(e, 'dim'))].flat() : null,
    r.assuming.length ? [h('div', {class: 'who'}, 'Assuming'), r.assuming.map(a => p(a, 'dim'))].flat() : null,
    r.question ? h('p', {}, h('b', {}, r.question), ' Answer in the bar above.') : null);
}

/* The four roles' run, each value with what kind of value it is (ADR-0024). */
async function crewTurn(goal) {
  const r = await get('/api/crew', {goal});
  const show = v => Array.isArray(v) ? v.join(', ') || 'none'
    : typeof v === 'number' && !Number.isInteger(v) ? v.toFixed(1) : String(v ?? '');
  const last = [...r.events].reverse().find(e => e.type === 'verdict') || {};
  showPlan(h('b', {}, r.goal), h('div', {class: 'scroll'}, h('table', {},
    r.events.filter(e => ['fact', 'note', 'block'].includes(e.type)).map(e => h('tr', {},
      h('td', {class: 'dim'}, e.role), h('td', {}, e.type === 'block' ? `Blocked: ${e.name}` : e.name),
      h('td', {}, e.type === 'block' ? '' : show(e.value),
        e.kind && e.kind !== 'computed' ? h('span', {class: 'dim'}, ` [${e.kind}]`) : null,
        e.why ? h('div', {class: 'dim'}, e.why) : null))))),
    h('p', {}, h('b', {}, r.verdict)), p(last.why || ''),
    (last.value || []).map(c => cmd(c)));
}

/* ── explore ───────────────────────────────────────────────────────────────── */
let found = null;
async function explore() {
  const {context, concurrency} = setup();
  put('models', p('Sizing every model…', 'dim'));
  const [f, d] = await Promise.all([get('/api/fit', {context, concurrency}), get('/api/home')]);
  found = {...f, disk: new Map(d.on_disk.map(m => [m.model, m]))};
  drawModels();
}
function drawModels() {
  if (!found) return;
  const want = $('filter').value.trim().toLowerCase();
  const hit = (...parts) => parts.join(' ').toLowerCase().includes(want);
  const fits = found.feasible.filter(c => hit(c.model_id, c.name, c.license, c.quant));
  const not = found.rejected.filter(r => hit(r.id));
  const why = id => h('button', {class: 'quiet', click: press(() => explain(id))}, 'Why');
  put('models',
    p(`${found.feasible.length} of ${found.feasible.length + found.rejected.length} models fit at ` +
      `${found.context.toLocaleString()} tokens and ${found.concurrency} at once, on ${found.runtime.name}.`),
    fits.length ? h('div', {class: 'scroll'}, h('table', {},
      h('tr', {}, h('th', {}, 'Model'), h('th', {}, 'Precision'), h('th', {class: 'n'}, 'Memory'),
        h('th', {class: 'n'}, 'Speed, estimate'), h('th', {}, 'Licence'), h('th', {}, '')),
      fits.map(c => h('tr', {},
        h('td', {}, c.name, c.architecture_verified ? null : h('div', {class: 'dim'}, 'memory figure is an estimate'),
          found.disk.has(c.model_id) ? h('div', {class: 'good'}, `On disk at ${found.disk.get(c.model_id).quant}`) : null),
        h('td', {}, c.quant), h('td', {class: 'n'}, `${c.total_gb.toFixed(1)} GB`),
        h('td', {class: 'n'}, c.tokens_per_sec_estimate == null ? '?' : `~${Math.round(c.tokens_per_sec_estimate)} tok/s`,
          c.slow ? h('div', {class: 'warn'}, 'slow') : null),
        h('td', {}, c.license, c.license_clean_commercial ? null : h('div', {class: 'warn'}, 'read it first')),
        h('td', {}, why(c.model_id), h('button', {click: () => {
          choose({model: c.model_id, quant: found.disk.get(c.model_id)?.quant ?? '', engine: ''});
          go('deploy');
        }}, 'Choose'))))))
      : p(want ? 'No model that fits matches the filter.' : 'Nothing fits at these settings. Lower the context or the requests at once.'),
    not.length ? h('h2', {}, 'Does not fit') : null,
    not.length ? h('div', {class: 'scroll'}, h('table', {}, not.map(r => h('tr', {}, h('td', {}, r.id),
      h('td', {class: 'dim'}, r.reason), h('td', {}, why(r.id)))))) : null,
    p('Speed is a memory-bandwidth estimate, not a measurement. Measure a running model in Optimize.', 'dim'),
    cmd(`onpar fit --context ${found.context} --concurrency ${found.concurrency}`));
}
async function explain(model) {
  const {context, concurrency} = setup();
  const d = await get('/api/explain', {model, context, concurrency});
  $('why-title').textContent = d.refusal ? `${model} does not fit` : `Why ${model} fits`;
  put('why-body', d.refusal ? [p(d.refusal.reason), p(`Ways out: ${d.refusal.next_step}`)] : null,
    h('pre', {tabindex: '0'}, d.arithmetic), cmd(d.command));
  $('why').showModal();
}

/* ── download and deploy ───────────────────────────────────────────────────── */
async function check() { drawPreview(await post('/api/plan', setup())); }

function drawPreview(d, body) {
  const w = d.weights, need = w.to_fetch_bytes;
  const starter = (label, extra) => h('p', {}, h('button', {click: press(() => deploy({...(body || d.choice), ...extra}))}, label));
  put('preview', h('div', {class: 'card'},
    h('b', {}, `${d.name} at ${d.quant} on ${d.engine}`),
    h('table', {},
      h('tr', {}, h('td', {}, 'Comes from'), h('td', {}, `huggingface.co / ${w.repo}`)),
      h('tr', {}, h('td', {}, 'Size'), h('td', {}, w.total_bytes ? gb(w.total_bytes) : 'unknown')),
      h('tr', {}, h('td', {}, 'Free on disk'), h('td', {}, gb(w.free_bytes))),
      h('tr', {}, h('td', {}, 'Goes to'), h('td', {}, w.folder)),
      h('tr', {}, h('td', {}, 'Licence'), h('td', {}, d.license))),
    need === 0 ? [p('A complete copy is already here. Nothing to download.', 'good'), starter('Start it', {})]
      : need === null ? p('huggingface.co did not say how big this is, so it will not be started from here.', 'bad')
      : !w.fits_disk ? p('There is not enough free disk for this.', 'bad')
      : starter(`Download ${gb(need)} and start`, {accept_download: true}),
    cmd(d.command)));
}

async function deploy(body) {
  try {
    now = await post('/api/deploy', body);
    await go(now.phase === 'downloading' || body.accept_download ? 'download' : 'deploy');
  } catch (e) {
    if (!e.info?.preview) throw e;
    await go('download');
    drawPreview(e.info.preview, body);
    if (!e.info.confirm_download) throw e;
  } finally { tick(); }
}
async function stop() { now = await post('/api/stop'); tick(); }

/* ── what is running, painted on every tick ────────────────────────────────── */
const WORD = {stopped: '○ Nothing running', planning: '◌ Planning', downloading: '↓ Downloading',
  loading: '◌ Loading into memory', ready: '● Ready', stopping: '◌ Stopping', failed: '✕ Failed'};
const BUSY = ['planning', 'starting', 'stopping'];
let drawn = {};
/* Redraw only what changed, so a button under the cursor or focus stays put. */
function once(id, value, draw) {
  const sig = JSON.stringify(value);
  if (drawn[id] === sig) return;
  drawn[id] = sig;
  put(id, ...[draw()].flat());
}

function paint() {
  const phase = now.phase || now.state, up = now.state === 'ready';
  const trying = now.trial?.state === 'running', idle = ['stopped', 'failed'].includes(now.state);
  $('lamp').textContent = (WORD[phase] || phase) + (idle ? '' : `: ${now.name || ''}`);
  $('start').disabled = !idle || trying;
  $('stop').disabled = idle || now.state === 'stopping';
  $('cancel').hidden = now.state !== 'starting';
  $('measure').disabled = !up || now.measuring || trying;
  $('send').disabled = !up || now.measuring || trying || !!talking;
  $('halt').disabled = !talking;
  $('trial-buttons').hidden = now.trial?.state !== 'done';

  once('running', [phase, now.error, now.endpoint, now.command, now.ready_seconds], () => {
    const at = h('p', {class: phase === 'failed' ? 'bad' : up ? 'good' : ''}, WORD[phase] || phase);
    if (now.state === 'stopped') return [at, p('Choose a model above and press Start.', 'dim')];
    return h('div', {class: 'card'}, at, now.error ? p(now.error) : null,
      up ? cmd(now.endpoint, `Model address (ready in ${Math.round(now.ready_seconds)} s)`) : null,
      now.name ? p(`${now.name} at ${now.quant} on ${now.engine}: ${now.total_gb} GB of ${now.usable_gb} GB. ${now.engine_why}`, 'dim') : null,
      cmd(now.command), cmd(now.engine_command, 'What onpar ran'),
      now.gaps?.length || now.notes?.length ? h('details', {}, h('summary', {}, 'Notes and settings this engine cannot take'),
        [...now.notes, ...now.gaps].map(t => p(t, 'dim'))) : null);
  });
  $('log').hidden = !now.log?.length || now.state === 'stopped';
  $('log').textContent = (now.log || []).join('\n');

  const w = now.weights;
  once('progress', [phase, now.fetched_bytes], () => {
    if (phase === 'downloading') return [
      h('progress', {max: w.total_bytes, value: now.fetched_bytes, 'aria-label': 'Download'}),
      p(`${gb(now.fetched_bytes)} of ${gb(w.total_bytes)} on disk`)];
    return phase === 'loading' ? p('Everything is on disk. The engine is loading it.') : null;
  });

  once('measured', [now.measuring, now.measurement, now.measure_error, up], () => {
    if (now.measuring) return p('Timing five replies. This takes up to a minute; do not use the machine for anything heavy.');
    if (now.measure_error) return p(now.measure_error, 'bad');
    if (!now.measurement) return p(up ? 'Not measured yet. The speed shown so far is an estimate.' : 'Nothing is running. Start a model in Deploy first.', 'dim');
    return measured(now.measurement);
  });
  once('trial', now.trial, () => trial(now.trial));
}

function measured(m) {
  const est = m.roofline_tokens_per_sec, got = m.median_tokens_per_sec;
  const gap = est && got ? Math.round((got / est - 1) * 100) : null;
  return h('div', {class: 'card'},
    m.measured ? null : [p('Not usable as a measurement', 'bad'), m.refused.map(t => p(t))].flat(),
    h('div', {class: 'pair'},
      h('div', {}, 'Predicted', h('b', {}, est ? `~${est.toFixed(1)}` : '?'), 'tokens a second, estimate'),
      h('div', {}, m.measured ? 'Measured' : 'Seen, not a measurement', h('b', {}, got ? got.toFixed(1) : '?'), 'tokens a second, median of ' + m.samples.length),
      h('div', {}, 'Gap', h('b', {}, gap === null ? '?' : `${gap > 0 ? '+' : ''}${gap}%`), 'seen against predicted'),
      h('div', {}, 'First token', h('b', {}, `${m.ttft_ms} ms`), 'median')),
    m.caveats.map(t => p(t, 'warn')),
    h('details', {}, h('summary', {}, 'Full report'), h('pre', {tabindex: '0'}, m.text)),
    cmd(now.measure_command));
}

async function measure() { now = await post('/api/measure'); tick(); }

function trial(t) {
  if (!t) return null;
  const what = Object.entries(t.change).map(([k, v]) => `${k} ${v}`).join(', ') || 'the earlier settings';
  if (t.state === 'running') return p(`Restarting with ${what}, then measuring again…`);
  if (t.state === 'failed') return p(`${what} did not work: ${t.error}`, 'bad');
  const cell = m => h('td', {class: 'n'}, `${m.median_tokens_per_sec.toFixed(1)} tok/s`, m.measured ? null : h('div', {class: 'warn'}, 'not usable'));
  return h('div', {class: 'card'}, h('b', {}, `Tried ${what}`),
    h('table', {}, h('tr', {}, h('th', {}, ''), h('th', {class: 'n'}, 'Before'), h('th', {class: 'n'}, 'After')),
      h('tr', {}, h('td', {}, 'Speed, median of 5'), cell(t.before), cell(t.after)),
      h('tr', {}, h('td', {}, 'First token'), h('td', {class: 'n'}, `${t.before.ttft_ms} ms`), h('td', {class: 'n'}, `${t.after.ttft_ms} ms`))),
    p('Speed only. Whether answers got better or worse is a question for Prove.', 'dim'), cmd(t.command));
}

async function suggest() {
  if (now.state !== 'ready') return put('suggestions', p('Suggestions are about a running model. Start one in Deploy first.', 'dim'));
  const d = await get('/api/suggestions');
  const attempt = (s, more) => press(async () => {
    try { now = await post('/api/try', {change: s.change, ...more}); tick(); } catch (e) {
      if (!e.info?.confirm_download) throw e;
      put('trial', h('div', {class: 'card'}, p(e.message),
        h('button', {click: attempt(s, {accept_download: true})}, `Download ${gb(e.info.preview.weights.total_bytes)} and try`)));
    }
  });
  put('suggestions', d.suggestions.length ? d.suggestions.map(s => h('div', {class: 'card'},
    h('b', {}, s.action), h('span', {class: 'dim'}, ` ${s.impact} impact`),
    p(`Because: ${s.because}`), p(`Expect: ${s.expect}`, 'dim'), s.change ? cmd(s.command) : null,
    s.change ? h('p', {}, h('button', {click: attempt(s)}, `Try it: ${Object.entries(s.change).map(([k, v]) => `${k} ${v}`).join(', ')}`))
      : p('No restart setting tries this one.', 'dim'))) : p('Nothing to suggest for these settings.'),
    cmd(d.command));
}

/* ── the test bench. The conversation is this array and nothing else. ──────── */
let history_ = [], talking = null;
async function send(event) {
  event.preventDefault();
  const text = $('prompt').value.trim();
  if (!text || talking) return;
  complain(null);
  $('prompt').value = '';
  const reply = h('div', {class: 'said'}), note = p('Waiting for the first word…', 'dim');
  $('talk').append(h('div', {class: 'card'}, h('div', {class: 'who'}, 'You'), h('div', {class: 'said'}, text)),
    h('div', {class: 'card'}, h('div', {class: 'who'}, now.name || 'Model'), reply, note));
  const messages = [...history_, {role: 'user', content: text}];
  talking = new AbortController();
  paint();
  let ended = false;
  try {
    const r = await call('/api/chat', {messages}, talking.signal);
    const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
    for (let rest = ''; ;) {
      const {value, done} = await reader.read();
      if (done) break;
      const lines = (rest + value).split('\n');
      rest = lines.pop();
      for (const line of lines.filter(Boolean)) {
        const e = JSON.parse(line);
        if (e.text) { reply.textContent += e.text; note.textContent = ''; }
        if (e.error) throw new Error(e.error);
        if (e.done) {
          ended = true;
          note.textContent = e.note ? `Speed: ? (${e.note})`
            : `First token after ${e.ttft_ms} ms, then ${e.tokens_per_sec} tokens a second (${e.tokens} tokens, one reply)`;
        }
      }
    }
    if (!ended) note.textContent = 'The reply was cut off.';
  } catch (e) {
    note.textContent = e.name === 'AbortError' ? 'You stopped this reply.' : e.message;
  }
  if (reply.textContent) history_ = [...messages, {role: 'assistant', content: reply.textContent}];
  talking = null;
  tick();
}
async function snippets() {
  if (now.state !== 'ready') return put('snippets', p('Start a model in Deploy to get its address.', 'dim'));
  const m = JSON.stringify(now.served_model), quoted = s => `'${s.replaceAll("'", `'\\''`)}'`;
  const body = JSON.stringify({model: now.served_model, messages: [{role: 'user', content: 'Hello'}]});
  put('snippets',
    cmd(`curl ${now.endpoint}/chat/completions -H 'Content-Type: application/json' -d ${quoted(body)}`, 'curl'),
    cmd(`from openai import OpenAI\n\nclient = OpenAI(base_url="${now.endpoint}", api_key="unused")\n` +
      `reply = client.chat.completions.create(\n    model=${m},\n    messages=[{"role": "user", "content": "Hello"}],\n)\n` +
      'print(reply.choices[0].message.content)', 'Python, with the openai package'));
}

/* ── prove ─────────────────────────────────────────────────────────────────── */
async function prove() {
  const d = await get('/api/proof');
  put('receipts', d.receipts.length ? d.receipts.map((r, i) => h('details', {class: 'card', open: i === 0},
    h('summary', {}, `${r.candidate} against ${r.incumbent}, ${r.issued}`), h('pre', {tabindex: '0'}, r.text), cmd(r.command)))
    : [p(`No receipt found in ${d.looked_in}. Nothing on this machine says an open model is good enough yet.`),
      cmd(`onpar prove evalset.json --candidate-endpoint ${now.endpoint || '<endpoint>'} --out ${d.looked_in}/receipt.json`)]);
  const m = d.migration;
  put('migration', !m ? p('No migration has been started.') : m.error ? p(m.error, 'bad') : h('div', {class: 'card'},
    p(`To ${m.candidate}, since ${m.started}. Stage: ${m.stage}.`),
    h('div', {class: 'scroll'}, h('table', {}, m.runs.map(r => h('tr', {}, h('td', {}, r.when), h('td', {}, r.action),
      h('td', {class: 'n'}, `${r.items} items`), h('td', {}, r.reason)))))), cmd(d.migration_command));
}
async function gatewayHealth(event) {
  const d = await post('/api/gateway', Object.fromEntries(new FormData(event.target)));
  const x = d.health, ms = v => v == null ? '?' : `${v} ms`;
  put('health', h('div', {class: 'card'}, p(`Stage: ${d.stage}. Automatic rollback: ${d.auto_rollback ? 'on' : 'off'}.`),
    h('table', {}, h('tr', {}, ['', 'Requests', 'Errors', '95% faster than'].map(t => h('th', {}, t))),
      h('tr', {}, ['Open model', x.requests, x.errors, ms(x.candidate_p95_ms)].map(t => h('td', {}, t))),
      h('tr', {}, ['Current model', x.baseline_requests, x.baseline_errors, ms(x.baseline_p95_ms)].map(t => h('td', {}, t)))),
    cmd(d.command)));
}

/* ── cost ──────────────────────────────────────────────────────────────────── */
async function bill() {
  const q = {...setup(), ...Object.fromEntries(new FormData($('money')))};
  const [d, w] = await Promise.all([get('/api/cost', q),
    get('/api/where', {model: q.model, context: q.context, concurrency: q.concurrency})]);
  const row = (name, r) => h('tr', {}, h('td', {}, name, h('div', {class: 'dim'}, r.arithmetic),
    r.source ? h('div', {class: 'dim'}, `Price: ${r.source}`) : null, r.note ? h('div', {class: 'warn'}, r.note) : null),
    h('td', {class: 'n'}, usd(r.month_usd)), h('td', {class: 'n'}, usd(r.usd_per_mtok)));
  const spread = Math.max(1, ...w.placements.map(p => p.moe_batch_optimism || 1));
  put('bill', h('div', {class: 'scroll'}, h('table', {},
    h('tr', {}, h('th', {}, 'Estimate'), h('th', {class: 'n'}, 'A month'), h('th', {class: 'n'}, 'Per million')),
    row('What you pay now', d.closed), d.owned.missing ? null : row(d.owned.where, d.owned),
    d.rented.map(r => row(`Rent: ${r.where}`, r)))),
    d.owned.missing ? p(d.owned.missing, 'dim') : null,
    d.rented.length ? null : p('No rented hardware onpar has a price for can run this at these settings.'),
    p(d.basis, 'dim'), cmd(d.command),
    h('details', {}, h('summary', {}, 'Every kind of hardware, and what it can do'),
      h('div', {class: 'scroll'}, h('table', {},
        h('tr', {}, h('th', {}, 'Hardware'), h('th', {class: 'n'}, 'One request'), h('th', {class: 'n'}, 'All requests'), h('th', {class: 'n'}, '$ per million, kept busy')),
        w.placements.map(p => h('tr', {}, h('td', {}, p.name, p.reason ? h('div', {class: 'dim'}, p.reason) : null),
          h('td', {class: 'n'}, p.tokens_per_sec ? `~${p.tokens_per_sec} tok/s` : '–'),
          h('td', {class: 'n'}, p.aggregate_tokens_per_sec ? `~${p.aggregate_tokens_per_sec} tok/s` : '–'),
          h('td', {class: 'n'}, p.usd_per_mtok ? usd(p.usd_per_mtok) : '–'))))),
      spread > 1 ? p(`Mixture-of-experts: with several requests at once these speeds may be up to ${spread.toFixed(1)}x too high.`, 'warn') : null,
      cmd(d.where_command)));
}

/* ── the clock ─────────────────────────────────────────────────────────────── */
let timer = 0;
async function tick() {
  clearTimeout(timer);
  const before = now.state;
  try {
    now = await get('/api/status');
    paint();
    if (before !== now.state && !BUSY.includes(now.state) && ['home', 'optimize', 'use'].includes(screen))
      await LOAD[screen]();
  } catch (e) {
    complain(e instanceof TypeError ? new Error('onpar has stopped. Open it again to go on.') : e);
  }
  const busy = BUSY.includes(now.state) || now.measuring || now.trial?.state === 'running';
  clearTimeout(timer);
  timer = setTimeout(tick, busy ? 1000 : 5000);
}

async function boot() {
  $(key ? 'frame' : 'locked').hidden = false;
  if (!key) return;
  for (const b of document.querySelectorAll('[data-go]')) b.addEventListener('click', () => { complain(null); go(b.dataset.go); });
  $('ask').addEventListener('submit', press(async () => {
    const text = $('goal').value.trim();
    if (text) { $('goal').value = ''; await ask(text); }
  }));
  $('plan-close').addEventListener('click', () => { $('plan').hidden = true; buildState = ''; });
  $('setup').addEventListener('submit', e => e.preventDefault());
  $('setup').addEventListener('change', () => { put('preview'); if (screen === 'explore') explore().catch(complain); });
  $('filter').addEventListener('input', drawModels);
  $('check').addEventListener('click', press(check));
  $('start').addEventListener('click', press(() => deploy(setup())));
  for (const id of ['stop', 'cancel']) $(id).addEventListener('click', press(stop));
  $('measure').addEventListener('click', press(measure));
  $('keep').addEventListener('click', press(async () => { now = await post('/api/keep'); await suggest(); }));
  $('revert').addEventListener('click', press(async () => { now = await post('/api/revert'); tick(); }));
  $('bench').addEventListener('submit', send);
  $('halt').addEventListener('click', () => talking?.abort());
  $('clear').addEventListener('click', () => { history_ = []; put('talk'); });
  $('gateway').addEventListener('submit', press(gatewayHealth));
  $('money').addEventListener('submit', press(bill));
  document.addEventListener('keydown', e => {
    if (e.key === '/' && !e.target.closest('input,textarea,select')) { e.preventDefault(); $('goal').focus(); }
  });
  try {
    const c = await get('/api/catalog');
    $('setup').elements.model.append(...c.models.map(m => new Option(m.name, m.id)));
  } catch (e) { complain(e); }
  await tick();
  await go('home');
}
boot();
