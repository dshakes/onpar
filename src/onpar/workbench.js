/* The page behind `onpar ui`. One rule holds this file together: text from
   anywhere else (a model, a repo name, an engine's log, a receipt) is only ever
   put on screen as text. `h` is the one way an element is made, and it appends
   strings as text nodes. The server's policy refuses the other ways as well. */
'use strict';

const $ = id => document.getElementById(id);
const GB = 1024 ** 3;
const ALLOWED = ['class', 'open', 'value', 'max', 'disabled', 'aria-label', 'aria-hidden', 'tabindex',
  'type', 'scope', 'data-state', 'data-role'];

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'click') el.addEventListener('click', v);
    else if (ALLOWED.includes(k)) el.setAttribute(k, v === true ? '' : v);
    else throw new Error(`attribute ${k} is not allowed`);
  }
  el.append(...kids.flat(2).filter(k => k !== null && k !== undefined && k !== '' && k !== false).map(
    k => k instanceof Node ? k : String(k)));
  return el;
}
const put = (id, ...kids) => $(id).replaceChildren(...kids.flat(2).filter(Boolean));
const p = (text, cls) => h('p', {class: cls}, text);
const gb = bytes => (bytes / GB).toFixed(1) + ' GB';
const num = (n, digits = 1) => n == null ? '?' : Number(n).toFixed(digits);
const usd = n => '$' + Number(n).toLocaleString(undefined, {maximumFractionDigits: n < 100 ? 2 : 0});
/* onpar writes commands in its sentences between backticks. */
const ticks = text => String(text).split('`').map((t, i) => i % 2 ? h('code', {}, t) : t);
const prose = text => h('p', {}, ticks(text));

/* An icon is a copy of the one in the page, pointed at a named symbol. */
function icon(name, cls) {
  const svg = $('icon').content.firstElementChild.cloneNode(true);
  svg.firstElementChild.setAttribute('href', `#i-${name}`);
  if (cls) svg.classList.add(cls);
  return svg;
}
const spinner = () => icon('run', 'spin');
const button = (text, click, cls) => h('button', {type: 'button', class: cls, click}, text);

/* A command the person could type instead of pressing the button. One press away, and
   always open where the command is the point. */
function cmd(text, label = 'Same thing in a terminal', pinned = false) {
  if (!text) return null;
  // A flag never breaks across lines; what is copied is the plain text.
  const code = h('code', {}, text.split(/(\s+)/).map(t => /^-[\w-]{1,24}$/.test(t) ? h('span', {class: 'flag'}, t) : t));
  const copy = h('button', {type: 'button', class: 'quiet square', 'aria-label': `Copy: ${label}`, click: async () => {
    try { await navigator.clipboard.writeText(text); copy.replaceChildren(icon('check')); toast('done', 'Copied'); }
    catch { getSelection().selectAllChildren(code); toast('done', 'Selected. Press Cmd+C or Ctrl+C to copy'); }
    setTimeout(() => copy.replaceChildren(icon('copy')), 1500);
  }}, icon('copy'));
  return h('details', {class: pinned ? 'cmd pinned' : 'cmd', open: pinned}, h('summary', {}, label), h('div', {}, code, copy));
}
/* The agents' own figures and reasons, under what each one said in plain words. The button
   beside the plan shows them. Nothing it does reaches another screen. */
function working(on) {
  document.documentElement.dataset.words = on ? 'technical' : 'plain';
  $('technical').setAttribute('aria-pressed', on);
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
  let r;
  try { r = await fetch(path, init); } catch (e) {
    if (e.name === 'AbortError') throw e;
    throw Object.assign(new Error('onpar has stopped answering.'), {info: {next_step: 'Close this window and open onpar again.'}});
  }
  if (r.ok) return r;
  const j = await r.json().catch(() => ({}));
  throw Object.assign(new Error(j.error || `onpar answered with an error (${r.status}).`), {info: r.status === 400 ? {next_step: 'Check what you typed or chose, then try again.', ...j} : j});
}
const get = async (path, q = {}) => (await call(`${path}?${new URLSearchParams(q)}`)).json();
const post = async (path, body = {}) => (await call(path, body)).json();

/* An answer that arrives as one JSON object a line. */
async function* lines(r) {
  const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
  for (let rest = ''; ;) {
    const {value, done} = await reader.read();
    if (done) return;
    const parts = (rest + value).split('\n');
    rest = parts.pop();
    for (const line of parts.filter(Boolean)) yield JSON.parse(line);
  }
}

function complain(e) {
  $('alert').hidden = !e;
  if (!e) return put('alert');
  // Without `info` it did not come from onpar: this page itself went wrong.
  const next = e.info ? e.info.next_step : 'Close this window and open onpar again. If it comes back, report it.';
  put('alert', icon('alert'), h('div', {class: 'stack'}, e.info ? h('b', {}, prose(sentence(e.message))) : h('b', {}, 'This page hit a problem.'),
    e.info ? null : p(e.message, 'dim'), next ? prose(`What to do: ${next}`) : null));
}
// Names that are written in lower case stay that way.
const sentence = s => /^(onpar|vllm|mlx|sglang|llama\.cpp|huggingface\.co)\b/.test(s) ? s : s.charAt(0).toUpperCase() + s.slice(1);

/* Run something a button started: one at a time per button, errors on screen.
   Not `disabled`, which would drop keyboard focus. */
const press = fn => async event => {
  event?.preventDefault?.();
  const from = event?.submitter || event?.currentTarget;
  const lock = from instanceof HTMLButtonElement ? from : null;
  if (lock?.getAttribute('aria-busy')) return;
  complain(null);
  lock?.setAttribute('aria-busy', 'true');
  try { await fn(event); } catch (e) { if (e.name !== 'AbortError') complain(e); }
  finally { lock?.removeAttribute('aria-busy'); paint(); }
};

/* ── small pieces every screen uses ────────────────────────────────────────── */
/* What kind of number this is. It goes beside every figure. */
const KIND = {estimate: ['estimate', 'Estimate', 'est'], measured: ['check', 'Measured', 'good'],
  unusable: ['cross', 'Not a measurement', 'bad'], unknown: ['unknown', 'Unknown', 'plain'],
  rated: ['estimate', 'Rated, not measured', 'est'], once: ['wait', 'One reply', 'plain']};
const FIT = {fits: ['check', 'Fits', 'good'], change: ['change', 'Fits with a change', 'plain'],
  no: ['cross', 'Does not fit', 'bad']};
const tag = ([name, word, cls]) => h('span', {class: `tag ${cls}`}, icon(name), word);

const fig = (label, value, unit, kind, more) => h('div', {class: 'fig'}, h('span', {class: 'label'}, label),
  h('b', {class: /^[~?\d.,$]*$/.test(value) || String(value).length < 7 ? '' : 'words'}, value, unit ? [' ', h('small', {}, unit)] : null), kind ? tag(KIND[kind]) : null, more ? h('span', {class: 'dim'}, more) : null);
/* A token is about three quarters of a word, which is the unit a person can picture. */
const words = rate => Math.round(rate * 0.75);
const speedFig = rate => fig('Speed, one request', rate == null ? '?' : `~${Math.round(rate)}`, 'tokens/s', rate == null ? 'unknown' : 'estimate',
  rate == null ? null : `About ${words(rate)} words a second`);

const empty = (title, text, ...more) => h('div', {class: 'empty'}, icon('wait'),
  h('div', {}, h('div', {}, h('b', {}, title), text ? p(text) : null), more));
const note = (text, cls = '') => h('div', {class: `note ${cls}`}, icon('alert'), h('div', {}, [text].flat().map(t => t instanceof Node ? t : prose(t))));
const badNote = text => note(text, 'bad');
const skeleton = n => Array.from({length: n}, () => h('div', {class: 'skel', 'aria-hidden': 'true'}));
/* Only while there is nothing to show; a refresh keeps what is on screen. */
const loading = (id, n) => { if (!$(id).childElementCount) put(id, h('span', {class: 'sr'}, 'Loading'), skeleton(n)); };
const table = (heads, rows) => h('div', {class: 'table'}, h('table', {},
  heads ? h('thead', {}, h('tr', {}, heads.map(t => h('th', {scope: 'col', class: t.startsWith('#') ? 'n' : ''}, t.replace('#', ''))))) : null,
  h('tbody', {}, rows)));
function meter(share, cls) {
  const i = h('i', {class: cls});
  i.style.width = `${Math.max(0, Math.min(1, share)) * 100}%`;
  return h('div', {class: 'meter', 'aria-hidden': 'true'}, i);
}

/* Where the memory goes. The bar repeats the text below it, never replaces it. */
function memoryBar(m, small) {
  const parts = [['weights', 'Weights', m.weights_gb], ['context', 'Context memory', m.kv_gb], ['overhead', 'Overhead', m.overhead_gb]];
  const over = m.total_gb > m.usable_gb, free = m.usable_gb - m.total_gb;
  const track = h('div', {class: 'track', 'aria-hidden': 'true'}, parts.map(([cls, , size]) => {
    const i = h('i', {class: cls});
    i.style.width = `${size / Math.max(m.total_gb, m.usable_gb) * 100}%`;
    return i;
  }));
  if (over) {
    const limit = h('i', {class: 'limit'});
    limit.style.width = `${m.usable_gb / m.total_gb * 100}%`;
    track.append(limit);
  }
  if (small) return h('div', {class: 'mem'}, track, h('span', {}, `${num(m.total_gb)} of ${num(m.usable_gb, 0)} GB`));
  return h('div', {class: 'mem'},
    h('b', {}, over ? `Needs ${num(m.total_gb)} GB of memory. Models can use ${num(m.usable_gb)} GB here, so it is ${num(-free)} GB short.`
      : `Uses ${num(m.total_gb)} GB of the ${num(m.usable_gb)} GB models can use here`),
    track, h('ul', {}, parts.map(([cls, word, size]) => h('li', {}, h('i', {class: cls, 'aria-hidden': 'true'}), word, h('b', {}, `${num(size)} GB`))),
      h('li', {}, h('i', {class: over ? 'line' : 'free', 'aria-hidden': 'true'}), over ? 'Limit here' : 'Free', h('b', {}, `${num(over ? m.usable_gb : free)} GB`))));
}

function sheet(title, body, actions = []) {
  $('sheet-title').textContent = title;
  put('sheet-body', body);
  put('sheet-actions', actions);
  $('sheet-body').scrollTop = 0;
  if (!$('sheet').open) $('sheet').showModal();
}

/* ── activity: what is happening, and what just happened ───────────────────── */
const STATE = {waiting: ['wait', 'Waiting'], running: ['run', 'Running'], ask: ['alert', 'Needs your yes'],
  done: ['check', 'Done'], failed: ['cross', 'Failed'], opened: ['open', 'Opened'], skipped: ['open', 'Skipped']};
const stateIcon = state => state === 'running' ? spinner() : icon(STATE[state][0]);
const events = [];
function begin(what, text, detail) {
  const live = events.find(e => e.what === what && e.state === 'running');
  if (live) Object.assign(live, {text, detail});
  else events.unshift({what, text, detail, state: 'running', at: new Date()});
  drawEvents();
}
function end(what, state, text, detail, quiet) {
  const live = events.find(e => e.what === what && e.state === 'running');
  if (live) Object.assign(live, {text, detail, state});
  else events.unshift({what, text, detail, state, at: new Date()});
  events.length = Math.min(events.length, 50);
  drawEvents();
  if (!quiet) toast(state, text, detail);
}
function drawEvents() {
  drawRail();
  once('events', events, () => events.length ? h('ol', {}, events.map(e => h('li', {'data-state': e.state},
    stateIcon(e.state), h('b', {}, h('span', {class: 'sr'}, `${STATE[e.state][1]}: `), e.text),
    h('time', {}, e.at.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})), e.detail ? prose(e.detail) : null)))
    : p('Nothing yet. What onpar does on this computer shows up here.', 'dim'));
}
function toast(state, text, detail) {
  const t = h('div', {class: 'toast', 'data-state': state}, stateIcon(state), h('div', {}, h('b', {}, text), detail ? prose(detail) : null));
  $('toasts').append(t);
  setTimeout(() => t.remove(), 6000);
}

const settings = o => Object.entries(o || {}).map(([k, v]) => ({quant: `precision ${v}`,
  context: `${Number(v).toLocaleString()} tokens of context`})[k] || `${k} ${v}`).join(', ') || 'the earlier settings';

/* Compare two answers from the server and write down what changed. */
function watch(was) {
  const name = `${now.name} at ${now.quant}`, turned = now.state !== was.state;
  if (now.state === 'stopping') begin('stop', 'Stopping the model');
  else if (events.some(e => e.what === 'stop' && e.state === 'running') || (turned && now.state === 'stopped')) {
    const live = events.find(e => e.what === 'engine' && e.state === 'running');
    if (live) end('engine', 'skipped', 'Start cancelled', '', true);
    end('stop', 'done', 'Model stopped', 'Its memory is free again.');
  }
  if (now.state === 'planning') begin('engine', 'Checking the model and settings');
  if (now.state === 'starting') begin('engine', `Starting ${name}`, now.phase === 'downloading'
    ? `Downloading: ${gb(now.fetched_bytes)} of ${gb(now.weights.total_bytes)}` : `Loading into memory, ${now.elapsed_seconds} s`);
  if (now.state === 'ready' && (turned || now.pid !== was.pid)) end('engine', 'done', `Started ${name}`, `Ready in ${Math.round(now.ready_seconds)} s`);
  if (now.state === 'failed' && turned) end('engine', 'failed', was.state === 'ready' ? `${name} stopped by itself` : `${name} did not start`, now.error);
  if (now.measuring) begin('measure', 'Measuring speed', 'Timing five replies');
  else if (was.measuring || events.some(e => e.what === 'measure' && e.state === 'running')) {
    const m = now.measurement;
    if (m?.measured) end('measure', 'done', `Measured ${num(m.median_tokens_per_sec)} tokens a second`, `First token after ${m.ttft_ms} ms`);
    else if (m) end('measure', 'failed', 'Timed, but not a measurement', 'Optimize says why.');
    else end('measure', 'failed', 'Could not measure', now.measure_error);
  }
  if (now.trial?.state === 'running') begin('trial', `Trying ${settings(now.trial.change)}`, 'Restarts the model, then measures again');
  else if (was.trial?.state === 'running') {
    if (!now.trial) end('trial', 'done', 'Back to the earlier settings');
    else if (now.trial.state === 'done') end('trial', 'done', `Tried ${settings(now.trial.change)}`, 'Keep it or undo it in Optimize.');
    else end('trial', 'failed', `${sentence(settings(now.trial.change))} did not work`, now.trial.error);
  }
}

/* ── where we are ──────────────────────────────────────────────────────────── */
let screen = 'home';
let now = {state: 'stopped'};
let models = new Map();  // the catalogue, by id
let disk = new Map();  // what is complete on this computer, by id
const SETUP_ON = ['explore', 'download', 'deploy', 'cost'];
const LOAD = {home, explore, prove, download: chosen, deploy: chosen, optimize: suggest, use: snippets};

/* One bar: under the question while Home is asking it, at the top everywhere else. */
function placeBar() {
  const asking = screen === 'home' && !$('welcome').hidden, spot = $(asking ? 'hero-bar' : 'bar');
  $('frame').dataset.asking = asking;
  if ($('command').parentElement !== spot) spot.append($('command'));
}
function go(name) {
  screen = name;
  document.title = `${sentence(name)} · onpar`;
  for (const s of document.querySelectorAll('[data-screen]')) s.hidden = s.dataset.screen !== name;
  for (const b of document.querySelectorAll('[data-go]')) {
    if (b.dataset.go === name) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  }
  placeBar();
  $('setup').hidden = !SETUP_ON.includes(name);
  $('setup').dataset.for = name;
  $('tuning').open = name === 'explore';
  $('main').scrollTop = 0;
  if (hello) keepFocus($('main'));  // not as the page opens
  paint();
  return LOAD[name]?.().catch(complain);
}
/* The button just pressed may be on a screen that is now hidden. Without this the
   keyboard, and a screen reader, would start again from the top of the page. */
function keepFocus(to) {
  const at = document.activeElement;
  if (!at || at === document.body || !at.getClientRects().length) to.focus({preventScroll: true});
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
const ENGINE = {mlx: 'MLX', 'llama.cpp': 'llama.cpp', vllm: 'vLLM', sglang: 'SGLang'};
const engineName = e => ENGINE[e] || e || '?';

/* ── home ──────────────────────────────────────────────────────────────────── */
async function home() {
  loading('tiles', 3); loading('next', 1); loading('disk', 1); loading('connect', 1);
  connect().catch(complain);
  const [d, s, hw] = await Promise.all([get('/api/home'), get('/api/posture'), get('/api/hardware'), welcome()]);
  const e = d.engine;
  disk = new Map(d.on_disk.map(m => [m.model, m]));
  put('tiles',
    h('div', {class: 'card'}, fig('Memory for models', num(hw.usable_gb, 0), 'GB', null, `of ${num(hw.total_gb, 0)} GB in this ${hw.name}`)),
    h('div', {class: 'card'}, fig('Memory speed', hw.bandwidth_gbps ? `${Math.round(hw.bandwidth_gbps)}` : '?', 'GB/s',
      hw.bandwidth_gbps ? 'rated' : 'unknown', 'Sets how fast replies can be')),
    h('div', {class: 'card'}, h('div', {class: 'fig'}, h('span', {class: 'label'}, 'Engine'), h('b', {}, engineName(e.name)),
      tag(e.installed ? ['check', 'Installed', 'good'] : ['cross', 'Not installed', 'bad']),
      h('span', {class: 'dim'}, 'The program that runs the model')), e.installed ? null : cmd(e.install, 'Install it from a terminal', true)));
  const n = d.next;
  put('next', h('div', {class: 'card lead-card'}, n.why ? p(n.why) : null,
    h('p', {}, button(n.label, press(() => doStep(n)))), cmd(n.command)));
  put('disk', d.on_disk.length ? table(['Model', 'Precision', '#Size', ''], d.on_disk.map(m => h('tr', {}, h('td', {}, h('b', {}, m.name)), h('td', {}, m.quant),
    h('td', {class: 'n'}, gb(m.bytes)),
    h('td', {class: 'n'}, h('button', {type: 'button', class: 'quiet small', 'aria-label': `Choose ${m.name}`, click: () => { choose(m); go('deploy'); }}, 'Choose')))))
    : empty('No complete model yet', 'Explore shows which ones fit this computer.'));
  put('posture', h('details', {class: 'card'},
    h('summary', {}, `Telemetry: ${s.telemetry}. ${s.outbound.length ? `${s.outbound.length} outside contact${s.outbound.length > 1 ? 's' : ''} since it opened.` : 'Nothing outside this computer has been contacted since it opened.'}`),
    h('div', {class: 'stack'},
      p(`onpar answers only on ${s.bound_to}, and only to this window: every request needs a key made when onpar started. Requests turned away so far: ${s.turned_away}.`),
      s.outbound.length ? table(['Time', 'Contacted', 'Why', 'By'], s.outbound.map(o => h('tr', {}, [o.at, o.host, o.why, o.by].map(t => h('td', {}, t))))) : null,
      s.limits.map(t => p(t, 'dim')))));
}

/* The person's coding agent as another way in. onpar writes that program's own settings
   file, so the file and the change are on screen before there is anything to press. */
const LINKED = {absent: ['wait', 'Not added', 'plain'], added: ['check', 'Added', 'good'],
  broken: ['cross', 'Needs repair', 'bad'], unreadable: ['alert', 'Add it by hand', 'est']};
async function connect(back) {
  const d = await get('/api/coding-agents');
  put('connect', d.agents.length ? [p('Let it look up what runs here and plan with you. onpar adds one entry to its settings.', 'dim'),
    table(['Found here', 'onpar', ''], d.agents.map(a => h('tr', {}, h('td', {}, h('b', {}, a.name)), h('td', {}, tag(LINKED[a.state])),
      h('td', {class: 'n'}, h('button', {type: 'button', class: 'quiet small', 'data-role': a.client, 'aria-label': `${a.state === 'added' ? 'Details' : 'Show the change'}, ${a.name}`,
        click: () => connectSheet(a, d.say)}, a.state === 'added' ? 'Details' : 'Show the change'))))),
    cmd(d.say, 'Then say this to it', true)]
    : empty('No coding agent found', `onpar knows ${d.others.join(', ')}.`, cmd(d.list_command, 'List them in a terminal', true)));
  // The row is new, so the keyboard is put back on the button it left from.
  if (back) $('connect').querySelector(`[data-role="${back}"]`)?.focus();
}
function connectSheet(a, say) {
  const by = p('With this, the agent can look things up and plan. It cannot start a model, download one or move traffic.');
  const where = h('p', {}, h('b', {}, a.new_file ? 'New file: ' : 'File: '), h('code', {}, a.file));
  const change = text => h('pre', {tabindex: '0', 'aria-label': 'The change'}, text);
  const close = button('Close', () => $('sheet').close(), 'quiet');
  if (a.state === 'added') return sheet(`onpar is in ${a.name}`, [where, a.local_actions ? note('It was set up to start and stop models here too. Each start has to name the model and the size.', 'est') : by,
    cmd(say, 'Say this to it', true)], [close]);
  if (a.refused) return sheet(`Add onpar to ${a.name} by hand`, [where, note(sentence(a.refused), 'est'), p('Add this to the file yourself:'), change(a.paste), by], [close]);
  sheet(`Add onpar to ${a.name}`, [where, a.state === 'broken' ? note(sentence(a.why), 'bad') : null, h('div', {class: 'stack'}, h('b', {}, 'The change'), change(a.diff)),
    p(a.new_file ? 'Nothing else is written.' : 'The old file is copied beside it first. Everything else in it stays as it is.'), by, a.note ? p(a.note, 'dim') : null, cmd(a.terminal)].filter(Boolean),
  [button('Add it', press(async () => {
    try {
      const r = await post('/api/coding-agents/add', {client: a.client, file: a.file, diff: a.diff});
      end('connect', 'done', `Added onpar to ${a.name}`, r.backup ? `The old file is ${r.backup}` : '');
      sheet(`onpar is in ${a.name}`, [where, r.backup ? h('p', {}, h('b', {}, 'Old file: '), h('code', {}, r.backup)) : null, a.note ? p(a.note, 'dim') : null, cmd(say, 'Say this to it', true)].filter(Boolean), [close]);
      close.focus();
      $('sheet').addEventListener('close', () => connect(a.client).catch(complain), {once: true});
    } catch (e) { $('sheet').close(); connect(a.client).catch(complain); throw e; }
  })), close]);
}

/* ── steps: a plan the person starts one piece at a time ───────────────────── */
const DO = {deploy: s => deploy({...s.body, ...(s.yes ? {accept_download: true} : {})}), plan: () => checkOrNext(),
  measure: () => measure(), stop: () => stop()};
/* A model can fit and still have no ready-made download. Then the next largest that
   fits is checked, and the steps are about that one. */
async function checkOrNext() {
  for (;;) {
    try { return await check(); } catch (e) {
      const next = e.info?.absent && plan?.spare?.shift();
      if (!next) throw e;
      plan.steps.forEach((s, i) => Object.assign(s, {body: next.steps[i].body, command: next.steps[i].command}));
      put('plan-said', p(`That one has no ready-made download, so this is ${next.name}, the next largest that fits.`));
      choose(next.body);
    }
  }
}
async function doStep(s) {
  choose(s.body);
  await go(s.screen);
  return s.action ? DO[s.action](s) : null;
}

let plan = null;  // {steps, other}
const NEXT = ['waiting', 'ask', 'failed'];

/* The sentence goes to a fixed table on the server. A question about speed, cost or
   proof becomes steps, and so does a model named outright. Anything else is something
   to build, which is the agents' to work out. */
async function ask(text) {
  const goal = text.replace(/^\s*crew\s*[:,]\s*/i, '');
  const r = await get('/api/goal', {say: goal});
  if (!r.intent || (r.intent === 'run' && !r.named)) return agents(goal);
  const steps = r.steps.filter(s => !s.alternative).map(fresh);
  showPlan({steps}, h('b', {}, r.goal), prose(r.say));
}
const fresh = s => ({...s, state: 'waiting', note: ''});
function showPlan(next, ...said) {
  plan = next;
  put('plan-said', ...said);
  $('plan').hidden = false;
  drawRail();
  $('rail').scrollTop = 0;
  drawPlan();
  // The plan opens beside the screen, so say so and put the keyboard on its button.
  if (plan) $('plan-next').focus();
}
function closePlan() {
  plan = null;
  $('plan').hidden = true;
  drawRail();
}
/* The side column is there only when it has something to say. */
const drawRail = () => { $('frame').dataset.rail = $('plan').hidden && !events.length ? 'empty' : 'full'; };

/* A timing onpar would not vouch for does not hold up the steps after it. */
const nextStep = steps => steps.find((s, i) => NEXT.includes(s.state)
  && !(s.action === 'measure' && s.state === 'failed' && steps.slice(i + 1).some(x => NEXT.includes(x.state))));

function drawPlan() {
  const steps = plan?.steps || [], busy = steps.findIndex(s => s.state === 'running');
  const s = nextStep(steps);
  $('plan-go').hidden = !steps.length;
  $('plan-next').disabled = busy >= 0 || !s;
  const waitsForPrompt = busy >= 0 && steps[busy].screen === 'use';
  const word = busy >= 0 ? (waitsForPrompt ? 'Send a prompt to finish' : `Step ${busy + 1} is running`) : !s ? (steps.some(x => x.state === 'opened') ? 'No steps left' : 'All steps done')
    : s.state === 'ask' ? s.go : `${s.state === 'failed' ? 'Try again' : 'Run'}: ${s.label}`;
  if ($('plan-next').textContent !== word) $('plan-next').textContent = word;
  once('plan-steps', [steps, now.state === 'ready' && now.measure_command], () => steps.length ? h('ol', {}, steps.map((x, n) => h('li', {'data-state': x.state},
    stateIcon(x.state), h('div', {}, h('b', {}, `${n + 1}. ${x.label}`), h('span', {class: 'dim'}, STATE[x.state][1] + (x.note || x.why ? `. ${x.note || x.why}` : '')),
      cmd(x.action === 'measure' && now.state === 'ready' ? now.measure_command : x.command))))) : null);
}

async function runStep() {
  const mine = plan, s = nextStep(mine?.steps || []);
  if (!s || mine.steps.some(x => x.state === 'running')) return;
  const set = (state, text) => { s.state = state; s.note = text; drawPlan(); };
  s.yes = s.state === 'ask';
  s.sent = false;
  set('running', '');
  try {
    const d = await doStep(s);
    s.sent = true;
    if (s.action === 'plan') {
      const w = d.weights;
      if (w.to_fetch_bytes === 0) set('done', 'Already on this computer. Nothing to download.');
      else if (w.to_fetch_bytes === null) set('failed', 'huggingface.co did not say how big it is.');
      else set(w.fits_disk ? 'done' : 'failed', `${gb(w.to_fetch_bytes)} to download, ${gb(w.free_bytes)} free on disk.`);
    } else if (s.action === 'stop') set('done', 'Its memory is free again.');
    else if (!s.action && s.screen === 'use') set('running', 'Waiting for you to send a prompt.');
    else if (!s.action) set('opened', s.screen === 'prove' ? 'Run the command in a terminal. onpar cannot see when it ends.' : 'It is on screen.');
    else settle();
  } catch (e) {
    const size = e.info?.confirm_download && e.info.preview.weights.to_fetch_bytes;
    if (size) { s.go = `Download ${gb(size)} and start`; set('ask', `This downloads ${gb(size)} first.`); }
    else { set('failed', sentence(e.message)); throw e; }
  }
}
/* Steps end when the server says so, whichever button started them. */
function settle() {
  if (!plan) return;
  let up = false;
  for (const s of plan.steps) {
    const mine = now.choice?.model === s.body?.model;
    if (s.action === 'deploy' && s.state !== 'done') {
      if (mine && now.state === 'ready') Object.assign(s, {state: 'done', note: `Ready in ${Math.round(now.ready_seconds)} s.`});
      else if (mine && now.state === 'starting') Object.assign(s, {state: 'running', sent: true, note: WORD[now.phase][1] + '.'});
      else if (s.state === 'running' && s.sent && now.state === 'failed') Object.assign(s, {state: 'failed', note: sentence(now.error)});
      else if (s.state === 'running' && s.sent && now.state === 'stopped') Object.assign(s, {state: 'failed', note: 'Stopped before it was ready.'});
      up = s.state === 'done';
    }
    if (s.action === 'measure' && s.state === 'running' && s.sent && !now.measuring) {
      const m = now.measurement;
      Object.assign(s, m?.measured ? {state: 'done', note: `${num(m.median_tokens_per_sec)} tokens a second.`}
        : {state: 'failed', note: now.measure_error || (m ? 'Timed, but the result cannot be trusted. Optimize says why.' : 'The model stopped first.')});
    }
  }
  if (up) for (const s of plan.steps) if (s.action === 'plan' && s.state === 'waiting') Object.assign(s, {state: 'skipped', note: 'The model is already running.'});
  drawPlan();
}
function promptSent(text) {
  const s = plan?.steps.find(x => !x.action && x.screen === 'use' && ['waiting', 'running'].includes(x.state));
  if (s) { Object.assign(s, {state: 'done', note: text}); drawPlan(); }
}

/* ── the agents at work ────────────────────────────────────────────────────────
   The server runs the crew and sends a line as each agent starts and ends. It is over
   in milliseconds, so the page plays the lines back at a pace a person can follow,
   and says so. Nothing shown is made up: a card is filled from its own agent's line. */
const USE_ICON = {chat: ['use', 'Chat'], agent: ['agent', 'Agent'], rag: ['doc', 'Documents'], extraction: ['rows', 'Rows'],
  voice: ['voice', 'Voice'], batch: ['night', 'Night']};
const AGENT_ICON = {profiler: ['search', 'Profiler'], scout: ['explore', 'Scout'], tuner: ['change', 'Tuner'], critic: ['prove', 'Critic']};
const SAY = {waiting: 'Waiting', working: 'Working', done: 'Done', blocked: 'Said no', skipped: 'Not needed'};
const PACE = 800;
const pause = ms => new Promise(done => setTimeout(done, ms));
let hello = null, playing = 0, atWork = false;

async function welcome() {
  if (hello) return;
  hello = await get('/api/welcome');
  working(hello.technical);
  put('machine', h('span', {}, 'Four agents plan it on this computer: '), h('b', {}, hello.machine), h('span', {}, `. Models can use about ${num(hello.usable_gb, 0)} GB, and ${hello.fits} of the ${hello.known} onpar knows fit.`));
  put('choices', hello.choices.map(c => h('button', {type: 'button', class: 'choice', click: press(() => agents(c.goal, c.label))},
    icon(USE_ICON[c.use_case][0]), h('b', {}, c.label), h('span', {}, c.about))));
}

async function agents(goal, title) {
  const mine = ++playing;
  closePlan();
  await go('home');
  $('welcome').hidden = $('choices').hidden = $('here').hidden = true;
  $('crew').hidden = false;
  placeBar();
  $('crew-title').textContent = title || goal;
  $('crew-title').focus({preventScroll: true});
  put('result', h('p', {class: 'soon'}, 'Your plan appears here'));
  const cards = Object.fromEntries(hello.agents.map(a => [a.role, {...a, state: 'waiting'}]));
  const draw = () => put('agents', Object.values(cards).map(agentCard));
  draw();
  $('main').scrollTop = 0;
  atWork = true;
  paint();
  const slow = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : PACE;
  let result = null, took = 0;
  try {
    for await (const e of lines(await call('/api/agents', {goal}))) {
      if (e.error) throw new Error(e.error);
      if (e.result) { result = e.result; continue; }
      took += e.ms || 0;
      Object.assign(cards[e.role], e);
      draw();
      if (e.state !== 'working') $('crew-said').textContent = `${cards[e.role].name}: ${e.plain || SAY[e.state]}`;
      await pause(e.state === 'working' ? slow : slow / 4);
      if (mine !== playing) return;  // started over, or asked something else
    }
    put('result', result.ok ? planCard(result, took) : refusalCard(result));
    $('crew-said').textContent = result.ok ? `Plan ready: ${result.name}. Not proven yet.` : `Not on this computer. ${result.plain}`;
  } catch (e) {
    if (mine === playing) startOver();
    throw e;
  } finally { if (mine === playing) { atWork = false; paint(); } }
}
function startOver() {
  playing++;
  atWork = false;
  $('welcome').hidden = $('choices').hidden = $('here').hidden = false;
  $('crew').hidden = true;
  placeBar();
  closePlan();
  keepFocus($('goal'));
  paint();
}

function agentCard(a) {
  const over = a.state === 'done' || a.state === 'blocked';
  const doubt = a.role === 'critic' && a.state === 'done';
  return h('li', {class: 'agent', 'data-state': a.state, 'data-role': a.role},
    h('div', {class: 'top'}, h('span', {class: 'face'}, icon(AGENT_ICON[a.role][0])), h('div', {}, h('h2', {class: 'title'}, a.name), h('span', {}, SAY[a.state]))),
    over ? [p(a.plain), h('p', {class: 'tech-only dim'}, ticks(a.technical))] : p(a.job),
    h('div', {class: 'foot'}, a.state === 'working' ? $('ripple').content.firstElementChild.cloneNode(true) : null,
      a.state === 'blocked' ? tag(['cross', 'Refused', 'bad']) : doubt ? tag(['alert', 'Not proven', 'est']) : null,
      over ? h('button', {type: 'button', class: 'quiet small', 'aria-label': `Why, ${a.name}`, click: () => sheet(`${a.name}: how it got there`, whyAgent(a))}, 'Why') : null));
}
/* The agent's own log, each value with where it came from (ADR-0024). */
const FACT = {computed: ['check', 'Worked out', 'good'], assumed: ['estimate', 'Assumed', 'est'], measured: KIND.measured, estimate: KIND.estimate,
  block: ['cross', 'Refused', 'bad'], note: ['wait', 'Note', 'plain'], verdict: ['prove', 'Verdict', 'plain']};
const whyAgent = a => [p(`${a.job}. It took ${a.ms} ms. No language model was asked: this is arithmetic and tables, on this computer.`),
  h('div', {class: 'stack'}, a.facts.map(f => h('div', {class: 'card'}, h('div', {class: 'bar'}, h('b', {}, sentence(f.name)), tag(FACT[f.kind] || FACT.note)),
    f.value ? p(f.value) : null, f.why ? h('div', {class: 'dim'}, prose(sentence(f.why))) : null, f.source ? h('p', {class: 'dim'}, `From ${f.source}`) : null)))];

const doing = steps => press(() => { showPlan({steps: steps.map(fresh)}, p('Press once for each step. Nothing downloads until you say yes.')); return runStep(); });
function planCard(r, took) {
  const rate = r.speed.tokens_per_sec, ready = steps => steps.filter(s => s.action !== 'plan');
  const start = press(() => {
    showPlan({steps: (r.on_disk ? ready(r.steps) : r.steps).map(fresh), spare: [...r.next_best]}, p('Press once for each step. Nothing downloads until you say yes.'));
    return runStep();
  });
  return h('div', {class: 'card'}, h('div', {class: 'split'},
    h('div', {}, h('div', {}, h('span', {class: 'label'}, 'Your plan'), h('h2', {class: 'title'}, r.name), h('span', {class: 'dim'}, `The largest model that runs well here, using ${r.engine.title}`),
        h('p', {class: 'dim tech-only'}, `${r.body.model} at ${r.body.quant}, ${r.body.context.toLocaleString()} tokens, ${r.body.concurrency} at once`)),
      h('div', {class: 'figs'}, fig('Writes about', r.speed.words_per_sec ?? '?', 'words a second', r.speed.kind),
        h('div', {class: 'tech-only'}, fig('Speed, one request', rate == null ? '?' : `~${num(rate, 0)}`, 'tokens/s', r.speed.kind))),
      memoryBar(r.memory)),
    h('div', {class: 'doubt'}, tag(['alert', 'Not proven', 'est']), p(r.unproven),
      r.assumed.length ? [h('b', {}, 'Assumed, because you did not say'), h('ul', {}, r.assumed.map(t => h('li', {}, sentence(t)))), p('To change it, say it in the bar above, like “for 20 people”.')] : null,
      r.licence_note ? p(`Licence: ${r.licence_note}.`) : null)),
    r.engine.installed ? null : note([`To start it you first need ${r.engine.title}.`, cmd(r.engine.install, 'Install it from a terminal', true)].filter(Boolean)),
    h('div', {class: 'actions'}, button(r.on_disk ? `Start ${r.name}` : 'Check its size and start', start),
      r.instead && !r.on_disk ? button(`Start ${r.instead.name}, already here`, doing(ready(r.instead.steps)), 'quiet') : null,
      button('See other models', () => go('explore'), 'quiet'), button('Compare the cost', () => { choose(r.body); go('cost'); }, 'quiet')),
    h('details', {class: 'tech-only', open: true}, h('summary', {}, 'The arithmetic'), h('pre', {tabindex: '0', 'aria-label': 'The arithmetic'}, r.arithmetic)),
    cmd(r.command), p(`The agents took ${took.toFixed(took < 10 ? 1 : 0)} ms. They are shown slower so you can follow.`, 'dim'));
}
const refusalCard = r => h('div', {class: 'card'}, h('div', {}, tag(['cross', 'Not on this computer', 'bad']), h('h2', {class: 'title'}, r.plain)), p(r.way_out),
  h('p', {class: 'tech-only dim'}, r.why), r.commands.map(c => cmd(c, 'In a terminal', true)),
  h('div', {class: 'actions'}, button('Ask for something else', startOver), button('See what fits', () => go('explore'), 'quiet')));

/* ── explore ───────────────────────────────────────────────────────────────── */
/* The smallest settings on offer. A model that fits only at these "fits with a change". */
const SMALL = {context: 8192, concurrency: 1};
let found = null, foundAs = '', asked = 0;
async function explore() {
  const {context, concurrency} = setup(), mine = ++asked;
  loading('models', 5);
  const [f, d, small] = await Promise.all([get('/api/fit', {context, concurrency}), get('/api/home'), get('/api/fit', SMALL)]);
  if (mine !== asked) return;  // the settings changed again while this was on its way
  const sig = JSON.stringify([f, d.on_disk]);
  if (sig === foundAs && found) return;  // nothing new, so leave the row someone may be on alone
  foundAs = sig;
  disk = new Map(d.on_disk.map(m => [m.model, m]));
  found = {...f, small: new Set(small.feasible.map(m => m.model_id))};
  const best = f.feasible.find(m => !m.slow) || f.feasible[0];
  put('pick', best ? h('div', {class: 'card lead-card'}, h('div', {}, h('span', {class: 'dim'}, best.slow ? 'Largest that fits here, but slow' : 'Largest that runs well here'), h('h2', {class: 'title'}, best.name)),
    h('div', {class: 'figs'}, speedFig(best.tokens_per_sec_estimate), fig('Memory', num(best.total_gb), 'GB', best.architecture_verified ? null : 'estimate', `of ${num(f.hardware.usable_gb, 0)} GB for models`), fig('Precision', best.quant)),
    h('p', {}, button('See the details', press(() => openModel(best.model_id))))) : null);
  drawModels();
}
function drawModels() {
  if (!found) return;
  const want = $('filter').value.trim().toLowerCase();
  const hit = (...parts) => parts.join(' ').toLowerCase().includes(want);
  const usable = found.hardware.usable_gb, title = id => models.get(id)?.name || id;
  const fits = found.feasible.filter(c => hit(c.model_id, c.name, c.license, c.quant));
  const not = found.rejected.filter(r => hit(r.id, title(r.id), models.get(r.id)?.license));
  not.sort((a, b) => found.small.has(b.id) - found.small.has(a.id));
  const row = (id, ...cells) => h('tr', {click: press(() => openModel(id))}, cells);
  // The row takes the press too; the name is the button a keyboard reaches.
  const link = (id, name) => h('button', {type: 'button', class: 'link', click: press(e => { e.stopPropagation(); return openModel(id); })}, h('strong', {}, name));
  const licence = (name, clean) => h('td', {}, name, clean ? null : h('div', {class: 'dim'}, 'Read it first'));
  const widths = h('colgroup', {}, ['w-fit', '', 'w-speed', 'w-mem', 'w-lic'].map(w => h('col', {class: w})));
  put('models', h('div', {class: 'stack'},
    p(`${found.feasible.length} of ${found.feasible.length + found.rejected.length} models fit at ` +
      `${found.context.toLocaleString()} tokens and ${found.concurrency} request${found.concurrency > 1 ? 's' : ''} at once.`),
    fits.length + not.length ? h('div', {class: 'table'}, h('table', {}, widths,
      h('thead', {}, h('tr', {}, ['Fit', 'Model', 'Speed', 'Memory', 'Licence'].map(t => h('th', {scope: 'col'}, t)))),
      h('tbody', {}, fits.map(c => row(c.model_id,
        h('td', {}, tag(FIT.fits)),
        h('td', {}, link(c.model_id, c.name), h('div', {class: 'dim'}, `Precision ${c.quant}`, c.architecture_verified ? '' : '. Memory is an estimate'),
          disk.has(c.model_id) ? tag(['download', `On this computer at ${disk.get(c.model_id).quant}`, 'good']) : null),
        h('td', {}, h('strong', {}, c.tokens_per_sec_estimate == null ? '?' : `~${Math.round(c.tokens_per_sec_estimate)}`), ' tok/s', c.tokens_per_sec_estimate == null ? null : h('div', {}, tag(KIND.estimate)),
          c.slow ? h('div', {class: 'dim'}, 'Slow') : null),
        h('td', {}, memoryBar({weights_gb: c.weights_gb, kv_gb: c.kv_gb, overhead_gb: c.total_gb - c.weights_gb - c.kv_gb, total_gb: c.total_gb, usable_gb: usable}, true)),
        licence(c.license, c.license_clean_commercial))),
      not.map(r => {
        const near = found.small.has(r.id), why = h('td', {class: 'dim'}, near ? 'Fits with a shorter conversation and one request at a time' : sentence(r.reason));
        why.colSpan = 2;
        return row(r.id, h('td', {}, tag(near ? FIT.change : FIT.no)), h('td', {}, link(r.id, title(r.id))), why,
          licence(models.get(r.id)?.license || '?', models.get(r.id)?.license_ok));
      })))) : empty('No model matches the filter', 'Clear it to see them all.'),
    p('Every speed here is an estimate from memory speed, for one request. Measure a running model in Optimize.', 'dim'),
    cmd(`onpar fit --context ${found.context} --concurrency ${found.concurrency}`)));
}
const WAYS_OUT = 'Ask for less here (a shorter conversation, or fewer requests at once), choose a smaller model, or run it on a rented machine.';
async function openModel(id) {
  const {context, concurrency} = setup(), have = disk.get(id), m = models.get(id);
  const d = await get('/api/explain', {model: id, context, concurrency, quant: have?.quant || ''});
  const near = d.refusal && found?.small.has(id);
  const leave = (fn, text, cls) => button(text, () => { $('sheet').close(); fn(); }, cls);
  sheet(d.name, [
    h('div', {class: 'stack'}, tag(!d.refusal ? FIT.fits : near ? FIT.change : FIT.no),
      near ? p('It fits with conversations up to 8k tokens and one request at a time.') : null,
      h('div', {class: 'figs'}, d.refusal ? null : speedFig(d.tokens_per_sec_estimate), fig('Precision', d.quant, '', null, have ? 'The copy on this computer' : null),
        fig('Licence', m?.license || '?', '', null, m && !m.license_ok ? 'Read it before commercial use' : null))),
    memoryBar(d.memory), m && !m.verified ? note('The memory figure is an estimate: this model’s design is not confirmed yet.', 'est') : null,
    d.refusal ? h('div', {class: 'stack'}, h('b', {}, 'Ways out'), p(WAYS_OUT), cmd(`onpar host ${id}`, 'Places to rent that can run it, free ones first'), cmd(`onpar where ${id}`, 'Every kind of hardware that can run it')) : null,
    h('div', {class: 'stack'}, h('b', {}, 'How this was worked out'), h('pre', {tabindex: '0', 'aria-label': 'The arithmetic'}, d.arithmetic), cmd(d.command))],
  !d.refusal ? [leave(() => { choose({model: id, quant: have?.quant ?? '', engine: ''}); go(have ? 'deploy' : 'download'); }, 'Choose this model')]
    : [near ? button('Use the smaller settings', press(async () => { choose(SMALL); explore().catch(complain); await openModel(id); })) : null,
      leave(() => { choose({model: id}); go('cost'); }, 'Compare the cost of renting', near ? 'quiet' : '')].filter(Boolean));
}

/* ── download and deploy ───────────────────────────────────────────────────── */
let picked = null, preview = null;
/* What the chosen model would take, before anything starts. Contacts nothing. */
async function chosen() {
  const s = setup(), mine = ++asked;
  if (!s.model) return;
  const d = await get('/api/explain', s).catch(e => ({error: e.message}));
  if (mine !== asked) return;
  picked = d;
  paint();
}
const whyButton = d => button('Why these figures', () => sheet(`${d.name} at ${d.quant}`, [memoryBar(d.memory),
  h('pre', {tabindex: '0', 'aria-label': 'The arithmetic'}, d.arithmetic), cmd(d.command)]), 'quiet small');

/* The browser words what is wrong with a field, once the field is in view. */
function setupIsValid() {
  if ($('setup').checkValidity()) return true;
  $('tuning').open = true;
  return $('setup').reportValidity();
}

async function check() {
  put('preview', skeleton(2));
  try { preview = await post('/api/plan', setup()); } catch (e) { put('preview'); throw e; }
  drawPreview(preview);
  paint();
  return preview;
}
function drawPreview(d, body) {
  const w = d.weights, need = w.to_fetch_bytes;
  preview = d;
  const starter = (label, extra) => h('p', {}, button(label, press(() => deploy({...(body || d.choice), ...extra}))));
  put('preview', h('div', {class: 'card lead-card'}, h('h2', {class: 'title'}, `${d.name} at ${d.quant}`),
    h('div', {class: 'figs'}, fig('To download', need === null ? '?' : num(need / GB), 'GB', need === null ? 'unknown' : null, w.total_bytes ? `of ${gb(w.total_bytes)} in all` : null),
      fig('Free on disk', num(w.free_bytes / GB, 0), 'GB'), fig('Licence', d.license)),
    need === 0 ? [tag(['check', 'Already on this computer. Nothing to download.', 'good']), starter(`Start ${d.name}`, {})]
      : need === null ? note('huggingface.co did not say how big this is, so onpar will not start it from here.', 'bad')
      : !w.fits_disk ? note('There is not enough free space on the disk for this. Free some, or choose a smaller model.', 'bad')
      : starter(`Download ${gb(need)} and start`, {accept_download: true}),
    h('details', {}, h('summary', {}, 'Where it comes from and goes to'), table(null, [
      h('tr', {}, h('td', {}, 'Comes from'), h('td', {}, `huggingface.co / ${w.repo}`)),
      h('tr', {}, h('td', {}, 'Goes to'), h('td', {}, w.folder)),
      h('tr', {}, h('td', {}, 'Engine'), h('td', {}, engineName(d.engine)))])),
    cmd(d.command)));
}

async function deploy(body) {
  const before = now;
  if (['stopped', 'failed'].includes(now.state)) { now = {state: 'planning', phase: 'planning'}; watch(before); paint(); }
  try {
    const next = await post('/api/deploy', body), was = now;
    now = next;
    watch(was);
    await go(now.phase === 'downloading' || body.accept_download ? 'download' : 'deploy');
  } catch (e) {
    now = before;
    const yes = e.info?.confirm_download;
    if (events.some(x => x.what === 'engine' && x.state === 'running'))
      end('engine', yes ? 'ask' : 'failed', yes ? 'The download needs your yes' : 'Did not start', yes ? `${gb(e.info.preview.weights.to_fetch_bytes)} from huggingface.co` : sentence(e.message), true);
    if (!e.info?.preview) throw e;
    await go('download');
    drawPreview(e.info.preview, body);
    if (!yes || plan?.steps.some(s => s.action === 'deploy' && s.state === 'running')) throw e;
  } finally { tick(); }
}
async function update(next) { const was = now; now = await next; watch(was); tick(); }
const stop = () => update(post('/api/stop'));
const measure = () => update(post('/api/measure'));

/* ── what is running, painted on every tick ────────────────────────────────── */
const WORD = {stopped: ['wait', 'Nothing running', 'plain'], planning: ['run', 'Checking', 'plain'], downloading: ['download', 'Downloading', 'plain'],
  loading: ['run', 'Loading into memory', 'plain'], ready: ['check', 'Running', 'good'], stopping: ['run', 'Stopping', 'plain'],
  failed: ['cross', 'Failed', 'bad']};
const BUSY = ['planning', 'starting', 'stopping'];
let drawn = {}, lastLive = '';
/* Redraw only what changed, so a button under the cursor or focus stays put. */
function once(id, value, draw) {
  const sig = JSON.stringify(value);
  if (drawn[id] === sig) return;
  drawn[id] = sig;
  put(id, ...[draw()].flat());
}
const setText = (id, text) => { if ($(id).textContent !== text) $(id).textContent = text; };

function paint() {
  const phase = now.phase || now.state, up = now.state === 'ready', [glyph, word] = WORD[phase] || ['wait', phase];
  const trying = now.trial?.state === 'running', idle = ['stopped', 'failed'].includes(now.state);
  const name = now.name || '', choice = $('setup').elements.model.selectedOptions[0]?.text;
  if (['downloading', 'loading'].includes(phase)) lastLive = phase;
  once('lamp', [phase, name], () => [glyph === 'run' ? spinner() : icon(glyph), h('span', {}, up ? name : word)]);
  $('lamp').setAttribute('aria-label', `${word}${name && phase !== 'planning' && phase !== 'stopped' ? `: ${name}` : ''}. Open Deploy`);
  const f = setup(), size = $('setup').elements.context.selectedOptions[0]?.text.split(',')[0];
  const busy = atWork || BUSY.includes(now.state) || now.measuring || trying || !!talking;
  const root = document.documentElement;
  /* The mark works while something does, and nods once when it ends. */
  if (busy) { root.dataset.busy = ''; delete root.dataset.done; }
  else if ('busy' in root.dataset) {
    delete root.dataset.busy;
    root.dataset.done = '';
    setTimeout(() => delete root.dataset.done, 1200);
  }
  setText('tuning-now', [f.quant || 'best precision that fits', size, `${f.concurrency} at once`, f.engine ? engineName(f.engine) : 'engine chosen for you'].join(' · '));

  $('start').disabled = !idle || trying;
  setText('start', choice ? `Start ${choice}` : 'Start');
  $('start').className = idle ? '' : 'quiet';
  $('stop').disabled = idle || now.state === 'stopping';
  $('check').hidden = !idle;
  $('check').className = preview ? 'quiet' : '';
  $('cancel').hidden = now.state !== 'starting';
  $('measure').disabled = !up || now.measuring || trying;
  $('measure').className = now.measurement ? 'quiet' : '';
  setText('measure', now.measuring ? 'Measuring…' : now.measurement ? 'Measure again' : 'Measure speed');
  $('send').disabled = !up || now.measuring || trying || !!talking;
  $('halt').disabled = !talking;
  $('trial-buttons').hidden = now.trial?.state !== 'done';

  drawStepper(phase);
  once('running-now', [phase, name, now.quant, now.error, now.measurement?.median_tokens_per_sec, now.tokens_per_sec_estimate], () => now.state === 'stopped'
    ? empty('No model is running', 'Pick something to build above, or start one that is already here.')
    : h('div', {class: 'card'}, h('div', {}, tag(WORD[phase]), phase === 'planning' ? null : h('h3', {}, name)), now.error ? p(sentence(now.error)) : null,
      up ? h('div', {class: 'figs'}, bestSpeed()) : null, now.memory ? memoryBar(now.memory, true) : null));
  once('running', [phase, now.error, now.endpoint, now.command, now.ready_seconds, idle && picked], () => {
    if (now.state === 'stopped' || phase === 'planning') return forecast();
    return [now.error ? note([sentence(now.error), 'Open Engine output below for its last words, or choose other settings and start again.'], 'bad') : null,
      now.name ? h('div', {class: 'card'}, h('div', {}, tag(WORD[phase]), h('h2', {class: 'title'}, `${now.name} at ${now.quant}`)),
        up ? h('div', {class: 'figs'}, bestSpeed(), fig('Ready in', Math.round(now.ready_seconds), 's', 'measured')) : null,
        memoryBar(now.memory), up ? cmd(now.endpoint, 'Address for your own programs', true) : null, cmd(now.command),
        h('details', {}, h('summary', {}, `Details: engine ${engineName(now.engine)}`), h('div', {class: 'stack'}, p(now.engine_why, 'dim'),
          cmd(now.engine_command, 'What onpar ran'), [...now.notes, ...now.gaps].map(t => p(t, 'dim'))))) : null,
      idle ? forecast() : null];
  });
  const log = now.state === 'stopped' ? [] : now.log || [];
  $('log-panel').hidden = !log.length;
  setText('log-last', log.at(-1) || '');
  if ($('log').textContent !== log.join('\n')) { $('log').textContent = log.join('\n'); $('log').scrollTop = $('log').scrollHeight; }

  const w = now.weights;
  once('progress', [phase, now.fetched_bytes, !!preview], () => {
    if (idle && !preview) return empty('Not checked yet', 'Checking asks huggingface.co how big the model is, unless a complete copy is already here. It downloads nothing.');
    if (phase === 'downloading') return h('div', {class: 'card'}, h('div', {class: 'figs'}, fig('Downloaded', num(now.fetched_bytes / GB), `of ${gb(w.total_bytes)}`)),
      h('progress', {max: w.total_bytes, value: now.fetched_bytes, 'aria-label': 'Download'}));
    if (phase === 'loading') return note('Everything is on disk. The engine is loading it into memory.');
    return up ? empty(`${now.name} is running`, 'Measure how fast it is, or try a prompt.', button('Measure its speed', () => go('optimize'))) : null;
  });
  if (!idle && $('preview').childElementCount) put('preview');

  once('measured', [now.measuring, now.measurement, now.measure_error, up], () => {
    if (now.measuring) return [note('Timing five replies. This takes up to a minute. Heavy work on this computer now would spoil it.'), skeleton(1)];
    if (now.measure_error) return note([sentence(now.measure_error), 'Check that the model is still running in Deploy, then measure again.'], 'bad');
    if (now.measurement) return measured(now.measurement);
    return up ? h('div', {class: 'card'}, h('div', {class: 'figs'}, speedFig(now.tokens_per_sec_estimate)), p('Not measured yet. This figure is worked out from memory speed.', 'dim'))
      : empty('No model is running', 'Speed can only be measured on a running model.', button('Go to Deploy', () => go('deploy')));
  });
  once('trial', now.trial, () => trial(now.trial));
  once('idle', up || BUSY.includes(now.state), () => up || BUSY.includes(now.state) ? null
    : empty('No model is running', 'Start one, then send it a prompt.', button('Go to Deploy', () => go('deploy'))));
  settle();
}
function bestSpeed() {
  const m = now.measurement;
  if (!m) return speedFig(now.tokens_per_sec_estimate);
  return fig('Speed, one request', num(m.median_tokens_per_sec), 'tokens/s', m.measured ? 'measured' : 'unusable', 'In a short test');
}
/* The chosen model before it starts: what it will take, and why it would be refused. */
function forecast() {
  if (!picked) return skeleton(1);
  const d = picked;
  if (d.error) return note([sentence(d.error), 'Change the settings above, then start it.'], 'bad');
  return h('div', {class: 'card'}, h('div', {}, tag(d.refusal ? FIT.no : FIT.fits), h('h2', {class: 'title'}, `${d.name} at ${d.quant}`)),
    d.refusal ? note(['This will not start with these settings.', WAYS_OUT], 'bad') : h('div', {class: 'figs'}, speedFig(d.tokens_per_sec_estimate)),
    memoryBar(d.memory), h('p', {}, whyButton(d)));
}
function drawStepper(phase) {
  const w = now.weights, idle = now.state === 'stopped';
  const here = (idle ? preview?.weights : w)?.to_fetch_bytes === 0
    || (idle && !!picked && !$('setup').elements.engine.value && disk.get(picked.model)?.quant === picked.quant);
  const first = here ? ['done', 'Already here'] : ['done', 'Complete'], todo = ['waiting', 'Not started'];
  const at = {planning: [['running', 'Checking'], todo, todo], loading: [first, ['running', 'Loading into memory'], todo],
    downloading: [['running', w ? `${gb(now.fetched_bytes || 0)} of ${gb(w.total_bytes)}` : ''], todo, todo],
    ready: [first, ['done', 'Loaded'], ['done', 'Running now']], stopping: [first, ['running', 'Stopping'], todo],
    failed: lastLive === 'downloading' ? [['failed', 'Stopped early'], todo, todo] : [first, ['failed', 'Did not load'], todo],
  }[phase] || [here ? first : ['waiting', preview?.weights.to_fetch_bytes ? `${gb(preview.weights.to_fetch_bytes)} to download` : 'Not checked yet'], todo, todo];
  const names = ['Download', 'Deploy', 'Ready'];
  const sig = JSON.stringify(at);
  if (drawn.stepper === sig) return;
  drawn.stepper = sig;
  for (const list of document.querySelectorAll('[data-stepper]')) list.replaceChildren(...at.map(([state, text], i) =>
    h('li', {'data-state': state}, stateIcon(state), h('div', {}, h('b', {}, names[i]), h('span', {}, text)))));
}

/* ── optimize ──────────────────────────────────────────────────────────────── */
function measured(m) {
  const est = m.roofline_tokens_per_sec, got = m.median_tokens_per_sec, top = Math.max(est || 0, got || 0) || 1;
  const gap = est && got ? Math.round((got / est - 1) * 100) : null;
  const words = gap === null ? 'There is no estimate to compare with, so the gap is unknown.'
    : gap === 0 ? 'The two match.' : `${m.measured ? 'Measured' : 'This run'} is ${Math.abs(gap)}% ${gap < 0 ? 'slower' : 'faster'} than predicted.`;
  const row = (label, value, kind, bar) => h('div', {class: 'row'}, h('div', {}, h('span', {class: 'dim'}, label), h('b', {}, value), tag(KIND[kind])), bar);
  return h('div', {class: 'card'}, h('h2', {class: 'title'}, words), p('In tokens a second, on five short replies.', 'dim'),
    m.measured ? null : badNote([h('b', {}, 'Do not rely on this number. onpar will not record it.'), 'Quit other heavy programs, wait a minute, then measure again.',
      h('details', {}, h('summary', {}, `Why: ${m.refused.length} reason${m.refused.length > 1 ? 's' : ''}`), h('div', {class: 'stack'}, m.refused.map(t => prose(sentence(t)))))]),
    h('div', {class: 'versus'},
      row('Predicted for this test', est ? `~${num(est)}` : '?', est ? 'estimate' : 'unknown', meter((est || 0) / top, 'guess')),
      row(m.measured ? 'Measured' : 'Seen', num(got), m.measured ? 'measured' : 'unusable', meter((got || 0) / top))),
    h('div', {class: 'figs'}, fig('First token after', m.ttft_ms, 'ms', m.measured ? 'measured' : 'unusable'), fig('Replies timed', m.samples.length),
      fig('Spread', m.spread == null ? '?' : `${Math.round(m.spread * 100)}%`, '', null, 'between fastest and slowest')),
    m.caveats.map(t => note(t)),
    h('details', {}, h('summary', {}, 'Full report'), h('pre', {tabindex: '0', 'aria-label': 'Full report'}, m.text)),
    cmd(now.measure_command));
}
function trial(t) {
  if (!t) return null;
  const what = settings(t.change);
  if (t.state === 'running') return [note(`Restarting with ${what}, then measuring again. The model is not available until this ends.`), skeleton(1)];
  if (t.state === 'failed') return note([`${sentence(what)} did not work: ${t.error}`, 'Your earlier settings are back unless this says otherwise.'], 'bad');
  const a = t.before, b = t.after, top = Math.max(a.median_tokens_per_sec, b.median_tokens_per_sec) || 1;
  const gap = Math.round((b.median_tokens_per_sec / a.median_tokens_per_sec - 1) * 100), sure = a.measured && b.measured;
  const row = (label, m, cls) => h('div', {class: 'row'}, h('div', {}, h('span', {class: 'dim'}, label), h('b', {}, num(m.median_tokens_per_sec)), tag(KIND[m.measured ? 'measured' : 'unusable'])),
    h('div', {}, meter(m.median_tokens_per_sec / top, cls), h('span', {class: 'dim'}, `First token after ${m.ttft_ms} ms`)));
  return h('div', {class: 'card lead-card'}, h('h2', {class: 'title'}, gap === 0 ? `No change in speed with ${what}` : `${Math.abs(gap)}% ${gap < 0 ? 'slower' : 'faster'} with ${what}`),
    sure ? null : badNote('At least one side is not a usable measurement, so this difference may be noise.'),
    h('div', {class: 'versus'}, row('Before, tokens/s', a, 'was'), row('After, tokens/s', b)),
    p('Speed only. Whether the answers got better or worse is a question for Prove.', 'dim'), cmd(t.command));
}

async function suggest() {
  if (now.state !== 'ready') return put('suggestions', p('Suggestions are about a running model. They appear once one is started.', 'dim'));
  loading('suggestions', 2);
  const d = await get('/api/suggestions');
  const attempt = (s, more) => press(async () => {
    try { await update(post('/api/try', {change: s.change, ...more})); } catch (e) {
      if (!e.info?.confirm_download) throw e;
      drawn.trial = '';
      put('trial', h('div', {class: 'card lead-card'}, p(sentence(e.message)),
        h('p', {}, button(`Download ${gb(e.info.preview.weights.total_bytes)} and try`, attempt(s, {accept_download: true})))));
    }
  });
  put('suggestions', d.suggestions.length ? d.suggestions.map(s => h('div', {class: 'card'},
    h('div', {class: 'bar'}, h('h3', {}, s.plain), h('span', {class: 'tag plain'}, `${sentence(s.impact)} impact`)),
    h('details', {}, h('summary', {}, 'Why, and what to expect'), h('div', {class: 'stack'}, p(s.action), p(s.because), p(`Expect: ${s.expect}`, 'dim'))), s.change ? cmd(s.command) : null,
    s.change ? h('p', {}, button(`Try ${settings(s.change)}`, attempt(s), 'quiet'))
      : p('This one cannot be tried with a restart.', 'dim'))) : p('Nothing to suggest for these settings.', 'dim'),
    cmd(d.command));
}

/* ── the test bench. The conversation is this array and nothing else. ──────── */
let history_ = [], talking = null;
async function send(event) {
  event.preventDefault();
  const text = $('prompt').value.trim();
  if (!text || $('send').disabled) return;
  complain(null);
  $('prompt').value = '';
  const reply = h('div', {class: 'said'}), about = h('div', {}, h('p', {class: 'dim'}, 'Waiting for the first word…'));
  const say = (...kids) => about.replaceChildren(...kids);
  $('talk').append(h('div', {class: 'turn you'}, h('div', {class: 'who'}, 'You'), h('div', {class: 'said'}, text)),
    h('div', {class: 'turn it'}, h('div', {class: 'who'}, now.name || 'Model'), reply, about));
  about.scrollIntoView({block: 'nearest'});
  const messages = [...history_, {role: 'user', content: text}];
  talking = new AbortController();
  paint();
  let ended = false;
  try {
    const r = await call('/api/chat', {messages}, talking.signal);
    for await (const e of lines(r)) {
      if (e.text) { reply.textContent += e.text; say(); }
      if (e.error) throw new Error(e.error);
      if (e.done) {
        ended = true;
        say(e.note ? p(`Speed: ? (${e.note})`, 'dim') : h('div', {class: 'figs'}, fig('First token after', e.ttft_ms, 'ms'),
          fig('Speed', e.tokens_per_sec, 'tokens/s', 'once'), fig('Length', e.tokens, 'tokens')));
        const summary = e.note ? 'Reply finished.' : `First token after ${e.ttft_ms} ms, then ${e.tokens_per_sec} tokens a second.`;
        end('reply', 'done', 'Replied to your prompt', summary, true);
        promptSent(summary);
        $('spoken').textContent = `${reply.textContent} ${summary}`;
      }
    }
    if (!ended) say(p('The reply was cut off. Send it again, or check Deploy to see if the model is still running.', 'bad'));
  } catch (e) {
    say(e.name === 'AbortError' ? p('You stopped this reply.', 'dim') : note([sentence(e.message), 'Check in Deploy that the model is running, then send it again.'], 'bad'));
  }
  about.scrollIntoView({block: 'nearest'});
  if (reply.textContent) history_ = [...messages, {role: 'assistant', content: reply.textContent}];
  talking = null;
  tick();
}
async function snippets() {
  if (now.state !== 'ready') return put('snippets', p('The address and examples appear once a model is running.', 'dim'));
  const m = JSON.stringify(now.served_model), quoted = s => `'${s.replaceAll("'", `'\\''`)}'`;
  const body = JSON.stringify({model: now.served_model, messages: [{role: 'user', content: 'Hello'}]});
  put('snippets', h('div', {class: 'card'},
    cmd(now.endpoint, 'Address, for any program that speaks the OpenAI format', true),
    cmd(`curl ${now.endpoint}/chat/completions -H 'Content-Type: application/json' -d ${quoted(body)}`, 'curl', true),
    cmd(`from openai import OpenAI\n\nclient = OpenAI(base_url="${now.endpoint}", api_key="unused")\n` +
      `reply = client.chat.completions.create(\n    model=${m},\n    messages=[{"role": "user", "content": "Hello"}],\n)\n` +
      'print(reply.choices[0].message.content)', 'Python, with the openai package', true)));
}

/* ── prove ─────────────────────────────────────────────────────────────────── */
async function prove() {
  loading('receipts', 1); loading('migration', 1);
  const d = await get('/api/proof');
  put('receipts', d.receipts.length ? h('div', {class: 'stack'}, d.receipts.map((r, i) => h('details', {class: 'card', open: i === 0},
    h('summary', {}, `${r.candidate} against ${r.incumbent}, ${r.issued}`), h('div', {class: 'stack'}, h('pre', {tabindex: '0', 'aria-label': 'Receipt'}, r.text), cmd(r.command)))))
    : empty('No receipt yet', 'Nothing on this computer says an open model is good enough for you. Make a receipt in a terminal, then look again.',
      cmd(`onpar prove evalset.json --candidate-endpoint ${now.state === 'ready' ? now.endpoint : '<endpoint>'} --out ${d.looked_in}/receipt.json`, 'Make one in a terminal', true)));
  const m = d.migration;
  put('migration', !m ? empty('Not started', 'No move to an open model has been started on this computer.') : m.error ? note(m.error, 'bad') : h('div', {class: 'card'},
    h('div', {class: 'figs'}, fig('Moving to', m.candidate), fig('Stage', m.stage), fig('Since', m.started)),
    m.runs.length ? table(['Date', 'Decision', '#Items', 'Reason'], m.runs.map(r => h('tr', {}, h('td', {class: 'n'}, r.when), h('td', {}, r.action),
      h('td', {class: 'n'}, r.items), h('td', {}, r.reason)))) : null, cmd(d.migration_command)));
}
async function gatewayHealth(event) {
  const d = await post('/api/gateway', Object.fromEntries(new FormData(event.target)));
  const x = d.health, ms = v => v == null ? '?' : `${v} ms`;
  put('health', h('div', {class: 'stack'}, p(`Stage: ${d.stage}. Automatic rollback: ${d.auto_rollback ? 'on' : 'off'}.`),
    table(['', '#Requests', '#Errors', '#95% faster than'], [
      ['Open model', x.requests, x.errors, ms(x.candidate_p95_ms)], ['Current model', x.baseline_requests, x.baseline_errors, ms(x.baseline_p95_ms)],
    ].map(cells => h('tr', {}, cells.map((t, i) => h('td', {class: i ? 'n' : ''}, t))))),
    cmd(d.command)));
}

/* ── cost ──────────────────────────────────────────────────────────────────── */
async function bill() {
  put('bill', skeleton(3));
  const q = {...setup(), ...Object.fromEntries(new FormData($('money')))};
  let d, w;
  try {
    [d, w] = await Promise.all([get('/api/cost', q), get('/api/where', {model: q.model, context: q.context, concurrency: q.concurrency})]);
  } catch (e) { put('bill'); throw e; }
  const others = [d.owned.missing ? null : d.owned, ...d.rented].filter(Boolean);
  const best = others.reduce((a, b) => !a || b.month_usd < a.month_usd ? b : a, null);
  const saves = best ? d.closed.month_usd - best.month_usd : 0;
  const top = Math.max(d.closed.month_usd, ...others.map(r => r.month_usd)) || 1;
  const spread = Math.max(1, ...w.placements.map(p => p.moe_batch_optimism || 1));
  const row = (name, r, cls) => h('div', {class: 'row'},
    h('div', {}, h('span', {class: 'dim'}, 'A month'), h('b', {}, usd(r.month_usd)), h('span', {class: 'dim'}, `${usd(r.usd_per_mtok)} per million`)),
    h('div', {class: 'mem'}, h('strong', {class: cls === 'closed' ? 'closed-name' : ''}, name), meter(r.month_usd / top, cls), r.note ? p(r.note, 'dim') : null,
      h('details', {}, h('summary', {}, 'How this was worked out'), p(r.arithmetic, 'dim'), r.source ? p(`Price: ${r.source}`, 'dim') : null)));
  put('bill', h('div', {class: 'stack'}, h('div', {class: 'card lead-card'},
    h('h2', {class: 'title'}, !best ? 'There is nothing to compare with at these settings.' : saves > 0 ? `${best.where} could cost ${usd(saves)} a month less than you pay now.`
      : 'Nothing here costs less than you pay now.'), h('div', {}, tag(KIND.estimate)),
    h('div', {class: 'versus'}, row('What you pay now', d.closed, 'closed'), others.map(r => row(r.kind === 'rented' ? `Rent: ${r.where}` : r.where, r))),
    d.owned.missing ? p(d.owned.missing, 'dim') : null,
    d.rented.length ? null : p('No rented hardware onpar has a price for can run this at these settings.'),
    p(d.basis, 'dim'), cmd(d.command)),
    h('details', {class: 'card'}, h('summary', {}, 'Every kind of hardware, and what it can do'),
      h('div', {class: 'stack'}, table(['Hardware', '#One request', '#All requests', '#$ per million, kept busy'],
        w.placements.map(p => h('tr', {}, h('td', {}, p.name, p.reason ? h('div', {class: 'dim'}, p.reason) : null),
          h('td', {class: 'n'}, p.tokens_per_sec ? `~${p.tokens_per_sec} tok/s` : '–'),
          h('td', {class: 'n'}, p.aggregate_tokens_per_sec ? `~${p.aggregate_tokens_per_sec} tok/s` : '–'),
          h('td', {class: 'n'}, p.usd_per_mtok ? usd(p.usd_per_mtok) : '–')))),
      spread > 1 ? note(`Mixture-of-experts: with several requests at once these speeds may be up to ${spread.toFixed(1)}x too high.`, 'est') : null,
      cmd(d.where_command)))));
}

/* ── the clock ─────────────────────────────────────────────────────────────── */
let timer = 0;
async function tick() {
  clearTimeout(timer);
  const was = now;
  try {
    const next = await get('/api/status');
    // A start was sent while this was on its way; its own answer is newer.
    if (now === was) {
      now = next;
      watch(was);
      paint();
      if (was.state !== now.state && !BUSY.includes(now.state) && ['home', 'optimize', 'use'].includes(screen))
        await LOAD[screen]();
    }
  } catch (e) { complain(e); }
  const busy = BUSY.includes(now.state) || now.measuring || now.trial?.state === 'running';
  clearTimeout(timer);
  timer = setTimeout(tick, busy ? 1000 : 5000);
}

function changedSetup() {
  preview = null;
  put('preview');
  if (screen === 'explore') explore().catch(complain);
  else if (screen !== 'cost') chosen().catch(complain);
  else put('bill');
  paint();
}

/* An older WebKit (macOS 14.4 and before) has no `light-dark()`, and every colour here
   is one. Read the pairs back out of the stylesheet and set the one that applies. */
function plainColours() {
  if (CSS.supports('color', 'light-dark(#000,#fff)')) return;
  const root = document.documentElement, set = document.styleSheets[0].cssRules[0].style;
  const light = (root.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark')) === 'light';
  for (const name of [...set].filter(n => n.startsWith('--'))) {
    const was = set.getPropertyValue(name), one = was.replace(/light-dark\(((?:[^(),]|\([^()]*\))+),((?:[^(),]|\([^()]*\))+)\)/g, light ? '$1' : '$2');
    if (one !== was) root.style.setProperty(name, one);
  }
}

async function boot() {
  plainColours();
  matchMedia('(prefers-color-scheme: light)').addEventListener('change', plainColours);
  $(key ? 'frame' : 'locked').hidden = false;
  if (!key) return;
  for (const b of document.querySelectorAll('[data-go]')) b.addEventListener('click', () => { complain(null); go(b.dataset.go); });
  $('shortcut').textContent = /Mac/.test(navigator.platform) ? '⌘ K' : 'Ctrl K';
  $('ask').addEventListener('submit', press(async () => {
    const text = $('goal').value.trim();
    if (!text) return $('goal').focus();
    $('goal').value = '';
    await ask(text);
  }));
  for (const c of document.querySelectorAll('.chip')) {
    c.addEventListener('mousedown', e => e.preventDefault());  // keeps focus, so the list stays open for the click
    c.addEventListener('click', press(async () => { closePlan(); await ask(c.textContent); }));
  }
  $('again').addEventListener('click', () => { startOver(); $('goal').focus(); });
  $('technical').addEventListener('click', press(() => {
    const on = $('technical').getAttribute('aria-pressed') !== 'true';
    working(on);
    $('crew-said').textContent = on ? 'The working is shown under each agent and the plan.' : 'The working is hidden.';
    return post('/api/wording', {technical: on});
  }));
  $('plan-close').addEventListener('click', () => { closePlan(); $('goal').focus(); });
  $('plan-next').addEventListener('click', press(runStep));
  $('sheet-close').addEventListener('click', () => $('sheet').close());
  $('sheet').addEventListener('click', e => { if (e.target === $('sheet')) $('sheet').close(); });
  $('lamp').addEventListener('click', () => go('deploy'));
  $('theme').addEventListener('click', () => {
    const root = document.documentElement;
    const now = root.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
    root.dataset.theme = now === 'light' ? 'dark' : 'light';
    plainColours();
  });
  $('setup').addEventListener('submit', e => e.preventDefault());
  $('setup').addEventListener('change', e => { if (e.target !== $('filter')) changedSetup(); });
  $('filter').addEventListener('input', drawModels);
  $('check').addEventListener('click', press(() => setupIsValid() && check()));
  $('start').addEventListener('click', press(() => setupIsValid() && deploy(setup())));
  for (const id of ['stop', 'cancel']) $(id).addEventListener('click', press(stop));
  $('measure').addEventListener('click', press(measure));
  $('keep').addEventListener('click', press(async () => {
    const kept = settings(now.trial?.change);
    await update(post('/api/keep'));
    end('keep', 'done', `Kept ${kept}`);
    await suggest();
  }));
  $('revert').addEventListener('click', press(() => update(post('/api/revert'))));
  $('bench').addEventListener('submit', send);
  $('halt').addEventListener('click', () => talking?.abort());
  $('clear').addEventListener('click', () => { talking?.abort(); history_ = []; put('talk'); $('prompt').focus(); });
  $('reread').addEventListener('click', press(async () => { await prove(); toast('done', 'Looked again'); }));
  $('gateway').addEventListener('submit', press(gatewayHealth));
  $('money').addEventListener('submit', press(bill));
  document.addEventListener('keydown', e => {
    const typing = e.target.closest?.('input,textarea,select');
    const palette = (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k';
    if (palette || (e.key === '/' && !typing)) {
      e.preventDefault();
      if ($('sheet').open) $('sheet').close();
      $('goal').focus();
      $('goal').select();
    }
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && e.target === $('prompt')) $('bench').requestSubmit();
  });
  drawEvents();
  const screenReady = go('home');
  try {
    const c = await get('/api/catalog');
    models = new Map(c.models.map(m => [m.id, m]));
    $('setup').elements.model.append(...c.models.map(m => new Option(m.name, m.id)));
  } catch (e) { complain(e); }
  await tick();
  await screenReady;
  // Start from something that needs no download, if there is one.
  choose([...disk.values()][0]);
  paint();
}
boot();
