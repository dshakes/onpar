// Walk every simulation in site/learn/ through its reachable states, in both
// layouts, and fail on a broken drawing, a check that starts solved or cannot be
// solved, or a guide question pointing at a state its controls cannot show.
// Usage: node scripts/check-learn.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { D } from '../learn/data.js';
import LESSONS from '../learn/lessons.js';
import A from '../learn/sims-a.js';
import B from '../learn/sims-b.js';
import C from '../learn/sims-c.js';

Object.assign(D, JSON.parse(readFileSync(new URL('../assets/learn/learn.json', import.meta.url), 'utf8')));
const SIMS = { ...A, ...B, ...C }, MAX_WORDS = 90;
const opts = (c) => (c.type === 'range' ? c.values : c.type === 'buttons' ? c.opts : (typeof c.opts === 'function' ? c.opts() : c.opts).map((o) => o[0]));
let drawn = 0;

function sound(id, sim, s) {
	for (const narrow of [false, true]) {
		const nodes = sim.draw(s, narrow).flat(Infinity), keys = new Set();
		const visit = (n) => {
			if (!n) return;
			for (const [k, v] of Object.entries(n.at)) assert(!/NaN|undefined|Infinity/.test(String(v)), `${id}: ${n.tag} ${k}=${v} in ${JSON.stringify(s)}`);
			if (Array.isArray(n.kids)) n.kids.flat(Infinity).forEach(visit);
			else if (n.kids !== undefined) assert(!/NaN|undefined|null/.test(String(n.kids)), `${id}: text "${n.kids}" in ${JSON.stringify(s)}`);
		};
		nodes.forEach(visit);
		for (const n of nodes) if (n && n.at.k) { assert(!keys.has(n.at.k), `${id}: key ${n.at.k} drawn twice in ${JSON.stringify(s)}`); keys.add(n.at.k); }
		drawn += 1;
	}
	assert(!/NaN|undefined/.test(sim.say(s) + sim.badge(s)), `${id}: caption "${sim.say(s)}"`);
}
function put(sim, { send, play, ...rest }) {
	const s = Object.assign(sim.init(), structuredClone(rest)), act = sim.controls.find((c) => c.type === 'buttons')?.act;
	for (const who of send ?? '') act(s, who);
	return s;
}

for (const L of LESSONS) {
	const sim = SIMS[L.id], z = (s) => sim.z?.(s), solved = (s) => L.check.test(s, z(s), D);
	for (const mode of ['plain', 'tech']) {
		const words = L[mode].replace(/<[^>]+>/g, ' ').split(/\s+/).filter(Boolean).length;
		assert(words <= MAX_WORDS, `${L.id}: ${mode} text is ${words} words, over ${MAX_WORDS}`);
		if (process.argv.includes('--words')) console.log(`${L.id} ${mode} ${words}`);
	}
	// every setting of every control, two controls at a time, played to the end
	const free = sim.controls.filter((c) => c.k);
	for (const a of free) for (const b of free) for (const va of opts(a)) for (const vb of opts(b)) {
		const s = sim.init();
		s[a.k] = va; sim.change?.(s, a.k); s[b.k] = vb; sim.change?.(s, b.k);
		if (a.k === 'n' && b.k === 'n') continue;
		sound(L.id, sim, s);
		for (let i = 0; i < 24 && !(sim.end?.(s)); i += 1) { sim.step(s); if (i % 5 === 0) sound(L.id, sim, s); }
		sound(L.id, sim, s);
	}
	for (const set of [...L.asks.map((x) => x[2]), ...(L.way ? [L.way[2]] : []), L.check.start]) {
		for (const k of Object.keys(set)) assert(k in sim.init() || k === 'send' || k === 'play', `${L.id}: sets unknown "${k}"`);
		const s = put(sim, set);
		for (const c of free) assert(opts(c).includes(s[c.k]), `${L.id}: ${c.k}=${s[c.k]} is not on the control`);
		sound(L.id, sim, s);
	}
	// breadth-first over control moves: the check must start unsolved and be reachable
	const start = put(sim, L.check.start);
	assert(!solved(start), `${L.id}: the check starts solved`);
	let edge = [start], found = false;
	for (let depth = 0; depth < 3 && !found; depth += 1) {
		const nextEdge = [];
		for (const s of edge) for (const c of sim.controls) for (const v of opts(c)) {
			if (c.show && !c.show(s)) continue;
			const n = structuredClone(s);
			if (c.type === 'buttons') c.act(n, v); else { n[c.k] = v; sim.change?.(n, c.k); }
			if (solved(n)) found = true; else assert(L.check.hint(n, z(n), D), `${L.id}: no hint`);
			nextEdge.push(n);
		}
		edge = nextEdge.slice(0, 4000);
	}
	assert(found, `${L.id}: the check cannot be solved in three moves`);
}
console.log(`check-learn: ${LESSONS.length} lessons, ${drawn} drawings sound, every check solvable`);
