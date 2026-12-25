// The course's numbers: site/assets/learn/learn.json, written by tools/site_data.py
// from the solver, the planner, the interval code and the recordings.
export const D = {};
export async function load() {
  const r = await fetch('../assets/learn/learn.json');
  if (!r.ok) throw new Error(`learn.json: HTTP ${r.status}`);
  Object.assign(D, await r.json());
}
export const byId = (list, id) => list.find((x) => x.id === id);
export const ctxLabel = (i) => `${D.contexts[i] / 1024}k`;

/** One sizing, added up from the solver's own terms. `max` is its own answer to "how many fit". */
export function size(machineId, modelId, quant, ci, users) {
  const m = byId(D.models, modelId), hw = byId(D.machines, machineId);
  const [max, tps] = D.grid[`${machineId}/${modelId}/${quant}`][ci];
  const weights = m.weights[quant], overhead = m.overhead[quant], kv = m.kv[ci] * users;
  return { m, hw, weights, overhead, kv, need: weights + overhead + kv, has: hw.usable, max, tps, fits: users <= max };
}
