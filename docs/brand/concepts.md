# Rejected: eight logo concepts, round two

**An archive. None of these is the onpar logo.** `halves` was applied for a while. The round was
abstract, and none of it showed the product. The current logo is from [round four](concepts4.md). These eight still work and can still be applied.

![Every concept at every size](concepts.png)

The sheet shows each concept at 16, 32, 128 and 512 px, on dark and light, in one colour and
with the name. The files are in [`concepts/`](concepts/): `NAME.svg`, `NAME-on-light.svg` and
`NAME-animated.svg`. The drawings are code, in `tools/marks.py`.

To apply one:

```bash
python3 tools/brand.py --concept parity --raster
```

That rewrites the logo files, the banner, the GIF, the social card, the app's mark and the
captures. It needs Google Chrome and ffmpeg. `python3 tools/brand.py --sheet` redraws the sheets.

## Ranking

| | Concept | Idea | Distinct | At 16 px | Meaning | Motion | Looks like something else |
|---|---|---|---|---|---|---|---|
| 1 | `halves` | one disc: the left half closed and solid, the right half written token by token | good | good | strong | strong | medium |
| 2 | `parity` | a circle and a square of equal area, with the overlap removed | good | fair | strong | good | medium |
| 3 | `ligature` | an o and a p in one form | fair | good | weak | fair | medium |
| 4 | `seal` | the recorded proof, drawn: a spoke for each task | fair | poor | strong | fair | high |
| 5 | `cells` | memory cells filling round a die | fair | fair | good | good | high |
| 6 | `die` | a chip with lit lanes | poor | good | fair | good | high |
| 7 | `orbits` | two paths becoming one | poor | poor | good | strong | high |
| 8 | `pennant` | a par marker in the wind | fair | fair | weak | fair | medium |

These are one designer's judgements, not test results. Nobody outside the project has been asked.

## Critique

**1. `halves`.** The only one where still, moving and tiny versions say the same thing: the model
you cannot see into, and the open one that matches its outline. Four lines for four agents, seven
tokens for seven steps. The violet and green already mean closed and open everywhere else in the
product. Weak points: a disc is a common container, and a half-filled disc is also the usual icon
for contrast or theme. The broken lines on the right are what separate it. At 16 px the tokens
merge into whole bars, and the favicon uses three.

**2. `parity`.** The cleverest: equal by measurement, not by look. But it has to be explained, and
at 16 px the slivers get thin. The first version was too thin at every size, so it was rebuilt as
a turned medallion with a ring.

**3. `ligature`.** Sturdy and the easiest to read small. It says the name and nothing about the
product. Any company starting with "op" could use it.

**4. `seal`.** The best idea on paper: it is drawn from a real receipt and changes with it. On screen
it is a loading spinner, and moving makes that worse. Seven thin spokes do not survive 16 px. Better as a stamp on a receipt than as the logo.

**5. `cells`.** Clear to anyone who has sized a model. To everyone else it is a grid of squares,
and grids of squares are everywhere.

**6. `die`.** Reads at once as "a chip", which is the trouble. It is the stock picture for AI hardware,
and a stack of diamonds is also the usual icon for layers.

**7. `orbits`.** The best movement and the weakest still. Stopped, it is an atom.

**8. `pennant`.** The golf sense of par. Friendly, but it points at the wrong subject.

## What the top three were compared with

From memory only. No image search and no trademark search has been done, so do one before
registering anything.

- `halves`: Linear's striped disc is the nearest. That one is a single colour with diagonal
  stripes; this has a hard vertical seam, two colours and broken horizontal lines. Also the
  half-filled contrast icon, SoundCloud's bars, IBM's stripes and the striped sunset motif.
- `parity`: overlapping-shape marks such as Mastercard's, and quartered medallions such as BMW's.
- `ligature`: joined-letter marks in general. Compared also with OpenAI's knot, Anthropic's and
  Perplexity's marks, Hugging Face, Mistral's stepped blocks, Vercel's triangle, and the Ollama and
  LM Studio icons. None is close to any of the three.

## What changed on the way

- `halves`: the small version drew three bars where four were meant. Letting the mark stand in for
  the "o" made the name read "enpar", so the name is always whole.
- `parity`: rebuilt once, as above.
- `ligature`: the stem was a plain bar. It now has a circular bite where the bowl meets it.
