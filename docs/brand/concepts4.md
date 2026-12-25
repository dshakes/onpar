# Round four: the current logo and seven rejected concepts

**Only `strata` is the onpar logo.** The other seven are an archive.

![Every concept at every size, with six moments of its animation](concepts4.png)

The first three rounds were flat pictures: shapes, icons, then a character. This round asked for
something else: depth, light and material, and still a mark that can be cut in one colour at
16 px. Each concept is a small object worked out in three dimensions. Every face is darker or lighter
by the way it meets the light.

The sheet shows each one at 512, 128, 64, 32 and 16 px, on dark and light, in one colour and with
the name. The strip under each is six moments of its animation. The top three are then shown on
the real landing page and in the real app. The files are in [`concepts4/`](concepts4/): `NAME.svg`,
`NAME-on-light.svg` and `NAME-animated.svg`. The drawings are code, in `tools/marks4.py`. Nothing
was traced or taken from an icon set.

`strata` is applied now. To apply another, from this round, [three](concepts3.md) or
[two](concepts.md):

```bash
python3 tools/brand.py --concept gyrus --raster
```

That rewrites the logo files, the banner, the GIFs, the social card and the app's mark. It needs
Google Chrome and ffmpeg. `python3 tools/brand.py --sheet` redraws the sheets.

## Ranking

| | Concept | Idea | Shows the product with no caption | At 16 px | Distinct | Depth and light | Motion means something | Risk of looking like something else |
|---|---|---|---|---|---|---|---|---|
| 1 | `strata` | a brain cut into level sheets of silicon, half paid, half open | strong | good | good | strong | strong | medium |
| 2 | `gyrus` | a heatsink whose fins fold like a brain, round a lit chip | good | fair | strong | strong | good | medium |
| 3 | `mobius` | a strip of memory with a half turn, so it has one side | poor | poor | fair | good | good | high |
| 4 | `tide` | a floor of memory cells, two hills that meet level | poor | poor | good | good | good | low |
| 5 | `wafer` | a whole silicon wafer at an angle | fair | poor | fair | good | fair | medium |
| 6 | `thread` | threads of tokens wound into a form a seed decides | poor | fair | fair | good | fair | medium |
| 7 | `vessel` | two wells of light in one block of glass, at one height | fair | good | poor | fair | strong | high |
| 8 | `hallmark` | a turned metal seal with an equals sign in it | poor | strong | poor | good | poor | high |

These are one designer's judgements, not test results. Nobody outside the project has been asked.

## Critique

**1. `strata`.** Memory for these models is made of thin chips stacked on each other. This is that
stack, cut to the shape of a mind. One half is the model you pay for and one is yours. They have
the same outline, the same number of sheets and the same height, which is what "on par" means. The
motion says it too: the paid half opens first, yours opens and reaches the same height, light climbs both,
and the line between them lights when they close level. It is still a brain at 16 px, because the
flat cut is taken from the same outline. Weak points: a brain is the most used picture in AI. What
makes this one ours is the cut and the two halves, not the outline, and at 16 px the cut is only two
lines. From some angles the stack can suggest a shell or a beehive.

**2. `gyrus`.** The most unusual object here, and the only one that is hardware first. The fins rise and
fall in lobes, and a chip glows in the middle. It loses because small it becomes a flower with a square in it,
and because nobody will see a brain unless told. If the brain in `strata` is one brain too many,
choose this one.

**3. `mobius`.** Handsome at 512 px and a good sentence: there was only ever one side. But the
sentence needs saying. The strip shows more violet than green from every angle that looked good, so
the two models are not equal in it. Small, it is a coil or a planet's ring.

**4. `tide`.** Good motion. Still, it is a chart, or a theatre with the seats empty, and the flat cut
looks like a bird.

**5. `wafer`.** True to the subject, and people who make chips would like it. Everyone else sees a compact disc or
a drain cover.

**6. `thread`.** Elegant, and each model could have its own. That is also the problem: a mark that
could be any shape is not a mark. It says nothing about this product.

**7. `vessel`.** The clearest picture of "equal" and the least of ours. Small, it is a wall socket. Large, it is an app
icon for drinking water.

**8. `hallmark`.** The equals sign is the best 16 px mark on the sheet. It is also already in use: a circle with an
equals sign is the Creative Commons "no derivatives" symbol. The metal is a coin.

## Against the earlier rounds

- Round two was abstract. At 512 px every one of them is a flat shape.
- Round three showed the product and looked like icons. `cortex`, a brain on a chip, is the nearest
  to `strata`. In `cortex` the brain sits on the hardware. In `strata` the brain is the hardware, it has
  no pins and no square, and it has a depth to open.
- `pal` has more charm than anything here. It gives that up for something calmer.

## What the top three were compared with

From memory only. No image search and no trademark search has been done. Do one before
registering anything.

- `strata`: stock brain icons, which share the outline and not the cut. Layer-stack marks
  (Databricks, Buffer, Stack Overflow) stack flat plates and have no halves. Brain scans in
  slices. NVIDIA, AMD and Intel use an eye, an arrow and letters.
- `gyrus`: OpenAI's knot is the nearest AI mark: round, with repeated folds. That one is a line woven
  into a hexagon with a hole in the middle; this is two halves of separate fins with a chip in it.
  Also flower and camera-shutter marks, and photographs of round heatsinks.
- `mobius`: Meta's loop and Microsoft Copilot's ribbon, both of which it is too near to in kind, and every
  recycling and infinity sign.
- All three: Anthropic's, Perplexity's and Mistral's marks, Google Gemini's four-point spark, Vercel's
  triangle, Linear's disc, LM Studio's bars, Ollama's llama. None is close. No concept here is an orb, a spark or an aperture.

## What changed on the way

- `strata`, eight rounds: a stack on a square base, which looked like a cake; then no base, a dome and a gap
  between the halves; dark floors with lit edges; etched paths on top; light from the gap, equal on
  both sides; a flat cut taken from the same outline, first broken and then redrawn; a lobed outline at 16 px,
  because three smooth bars looked like buns; and last, lighter floors on a light page, where the top had
  read as a black cap.
- `gyrus`, four rounds: a fan housing with a glowing core; two halves with a lit chip; a steeper view
  with a smaller chip; and the chip centred in the flat cut.
- `mobius`, four rounds: a plain strip; colour by side, with a search for the angle that shows both; a
  flat cut with the hidden parts removed; and even tracks, centred.
- The name: when `strata` is in use the letter o has the same gap down its middle as the mark.
