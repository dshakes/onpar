# onpar brand

![onpar](../assets/brand/logo-banner.svg)

A mind made of memory: a brain cut into level sheets of silicon. One half is violet for the model
you pay for, one is green for the open one. They have the same shape and the same height: on par.

Everything here is generated. Change the script and run it again. Do not edit a file by hand.

```bash
python3 tools/brand.py --raster --contrast   # logo, colours, GIFs, social card, contrast table
python3 tools/illustrations.py               # the drawings below
python3 tools/diagrams.py                    # the diagrams and the social card
```

To change the colours, name one of the [three palettes](palettes.md). One command applies it to
every file, the site and the app:

```bash
python3 tools/brand.py --palette ledger --raster
```

`--raster` needs Google Chrome and ffmpeg. The rest needs only Python.

## Why this mark

Memory for these models is made of thin chips stacked on each other. This is that stack, cut to the
shape of a mind. One half is the model you pay for and one is yours. They have the same outline, the
same number of sheets and the same height, which is what "on par" means. The motion says it too: the
paid half opens first, yours opens and reaches the same height, light climbs both, and the line
between them lights when they close level. It is still a brain at 16 px, because the flat cut is
taken from the same outline.

Weak points: a brain is the most used picture in AI. What makes this one ours is the cut and the two
halves, not the outline, and at 16 px the cut is only two lines. From some angles the stack can
suggest a shell or a beehive. These are one designer's judgements. Nobody outside the project has
been asked.

It was compared from memory only with stock brain icons, with layer-stack marks (Databricks,
Buffer, Stack Overflow), with brain scans in slices, and with the marks of chip and AI companies.
No image search and no trademark search has been done. Do one before registering anything.

## Files

| File, in `docs/assets/brand/` | Use |
|---|---|
| `logo-banner.svg` | the README header, animated |
| `logo-hero.svg`, `logo-hero.gif` | the large animated one: requests go in, tokens come out |
| `logo-animated.svg`, `-on-dark` | the mark with the name; the two halves open, light climbs them, they close level |
| `mark-animated.svg` | the mark alone, animated, for dark pages; `mark-animated-on-light.svg` for light |
| `logo.gif` | where an SVG is not accepted |
| `mark.svg`, `-on-dark`, `-mono-black`, `-mono-white` | the still mark |
| `lockup-horizontal.svg`, `lockup-stacked.svg` and their variants | mark with the name |
| `app-icon.svg`, `favicon.svg` | app icon and browser tab |
| `tokens.css` | every colour, size and duration |

A reader who asks for reduced motion gets the finished mark, still. The GIF cannot do that, so
prefer the SVG.

Leave a quarter of its width clear around the mark. Do not recolour it, tilt it, flip it or set
it on a photograph. Do not colour the two halves the same, except when the whole mark is one colour, and do not make
one half taller. From 64 px up use `mark.svg`. Below that use `favicon.svg` or the lockup, which are
drawn for small sizes. In the name, the letter o has the same gap down its middle as the mark. That
belongs to the logo; in text, write onpar as usual.

In the app the mark is also the status light:

| State | It |
|---|---|
| nothing happening | is still |
| working | sends light up through the sheets, and each rises a little as it passes |
| just finished | opens once, settles level, and the line between the halves lights |

With reduced motion it is still in every state, and the words beside it say the same thing.

In a terminal the mark is one character, `≡`: level sheets, three of them, as the favicon draws
it. It is also the sign for "equivalent".

## How we depict the product

**Logo.** The product in one figure. The sheets are memory, which is what decides the model you can
run. The brain is the model. The two halves are the comparison: paid and open, level.

**Landing scene.** The same story with the lid off. Requests come in as grey blocks, two graphics
cards sit on a board, the memory cells beside them fill as the model takes up room, and green tokens leave. The
figures on it are from a recorded run, not a drawing.

**Agents.** Four jobs, not four characters: the Profiler listens, the Scout searches, the
Tuner sets the controls, the Critic checks. Each is a small picture of its tool. They stand in the order they
work, and only the one working is lit. The Critic can say no, so it can turn amber.

**Illustrations.** Real objects, generic versions: cards, chips, racks, laptops, memory, tokens. Green
fill always means memory in use or the open model. A bar never fills by a made-up amount when a
measured or computed one exists.

## Colour means something

These are the colours of `patina`, the palette in use.

| Token | Dark | Light | Means |
|---|---|---|---|
| `--accent-text` | `#7CCDB4` | `#0B6A55` | the open model, or something proven |
| `--mark-open` | `#76CFB4` | `#1F8068` | the open model in the logo, and large shapes; not for text |
| `--violet` | `#B9A8E9` | `#604F89` | the closed model you pay for |
| `--amber` | `#E4AE80` | `#7E4E20` | an estimate, not measured |
| `--red` | `#EB9287` | `#8E3F36` | refused or failed |

Do not use one of these for decoration. A colour never carries the meaning alone: a word
or a shape says it too. `--contrast` prints every pair and stops if text
is below 4.5 to 1 or a control or large shape is below 3 to 1.

Dark is the default. A saved choice wins over the system setting. The older names, such as
`--candidate` and `--incumbent`, point at the same colours so older pages keep working.

## Type

Geist for text and Geist Mono for commands, under the SIL Open Font License. Both are
served from `site/assets/fonts/`, next to the licence, so a page makes no request to
anyone else.

## Drawings

![A GPU card](../assets/illus/gpu.svg) ![A chip with memory](../assets/illus/chip.svg) ![Tokens](../assets/illus/tokens.svg) ![Conversation memory](../assets/illus/kv.svg) ![Pods](../assets/illus/pods.svg)

There are 25, all on one 96-unit grid with one line weight. They show machines, the parts
of inference, the four agents and the seven steps. They are original and generic. Name a
vendor in the text beside a drawing, never inside it.
