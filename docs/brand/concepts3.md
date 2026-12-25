# Rejected: eight logo concepts, round three

**An archive. None of these is the onpar logo.** The current one is `strata`, from
[round four](concepts4.md).

![Every concept at every size, with six moments of its animation](concepts3.png)

The question for this round was: does the picture show the product? onpar puts intelligence on
hardware you own, and proves it is as good as the model you pay for. So every concept joins a
piece of hardware to something that thinks.

The sheet shows each one at 512, 128, 64, 32 and 16 px, on dark and light, in one colour and
with the name. The strip under each is six moments of its animation. The files are in
[`concepts3/`](concepts3/): `NAME.svg`, `NAME-on-light.svg` and `NAME-animated.svg`. The
drawings are code, in `tools/marks3.py`. Nothing was traced or taken from an icon set.

`pal` was applied for a while, until round four. These eight still work. To apply one:

```bash
python3 tools/brand.py --concept cortex --raster
```

That rewrites the logo files, the banner, the GIFs, the social card, the app's mark and the
captures. It needs Google Chrome and ffmpeg. `python3 tools/brand.py --sheet` redraws the sheets.

## Ranking

| | Concept | Idea | Shows the product with no caption | At 16 px | Distinct | Ownable | Charm | Risk of looking like something else |
|---|---|---|---|---|---|---|---|---|
| 1 | `pal` | a graphics card with a mind: a brain on top, two fans for eyes | strong | good | strong | strong | strong | medium |
| 2 | `cortex` | a brain on a chip, one half violet, one half green | strong | fair | poor | poor | fair | high |
| 3 | `dock` | two halves of a brain that plug together | fair | good | good | good | fair | medium |
| 4 | `slot` | a brain with connector pins, going into a slot | good | fair | good | good | good | medium |
| 5 | `turbine` | a card fan shaped like an o, with a brain for a hub | fair | good | fair | fair | fair | medium |
| 6 | `jar` | a mind under glass on a small computer | good | poor | good | good | good | medium |
| 7 | `lattice` | a small network on a chip, words leaving one side | fair | fair | poor | poor | poor | high |
| 8 | `dimm` | memory chips stacked in the outline of a brain | poor | poor | good | fair | poor | low |

These are one designer's judgements, not test results. Nobody outside the project has been asked.

## Critique

**1. `pal`.** The only one with a character, and the only one that says all of it: hardware, a
mind, two models, equal. One eye is violet, for the model you pay for. One is green, for the open
one. They are the same size and level, which is what "on par" means. The metal bracket on the
left says "graphics card" to anyone who has held one. It gives the app something to do: it
looks about, works, and nods when it is done. Weak points: two round eyes on a box is close to a
robot face, and someone who has never seen a graphics card may see goggles. At 16 px the bracket
and the fan blades go; a brain over two eyes is what remains.

**2. `cortex`.** The clearest at a glance and the least ours. A brain on a chip is the stock
picture for AI hardware. The two colours help. The outline does not.

**3. `dock`.** The best picture of "two that match". The hardware is only a plug, so the product
is half missing. It is also the plainest brain, and could be a clinic.

**4. `slot`.** Good humour, and the sentence is right: the brain is the expansion card. In
profile the brain can look like a cloud or a tree, which sends the wrong message for a product that
does not use the cloud.

**5. `turbine`.** Sturdy, and it works as the letter o. The brain in the hub is lost below 64 px.
After that it is a camera shutter.

**6. `jar`.** The most charming still picture. It needs three planes and glass, so it falls apart
when small. A brain in a jar also suggests a laboratory, not a tool.

**7. `lattice`.** Correct and forgettable. Every machine learning product has had this icon.

**8. `dimm`.** The idea is good and the picture does not carry it. Most people will see a city.

## What the top three were compared with

From memory only. No image search and no trademark search has been done. Do one before
registering anything.

- `pal`: GitHub Copilot's goggled face is the nearest: two eyes in a band. That one is a helmet
  with no hardware, no brain and no colour split. Also Android's robot, Reddit's alien, Ollama's
  llama, Hugging Face's face, Docker's whale, Claude Code's small creature, and the robot and
  brain emoji. NVIDIA's eye is a single spiral; the fans here are bladed rings, in pairs, and are
  not green on their own. AMD and Intel use letters and arrows.
- `cortex`: the brain-in-a-chip and "AI chip" pictures in the common icon sets, which it is too
  near to. This is why it is second and not first.
- `dock`: the brain emoji, the split-brain icons used for psychology, and jigsaw marks.
- All three: OpenAI's knot, Anthropic's and Perplexity's marks, Mistral's blocks, Vercel's triangle,
  LM Studio's bars, Linear's disc. None is close.

## What changed on the way

- All: the first brains were drawn with tubes and read as a tangle. They became solid lobes with
  tapered grooves.
- `pal`: tried with different eye sizes, mirrored fans, pupils, and with and without the violet
  eye. The folds in the brain looked like a second face, so they were redrawn. The first blink was
  a thin line that vanished; the lid is now a cap with a curved slit, so it smiles as it blinks.
  Title bars got the simpler drawing.
- `cortex`: the curves were redrawn with the others, and it got its own 16 px version, a brain with no pins.
- `dock`: the curves and the cable were redrawn.

`pal` had the most rounds by far. `cortex` and `dock` mostly changed when the shared brain did.
