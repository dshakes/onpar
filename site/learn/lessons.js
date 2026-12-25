// Words only. Each lesson stays under about 90 words a mode, because the simulation
// beside it does the teaching. `set` moves the simulation to the state that answers.
const SRC = 'https://github.com/dshakes/onpar/blob/main/';
const adr = (file, n) => `<a href="${SRC}docs/adr/${file}.md">ADR-${n}</a>`;
const src = (path, name = path) => `<a href="${SRC}${path}"><code>${name}</code></a>`;

export default [
  {
    id: 'model', title: 'What a model is', short: 'A model', min: 3,
    plain: `<p>A language model is one big file of numbers. To use it, a computer copies the whole file from disk into fast memory, then does sums with it to pick each next word.</p>
<p>Some models are built like a hospital: many specialists, a few called for each patient. They still all need a room in the building.</p>`,
    tech: `<p><code>weight bytes = parameters × bits ÷ 8</code></p>
<p>A mixture-of-experts model routes each token to a few experts. The next token may need others, so all of them stay resident. Size on <strong>total</strong> parameters; use active parameters only for speed.</p>
<p>${src('src/onpar/catalog.py', 'ModelSpec.weight_bytes')}</p>`,
    way: ['Way 1 of 4', 'Counting only the active experts. Sparsity saves work, not memory.', { count: 'active', card: 'rtx-4090' }],
    asks: [
      ['Why not load just the experts I need?', 'You don’t know which ones the next word will call. Fetching one from disk mid-sentence would be far too slow, so all of them wait in memory.', { card: 'l40s', count: 'all', t: 9 }],
      ['What goes wrong if I count only the active ones?', 'The plan says it fits, so you rent the card and start it. Loading then runs out of memory part-way.', { card: 'rtx-4090', count: 'active', t: 6 }],
      ['What are the hatched blocks?', 'Working space: scratch room for the sums. onpar allows 8% of the model plus 1.5 GB. That is a setting to adjust, not a law.', { card: 'h100', count: 'all', t: 6 }],
    ],
    check: { q: 'This card refuses the model. Make it load, without fooling yourself about the size.', start: { card: 'rtx-4090', count: 'all', t: 1 }, test: (s) => s.card !== 'rtx-4090' && s.count === 'all',
      ok: 'Right. The model needs its full 32.2 GB, so it needs a bigger card. Changing how you count doesn’t change what loads.', hint: (s) => (s.count === 'active' ? 'Now the plan looks fine and the model still won’t fit. Count every expert.' : 'The size is honest. The card is too small.') },
  },
  {
    id: 'tokens', title: 'Reading, then writing', short: 'Tokens', min: 3,
    plain: `<p>Models read and write in <strong>tokens</strong>: words, or pieces of them. A reply has two parts.</p>
<p>First it reads your whole prompt in one go. That is the pause before anything appears. Then it writes, one token at a time, going back through the entire model for each one. That is the steady typing you see.</p>`,
    tech: `<p><strong>Prefill</strong> runs all prompt tokens in parallel and is limited by compute. It sets time to first token (TTFT). <strong>Decode</strong> is sequential and limited by memory bandwidth. It sets inter-token latency (ITL).</p>
<p>A long prompt would stall everyone else’s decode, so onpar plans prefill in 2,048-token chunks for interactive work: ${src('src/onpar/plan.py', 'PREFILL_CHUNK_TOKENS')}.</p>`,
    asks: [
      ['Why is there a pause before the first word?', 'The model is reading everything you sent. A longer prompt means a longer pause.', { prompt: 'long', answer: 'short', t: 4 }],
      ['Why can’t it write all the words at once?', 'Each word depends on the ones before it. It has to finish “blue” before it can choose what follows.', { prompt: 'short', answer: 'long', t: 6 }],
      ['Why is the processor mostly idle while writing?', 'Fetching the model from memory takes longer than the sums. The processor waits for the next delivery.', { prompt: 'short', answer: 'long', t: 9 }],
    ],
    check: { q: 'Here most of the wait is writing. Set it up so most of the wait is reading.', start: { prompt: 'short', answer: 'long', t: 15 }, test: (s) => s.prompt === 'long' && s.answer === 'short',
      ok: 'Yes: a long document with a two-token answer. Speeding up the typing would do nothing for this one.', hint: () => 'More to read, less to write. Both switches matter.' },
  },
  {
    id: 'memory', title: 'Where the memory goes', short: 'Memory', min: 4,
    plain: `<p>Three things share the machine’s memory: the model, some working space, and notes on every open conversation.</p>
<p>The model never grows. The notes do, with every word and with every person. That is why something that runs beautifully for you can fall over when the team joins.</p>`,
    tech: `<p><code>need = weights + KV per token × context × concurrency + overhead</code></p>
<p>The KV cache holds a key and a value for each token already read. Overhead is 8% of weights + 1.5 GB. “Can use” is less than installed: 90% on a graphics card, 75% on this Mac.</p>
<p>${src('src/onpar/fit.py', 'fit.solve')} · ${adr('0011-validate-at-the-solver', '0011')}</p>`,
    asks: [
      ['Why does it break only when people join?', 'Each person needs their own notes. One copy of the model is shared by all; the notes are not.', { model: 'qwen3-30b-a3b', machine: 'm4-max-128', quant: 'q8', ci: 4, users: 32 }],
      ['What if conversations are shorter?', 'Notes shrink in step. Half the length leaves room for about twice the people.', { model: 'qwen3-30b-a3b', machine: 'm4-max-128', quant: 'q8', ci: 2, users: 32 }],
      ['Can several cards share one model?', 'Yes. The engine splits the model so each card holds a part, and they work on every word together. This is tensor parallelism.', { model: 'llama-3.3-70b', machine: 'h100-x4', quant: 'q8', ci: 4, users: 8 }],
      ['Why does a Mac hold more than a big card?', 'On a Mac the processor and graphics share one pool of memory. A card has its own, smaller and faster. Holding more is not the same as being quicker.', { model: 'llama-3.3-70b', machine: 'm4-max-128', quant: 'q8', ci: 4, users: 1 }],
    ],
    check: { q: 'It fits for one person. Make this machine refuse, changing only how many people use it.', start: { model: 'qwen3-30b-a3b', machine: 'm4-max-128', quant: 'q8', ci: 4, users: 1 }, test: (s, z) => !z.fits && s.model === 'qwen3-30b-a3b' && s.machine === 'm4-max-128' && s.quant === 'q8' && s.ci === 4,
      ok: 'That’s the lesson. Same model, same machine. Only the notes grew.', hint: (s, z) => (z.fits ? `Still fits, with ${(z.has - z.need).toFixed(1)} GB to spare. Add people.` : 'It refuses, but you changed something else too.') },
  },
  {
    id: 'attention', title: 'Smaller notes', short: 'KV cache', min: 5,
    plain: `<p>To follow a conversation, a model keeps notes on every word so far. Newer models keep them smaller in three ways: several readers <strong>share</strong> one set, the notes are <strong>compressed</strong>, or only <strong>a few layers</strong> remember everything.</p>
<p>Miss that when you work out the size and you’ll turn away a model that fits.</p>`,
    tech: `<p><strong>GQA</strong>: <code>2 × layers × kv_heads × head_dim × 2 bytes</code>, never attention heads. <strong>MLA</strong> stores one latent of <code>kv_lora_rank</code> per layer. <strong>Hybrid</strong>: only full-attention layers grow; the rest keep a window or a fixed state.</p>
<p>${src('src/onpar/catalog.py', 'kv_bytes_per_token')} · ${adr('0025-kv-grows-only-in-full-attention-layers', '0025')}</p>`,
    way: ['Ways 2, 3 and 4', 'Counting attention heads, ignoring compression, and charging every layer. Try each design with “the common wrong way”.', { view: 'gqa', count: 'wrong', ci: 4 }],
    asks: [
      ['Way 2: why not count all 64 heads?', 'All 64 look things up, but groups of eight read the same notes. Only eight sets are ever stored.', { view: 'gqa', count: 'right', ci: 4 }],
      ['Way 3: how can the notes be 64 times smaller?', 'The model learned to squeeze them into a short summary, and rebuilds what it needs from that. Only the summary is stored.', { view: 'mla', count: 'right', ci: 4 }],
      ['Way 4: what do the short bars mean?', 'Those layers keep only the latest stretch of text. Once it is full, a longer conversation costs them nothing.', { view: 'hybrid', count: 'right', ci: 6 }],
      ['Has anyone checked this on a real card?', 'Yes, for one model. SGLang gave Qwen3.5 9B 32,742 bytes a token on an L40S. onpar computes 32,768. Other engines and models are not all checked.', { view: 'hybrid', count: 'right', ci: 4 }],
    ],
    check: { q: 'You have 4 GB of notes per person for Gemma 4 31B (“Fewer long memories”). Find the longest conversation that really fits.', start: { view: 'hybrid', count: 'wrong', ci: 6 }, test: (s) => s.view === 'hybrid' && s.count === 'right' && s.ci === 4,
      ok: '32k tokens, in 3.7 GB. Sized the wrong way you’d have stopped at 4k.', hint: (s) => (s.view !== 'hybrid' ? 'Go back to “Fewer long memories”.' : s.count === 'wrong' ? 'That count charges every layer. Size it the right way first.' : s.ci > 4 ? 'Over 4 GB. Shorten it.' : 'It fits, with room for longer.') },
  },
  {
    id: 'quantisation', title: 'Fewer bits', short: 'Bits', min: 4,
    plain: `<p>Each number in the model is normally stored with 16 bits. Round it to 8 or 4 and the file shrinks, like saving a photo at lower quality.</p>
<p>The catch is in two places. Rounding can cost quality, and how much depends on your work. And some engines only load the model exactly as published, whatever you ask for.</p>`,
    tech: `<p>onpar charges 16, 8 or 4.5 bits a weight; a 4-bit file also carries scale factors. MLX, llama.cpp and Ollama read converted files. vLLM, SGLang, llm-d and vLLM-TPU load the published checkpoint, so <code>--quant q4</code> with them is refused, with ways out.</p>
<p>${adr('0031-weights-are-sized-at-the-precision-the-engine-loads', '0031')} · ${src('src/onpar/engines.py', 'ENGINE_PRECISIONS')}</p>`,
    asks: [
      ['Does it make the answers worse?', 'Sometimes. 8 bits moves each number very little; 4 bits visibly more. No general figure tells you about your work, so onpar tests it on your own requests.', { quant: 'q4', engine: 'file' }],
      ['Why did the engine ignore my choice?', 'vLLM and SGLang load what was published. onpar once assumed otherwise; a real GPU loaded about twice the planned size, and the rule was fixed.', { quant: 'q4', engine: 'published' }],
      ['Is smaller also faster?', 'It should be, because writing a token means reading the whole model. By how much depends on the engine, so time it.', { quant: 'q8', engine: 'file' }],
    ],
    check: { q: 'You asked for 4-bit and the model is still 15 GB. Get it down to 4.2 GB.', start: { quant: 'q4', engine: 'published' }, test: (s) => s.quant === 'q4' && s.engine === 'file',
      ok: 'Right: change the engine, or the file it is given. The request alone does nothing.', hint: (s) => (s.engine === 'published' ? 'Look at what the engine loads.' : 'Converted file, yes. Now 4-bit.') },
  },
  {
    id: 'speed', title: 'What sets the speed', short: 'Speed', min: 4,
    plain: `<p>To write each token, the machine reads the active part of the model from memory. So speed is mostly a delivery problem: how much must be fetched, and how wide the road is.</p>
<p>Divide one by the other and you get a good guess. A guess is not a stopwatch, so onpar always labels which one you’re looking at.</p>`,
    tech: `<p><code>tok/s ≈ bandwidth × efficiency ÷ (active weights + KV)</code></p>
<p>This is a roofline. Efficiency is 0.72, and 1.0 on NVIDIA, set from one model on two card types. It ignores prefill and scheduling. <code>onpar measure</code> times a real server and refuses noisy runs.</p>
<p>${src('src/onpar/fit.py', 'bandwidth_efficiency')}</p>`,
    asks: [
      ['Why is a bigger model sometimes faster?', 'This one has 30 billion numbers but reads about 3 billion per token. Less to fetch, so quicker, though it still fills the memory.', { model: 'qwen3-30b-a3b', machine: 'm4-max-128', ci: 0 }],
      ['Does a long conversation slow it down?', 'Yes. The notes are read for every token as well, so the load gets heavier as you talk.', { model: 'llama-3.1-8b', machine: 'm4-max-128', ci: 6 }],
      ['Has this guess been checked?', 'On an L40S a stopwatch read 44.72 tokens a second. That run also set the NVIDIA figure, so it is a fit, not a test. On a busy Mac onpar refused its own reading.', { model: 'qwen3.5-9b', machine: 'l40s', ci: 0 }],
    ],
    check: { q: 'About 5 tokens a second is painful. Keep this Mac and get past 40.', start: { machine: 'm4-max-128', model: 'llama-3.3-70b', ci: 2 }, test: (s, z) => s.machine === 'm4-max-128' && z.fits && z.tps > 40,
      ok: 'Yes. Reading less per token helps as much as buying a faster machine.', hint: (s, z) => (s.machine !== 'm4-max-128' ? 'Same Mac, please.' : `About ${z.tps.toFixed(0)}. Which model reads the least per token, and how long is the conversation?`) },
  },
  {
    id: 'batching', title: 'Serving a crowd', short: 'Batching', min: 4,
    plain: `<p>Reading the whole model to write one token for one person is wasteful. Read it once and write a token for everybody in the batch.</p>
<p>People finish at different times. Older servers kept every seat until the last one was done. Newer ones give a seat away the moment it frees, like a ski lift instead of a coach.</p>`,
    tech: `<p>Weights are read once per step for the whole batch; each sequence adds its own KV. Total throughput rises while each stream slows. <strong>Continuous batching</strong> admits and retires sequences every step.</p>
<p><code>onpar measure --load 1,4,16,32</code> reports latency percentiles and goodput for each level. For MoE models the batched estimate is optimistic: requests use different experts.</p>`,
    asks: [
      ['What is being wasted in the top batch?', 'Finished seats sit empty until the slowest request ends. The hardware is running, and nobody gets those tokens.', { view: 'slots', t: 12 }],
      ['Does each person get slower?', 'A little. On this card, going from 1 to 32 at once took each person from 44.7 to 32.5 tokens a second, while the total rose from 44.5 to 1,005.9.', { view: 'real', li: 3 }],
      ['So why not a thousand at once?', 'Each one needs notes in memory. When that runs out, new requests wait. See “Where the memory goes”.', { view: 'real', li: 3 }],
    ],
    check: { q: 'On the real GPU, find the load where the total passes 500 tokens a second and each person still gets over 35.', start: { view: 'real', li: 0 }, test: (s, z, D) => s.view === 'real' && D.load[s.li].all > 500 && D.load[s.li].each > 35,
      ok: '16 at once: 588 in total, 37.6 each. At 32 the total is higher and each person drops to 32.5.', hint: (s, z, D) => (s.view !== 'real' ? 'Switch to the real GPU.' : D.load[s.li].all < 500 ? 'Not enough in total yet.' : 'Plenty in total, but each person is under 35.') },
  },
  {
    id: 'caching', title: 'Three things called “the cache”', short: 'Caching', min: 4,
    plain: `<p>People say “the cache” for three things. The <strong>notes</strong> on one conversation. The <strong>shared beginning</strong> many conversations have, kept so it isn’t worked out twice. And the <strong>rule</strong> for what to throw out when memory is full.</p>
<p>The second is often free speed. AI agents resend the same instructions on every step.</p>`,
    tech: `<p><strong>KV cache</strong>: per request. <strong>Prefix cache</strong>: KV blocks kept across requests, matched from the first token. <strong>LRU</strong>: the eviction policy.</p>
<p>onpar turns prefix caching on from 15% shared tokens and picks SGLang from 55% on NVIDIA. It assumes 0% until you say otherwise with <code>--prefix-sharing</code>; <code>onpar distill</code> estimates yours. Both thresholds are unmeasured defaults: ${src('src/onpar/plan.py')}</p>`,
    asks: [
      ['Why does the current time ruin it?', 'Matching starts at the first word and stops at the first difference. Put the time at the top and nothing after it can match. Put it at the end.', { prefix: 'on', stamp: 'yes', send: 'ABAB' }],
      ['What happens when it’s full?', 'The blocks nobody has used for longest go first. Nothing breaks; that person’s next message is just slower, because it is worked out again.', { prefix: 'on', stamp: '', send: 'ABCDABCDABCDAB' }],
      ['How much do real agents repeat?', 'In our recorded sample, about 56% of prompt tokens were a repeat of the start of an earlier request. Yours will differ.', { prefix: 'on', stamp: '', send: 'AAAB' }],
    ],
    check: { q: 'Every request is worked out from scratch. Fix it, then send two to prove it.', start: { prefix: 'on', stamp: 'yes', send: 'AB' }, test: (s) => s.last?.reused >= 4,
      ok: 'The shared instructions now come straight from memory.', hint: (s) => (s.stamp ? 'Something at the very start of each prompt keeps changing.' : s.prefix ? 'Good. Now send two requests.' : 'Prefix caching is off.') },
  },
  {
    id: 'drafting', title: 'Guessing ahead', short: 'Drafting', min: 4,
    plain: `<p>A small, quick model guesses the next few words. The big model checks them all in one go, which costs about the same as writing one. Right guesses are kept. A wrong one is replaced.</p>
<p>The words come out the same. But guessing uses spare capacity, and a busy server has none.</p>`,
    tech: `<p>This is <strong>speculative decoding</strong>. Draft <em>k</em> tokens, verify in one target pass, keep the accepted prefix plus one token from the target. With standard verification the output still follows the target model.</p>
<p>onpar plans it up to 16 concurrent requests, never for batch work. 16 is a judgement, not a measurement: ${src('src/onpar/plan.py', 'MAX_SPEC_DECODE_CONCURRENCY')}. Without a draft checkpoint it is reported as not expressed.</p>`,
    asks: [
      ['What if the guesses are bad?', 'You pay for the guessing and keep little. The answer is still right, but it may be no quicker.', { text: 'hard', ahead: 6, users: 1, t: 9 }],
      ['Why switch it off when it’s busy?', 'The guesses need compute that real requests are now using. onpar stops planning it above 16 people.', { text: 'easy', ahead: 4, users: 32, t: 6 }],
      ['How much faster is it?', 'We have no recording, so we won’t quote a number. Run your server with it on and off, and time both.', { text: 'easy', ahead: 4, users: 4, t: 7 }],
    ],
    check: { q: 'Guessing is off because it’s busy. Find the biggest crowd at which onpar still plans it.', start: { text: 'easy', ahead: 4, users: 32 }, test: (s) => s.users === 16,
      ok: 'Sixteen. At seventeen it goes off.', hint: (s) => (s.users > 16 ? 'Still off. Fewer people.' : 'It’s on. Could it stay on with more?') },
  },
  {
    id: 'engines', title: 'Engines, and sharing a GPU', short: 'Engines', min: 5,
    plain: `<p>An engine is the program that runs the model and answers requests. There are several because hardware and work differ, and some engines simply don’t run on some machines.</p>
<p>A GPU can also be split between teams. The question to ask is what stops a neighbour from taking your memory. Sometimes the answer is nothing.</p>`,
    tech: `<p>${src('src/onpar/plan.py', 'plan._pick_engine')}: hardware first, then schema enforcement, prefix sharing (55%), and batch of 64 or more. The config it writes is the engine’s own command.</p>
<p>Under time-slicing, Kubernetes advertises replicas, not cards. onpar sizes one physical card, refuses MPS, and reads MIG slice memory from node labels: ${adr('0002-runtime-abstraction', '0002')}, ${adr('0027-fractional-gpus-are-sized-by-the-request', '0027')}.</p>`,
    asks: [
      ['Why can’t my Mac run vLLM?', 'onpar’s vLLM, SGLang and llm-d setups need server graphics hardware. On a Mac it picks between MLX and llama.cpp.', { view: 'engine', machine: 'm4-max-128', users: 8, json: 0 }],
      ['When does SGLang win?', 'On NVIDIA, when most prompts share a long beginning. It is built to keep that beginning and reuse it.', { view: 'engine', machine: 'h100', work: 'interactive', users: 8, shared: 1, json: 0 }],
      ['How can one GPU be counted as four?', 'With time-slicing, the cluster lists turns, not cards. All four land on the same memory, with nothing between them.', { view: 'share', scheme: 'slice', greedy: 'yes' }],
    ],
    check: { q: 'Team 2 is crashing its neighbours. Pick the split where the hardware itself stops it.', start: { view: 'share', scheme: 'slice', greedy: 'yes' }, test: (s) => s.view === 'share' && s.scheme === 'mig',
      ok: 'MIG. Each slice has its own memory, enforced by the card. Not every GPU offers it.', hint: (s) => ({ mps: 'That limit is in software, and onpar won’t size against it.', whole: 'Safe, but three teams are left waiting.', slice: 'Taking turns leaves the memory open to all.' })[s.scheme] ?? 'Look at how the card is split.' },
  },
  {
    id: 'proof', title: 'Proving it, then moving', short: 'Proof', min: 5,
    plain: `<p>“On par” means it does your work as well as the model you pay for. Ask both the same real questions and compare.</p>
<p>Ten out of ten sounds perfect, but ten is a small sample. onpar waits until even the pessimistic reading clears the bar. Then traffic moves in small steps. A person approves each step up. Going back is automatic.</p>`,
    tech: `<p>Each task shape gets a Wilson 95% interval, and its <strong>lower</strong> bound must clear the bar, 90% by default. A repeated check demands more each time (${adr('0021-an-advance-pays-for-every-look', '0021')}). A judge model alone can’t advance anything.</p>
<p>With auto-rollback on, the gateway returns to shadow at 2 points of extra errors, or twice the p95 latency, after 20 requests: ${adr('0030-the-gateway-rolls-back-on-its-own-health-and-nothing-else', '0030')}.</p>`,
    asks: [
      ['Why isn’t 10 out of 10 enough?', 'A model that is right 75% of the time could still get ten in a row by luck now and then. The range shows what you can’t rule out yet.', { view: 'prove', misses: 0, n: 10 }],
      ['What does one mistake cost?', 'More evidence. With one miss it takes 53 answers to clear the 90% bar instead of 35.', { view: 'prove', misses: 1, n: 53 }],
      ['What if it breaks after we switch?', 'The gateway compares errors with your old model. Two points worse and everyone goes back, without waiting for a person.', { view: 'move', stage: 3, broken: true, err: 0.6, play: true }],
      ['What is shadow mode?', 'The new model gets a copy of each request and its answer is thrown away. You learn how it copes, and users never notice.', { view: 'move', stage: 0 }],
    ],
    check: { q: 'With no wrong answers at all, how few comparisons prove it at the 90% bar? Slide to the smallest number that passes.', start: { view: 'prove', misses: 0, n: 10 }, test: (s, z, D) => s.view === 'prove' && s.misses === 0 && s.n === D.clears[0],
      ok: '35 flawless answers. No fewer, however good the first ten look.', hint: (s, z, D) => (s.misses ? 'Set wrong answers to none.' : s.n < D.clears[0] ? 'Not proven yet. More.' : 'Proven, but a smaller number would do.') },
  },
  {
    id: 'agents', title: 'Agents that can’t make things up', short: 'Agents', min: 4,
    plain: `<p>Say what you want in a sentence and four helpers work it out: one reads your goal, one finds a model that fits, one sets it up, one checks the lot.</p>
<p>They write in a shared log, and every number must name the tool it came from. So they can’t invent one. And none of them can touch your live traffic.</p>`,
    tech: `<p><code>onpar crew "…"</code> runs four roles over an append-only event log. A fact has a value, a kind (<code>computed</code>, <code>estimate</code>, <code>assumed</code>, <code>measured</code>) and a source; a fact without a source raises an error.</p>
<p>By default no language model is involved. <code>--brain-endpoint</code> lets one classify the goal and write a summary, never a number: ${adr('0024-agents-propose-the-solver-disposes', '0024')}.</p>`,
    asks: [
      ['What does “assumed” mean?', 'You didn’t say, so it picked a normal value and told you. Correct it if it’s wrong.', { goal: 0, t: 4 }],
      ['Who decides it’s good enough?', 'Not the critic. It can only block. The best it can say is “ready to serve, not to cut over”. Proof comes from your own traffic.', { goal: 0, t: 99 }],
      ['Can I talk an agent into switching traffic?', 'No. It isn’t a matter of persuasion: there is no such tool for it to use.', { goal: 1, t: 8, tried: true }],
    ],
    check: { q: 'One of these goals can’t be met on its machine. Find it.', start: { goal: 0, t: 1 }, test: (s) => +s.goal === 2,
      ok: 'Blocked. 200 engineers with long conversations won’t fit in a 16 GB Mac, and the crew says so instead of shrinking the goal.', hint: () => 'This one ends in “ready to serve”. Try another goal.' },
  },
  {
    id: 'training', title: 'Before the model reached you', short: 'Training', min: 4,
    plain: `<p>A model is made in two steps. <strong>Pre-training</strong> teaches it language by guessing hidden words. <strong>Post-training</strong> teaches it to answer, using good examples.</p>
<p>Then the numbers are frozen and it goes to work. That last part is called <strong>inference</strong>. It is what you run every day, and it is the only part onpar does. onpar never trains a model.</p>`,
    tech: `<p>Pre-training and post-training update weights. Inference only reads them, so serving is a memory and bandwidth problem.</p>
<p>${src('src/onpar/posttrain.py')} reads a receipt and sizes a job for you to run: prompt changes up to 5 points short, LoRA up to 35 with at least 200 captured pairs, otherwise stay. Those cut-offs are judgements, not measurements. There is a Python API and no command yet.</p>`,
    asks: [
      ['Why doesn’t onpar train models?', 'Training is costly and can make a model worse. onpar will say when it might be worth it and write out the steps. A person decides to run them.', { view: 'worth', gap: 12, have: 1000 }],
      ['Does it learn from my questions?', 'Not while it is answering. The numbers are only read. Someone would have to run a training job on purpose.', { view: 'life', stage: 'run', t: 4 }],
      ['Why does a “base” model ramble?', 'It stopped after the first step. It finishes text, and nobody has shown it how to answer.', { view: 'life', stage: 'post', t: 1 }],
      ['Where would training examples come from?', 'Your own traffic, if you recorded it: real questions, with the answers your paid model gave. Check that model’s terms first. Some forbid this.', { view: 'worth', gap: 12, have: 5000 }],
    ],
    check: { q: 'The open model is 12 points short on one kind of question, and you have 50 real answers saved. Collect just enough for onpar to call training worth trying.', start: { view: 'worth', gap: 12, have: 50 }, test: (s, z, D) => s.view === 'worth' && s.gap === 12 && s.have === D.train.floor,
      ok: '200. Below that it would memorise the examples. And it is worth trying, not sure to work.', hint: (s) => (s.gap !== 12 ? 'Leave the gap at 12. Only the data is yours to change.' : s.have < 200 ? 'Still too few to learn from. Capture more.' : 'That works. Would fewer do?') },
  },
  {
    id: 'adapters', title: 'One model, many adapters', short: 'Adapters', min: 4,
    plain: `<p>You don’t need a new model for every team. Leave the big one alone and train a small add-on that adjusts it. That is a <strong>LoRA adapter</strong>.</p>
<p>One copy of the model stays in memory with many adapters beside it, and each request names the one it wants. There is one setting that quietly makes everybody queue.</p>`,
    tech: `<p>LoRA freezes a <em>d × d</em> matrix and learns two of <em>d × r</em>: <code>2dr</code> numbers against <code>d²</code>.</p>
<p>The trap is adapters <em>per batch</em>, which defaults to 1 in vLLM. onpar sets it to the smaller of adapters and concurrency, and rounds rank up to one vLLM accepts: ${src('src/onpar/engines.py', 'LoraFleet')}. It is in the Python API, not the command line, and onpar notes vLLM can’t combine it with speculative decoding.</p>`,
    asks: [
      ['How small is an adapter?', 'At rank 16, on a layer 4,096 numbers wide, it adds 0.8% as many numbers as the layer has. Double the rank and that doubles.', { view: 'size', rank: 16 }],
      ['Why not just raise every setting to 8?', 'A batch can’t hold more adapters than it holds requests. Spare slots take memory and do nothing.', { view: 'serve', adapters: 8, users: 2, cap: 8, t: 1 }],
      ['Why does onpar round the rank up?', 'vLLM accepts a fixed list of ranks. Too low and it refuses to load the adapter. Too high wastes a little memory.', { view: 'size', rank: 20 }],
    ],
    check: { q: 'Eight teams, six requests at once, and everyone waits in turn. Set adapters per batch so nobody queues and nothing is wasted.', start: { view: 'serve', adapters: 8, users: 6, cap: 1 }, test: (s, z, D) => s.view === 'serve' && s.adapters === 8 && s.users === 6 && s.cap === D.lora.cap[7][5],
      ok: 'Six. One turn instead of six, and no idle slots. onpar’s planner gives the same number.', hint: (s) => (s.adapters !== 8 || s.users !== 6 ? 'Keep eight teams and six requests. Change adapters per batch.' : s.cap < 6 ? 'Some teams still wait for the next turn.' : 'Nobody waits, but some slots can never fill.') },
  },
  {
    id: 'accelerators', title: 'TPUs and other chips', short: 'Other chips', min: 4,
    plain: `<p>GPUs aren’t the only chips that run models. Google rents <strong>TPUs</strong>, AMD makes its own cards, and your laptop may do.</p>
<p>The sums are the same everywhere. Two things change: how much memory you can actually reach, and which programs run on that chip. TPUs come as a group of chips in one host, and one host is the limit.</p>`,
    tech: `<p>onpar sizes a TPU per host (v5e and v6e: 8 chips, v5p: 4), since vLLM’s docs rule out multi-host serving on GKE. A model bigger than a host is refused, not sharded.</p>
<p>The engine is vLLM’s TPU backend, which goes through JAX and has its own feature list: ${src('src/onpar/plan.py', 'plan._tpu_notes')}. onpar has never run on a TPU. These are sizes, from ${src('src/onpar/hardware_catalog.py', 'published specs')}.</p>`,
    asks: [
      ['Is a TPU faster than a GPU?', 'We haven’t timed one, so we won’t say. onpar where prints estimates for both. Treat them as a ceiling and test with your own work.', { chip: 'tpu-v6e-8', model: 'llama-3.1-8b', t: 8 }],
      ['Can’t I add a second TPU host?', 'Not for one model. Memory doesn’t add up across hosts here, so a model too big for one is out of reach.', { chip: 'tpu-v6e-8', model: 'deepseek-v3', t: 1 }],
      ['Why is my Mac using 8-bit?', 'On a Mac onpar plans with llama.cpp, which runs files stored at 8 or 4 bits. On the big cards it plans for the model as published, often 16.', { chip: 'm4-max-128', model: 'llama-3.3-70b', t: 8 }],
    ],
    check: { q: 'This 70B model is too big for one TPU v5e host. Find a TPU that holds it and that vLLM recommends.', start: { chip: 'tpu-v5e-8', model: 'llama-3.3-70b', t: 1 }, test: (s, z, D) => { const m = D.chips.machines.find((x) => x.id === s.chip); return s.model === 'llama-3.3-70b' && m.kind === 'tpu' && !m.experimental && D.chips.fits[`${s.chip}/${s.model}`].ok; },
      ok: 'TPU v6e: twice the memory on each chip, and on the recommended list.', hint: (s) => (s.model !== 'llama-3.3-70b' ? 'Keep the 70B model. Change the hardware.' : s.chip === 'tpu-v5p-4' ? 'It fits, but vLLM calls this one experimental.' : s.chip === 'tpu-v5e-8' ? 'Too small. Try another TPU.' : 'That isn’t a TPU.') },
  },
  {
    id: 'kernels', title: 'Swapping the engine’s inner parts', short: 'Kernels', min: 4,
    plain: `<p>Deep inside an engine, small programs called <strong>kernels</strong> do the sums on the chip. A clever one can be quicker. It can also change the answers slightly, without telling you.</p>
<p>onpar doesn’t write kernels. It gives you the box to ship one in, and the steps to prove it didn’t make your model worse.</p>`,
    tech: `<p><code>onpar kernel</code> scaffolds a normal Python package on one of vLLM’s five entry-point groups. Each process loads plugins again, so <code>register()</code> must be safe to call twice.</p>
<p>It also writes <code>PROVING.md</code>. A bit-identical claim fails on one differing token. Otherwise the interval’s lower bound must clear the bar, as for a new model: ${src('src/onpar/kernels.py', 'verification_plan')}.</p>`,
    asks: [
      ['Why does it have to load twice?', 'vLLM starts a process for each card, and every one loads your code. On one card you would never see the fault.', { view: 'plug', group: 'vllm.general_plugins', twice: '', t: 3 }],
      ['It installed fine but nothing happens. Why?', 'Extra web addresses are off until you enable them in vLLM. It’s easy to mistake that for a bug in your code.', { view: 'plug', group: 'vllm.endpoint_plugins', twice: 'yes', t: 1 }],
      ['It’s faster. Isn’t that enough?', 'No. A faster kernel that changes answers is a different model that nobody reviewed.', { view: 'prove', claim: 'same', misses: 1, n: 120 }],
    ],
    check: { q: 'The author said “identical”, and one answer in 35 got worse. Correct the claim, then compare enough answers to prove it.', start: { view: 'prove', claim: 'same', misses: 1, n: 35 }, test: (s, z, D) => s.view === 'prove' && s.claim === 'drift' && s.misses === 1 && D.wilson[1][s.n - 1][0] > 1000 * D.knobs.bar,
      ok: 'An honest claim, and enough evidence for it. Now time it under your real load.', hint: (s) => (s.misses !== 1 ? 'You can’t wish the bad answer away. Leave it at one.' : s.claim === 'same' ? 'One difference makes “identical” false, however many you compare.' : 'Right claim. Not enough answers yet.') },
  },
];
