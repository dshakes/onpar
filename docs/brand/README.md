# onpar brand

![onpar](../assets/brand/logo-banner.svg)

One disc, two halves. The left is solid: the closed model you pay for, with nothing to see
inside. The right is written token by token: the open model. It is finished when it matches the
other side's outline. That is what "on par" looks like.

Four lines, for the four agents. Seven tokens, for the seven steps.

Everything here is generated. Change the script and run it again. Do not edit a file by hand.

```bash
python3 tools/brand.py --raster --contrast   # logo, tokens.css, logo.gif, contrast table
python3 tools/illustrations.py               # the drawings below
python3 tools/diagrams.py                    # the diagrams and the social card
```

To change the logo, name another of the [eight concepts](concepts.md). One command applies it
to every file, the site and the app:

```bash
python3 tools/brand.py --concept parity --raster
```

`--raster` needs Google Chrome and ffmpeg. The rest needs only Python.

## Files

| File, in `docs/assets/brand/` | Use |
|---|---|
| `logo-banner.svg` | the README header, animated |
| `logo-animated.svg`, `-on-dark` | the mark with the name, the open half being written on a loop |
| `mark-animated.svg` | the mark alone, animated, for dark pages; `mark-animated-on-light.svg` for light |
| `logo.gif` | where an SVG is not accepted |
| `mark.svg`, `-on-dark`, `-mono-black`, `-mono-white` | the still mark |
| `lockup-horizontal.svg`, `lockup-stacked.svg` and their variants | mark with the name |
| `app-icon.svg`, `favicon.svg` | app icon and browser tab |
| `tokens.css` | every colour, size and duration |

A reader who asks for reduced motion gets the finished mark, still. The GIF cannot do that, so
prefer the SVG.

Leave a quarter of its width clear around the mark. Do not recolour it, tilt it or set it on
a photograph.

## Colour means something

| Token | Dark | Light | Means |
|---|---|---|---|
| `--accent-text` | `#C8F53C` | `#3B6E00` | the open model, or something proven |
| `--mark-open` | `#C8F53C` | `#5C9A00` | the open half of the logo, and large shapes; not for text |
| `--violet` | `#9D8CFF` | `#5B45E0` | the closed model you pay for |
| `--amber` | `#FFB547` | `#9A5B00` | an estimate, not measured |
| `--red` | `#FF6B5E` | `#C4321F` | refused or failed |

Do not use one of these for decoration. A colour never carries the meaning alone: a word
or a shape says it too. `--contrast` prints every pair and stops if one is below 4.5 to 1.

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
