# Three palettes

![Each palette on the landing page, the app, a diagram and a terminal](palettes.png)

The old colours were a bright lime on black. These three are quieter. Each has near-black
neutrals with a little colour in them, one accent, and four meanings that never change:

- green: the open model, yours, or proven
- violet: the model you pay for
- amber: an estimate
- red: refused or failed

Within a theme the meanings sit at about the same lightness, so none of them shouts. In dark that is
0.75 to 0.79 in OKLCH, and in light about 0.47. The colours are written in OKLCH in
`tools/palettes.py` and turned into hex by code.

`patina` is applied now. To apply another:

```bash
python3 tools/brand.py --palette kiln
```

That changes the site, the app, the terminal, the logo, the diagrams and the captures drawn
from recorded output. Add `--raster` for the GIFs and the social card. The app's screenshots and
the demo films are recordings and have to be made again.

## The colours

Hex, dark then light.

| | `patina` | `kiln` | `ledger` |
|---|---|---|---|
| idea | oxidised copper on slate | fired clay and sage | ink-blue account book |
| background | `#081110` `#F0F6F3` | `#130E0A` `#F7F4F0` | `#0A0F18` `#EFF5FC` |
| surface | `#0F1919` `#FBFDFC` | `#1B1611` `#FDFCFB` | `#111722` `#FBFDFE` |
| text | `#E6EDEC` `#131C18` | `#EEEAE7` `#1D1913` | `#E7EBF2` `#101A25` |
| second text | `#A0ACAB` `#4D5853` | `#AFA8A2` `#5A554C` | `#A2AAB7` `#4A5764` |
| accent, open, proven | `#7CCDB4` `#0B6A55` | `#A6C693` `#476534` | `#8BCD9C` `#256A3E` |
| paid | `#B9A8E9` `#604F89` | `#D3A2CD` `#764872` | `#ADABF2` `#565193` |
| estimate | `#E4AE80` `#7E4E20` | `#D6B581` `#74541D` | `#D4B770` `#715700` |
| refused | `#EB9287` `#8E3F36` | `#E59786` `#8B4233` | `#F08D94` `#943742` |

`python3 tools/palettes.py` prints every token. `python3 tools/brand.py --contrast` prints every
pair for the applied palette and stops if text is below 4.5 to 1, or a control, chart part or
large shape is below 3 to 1. All three pass in both themes.

## Critique

These are one designer's judgements. Nobody outside the project has been asked.

**1. `patina`, applied.** The accent is the green of old copper, which suits a product about
metal that you keep. It sits between green and blue, so it is not the usual terminal green. Violet is
far enough away that paid and open are never confused. Weak points: teal on dark is not rare, and amber leans towards the red,
so the icon and the word beside them matter.

**2. `ledger`.** The safest and the most like other developer tools, which is the case against it. It
is easy to read and hard to remember. The blue neutrals also make the violet less distinct.

**3. `kiln`.** The most unusual and the warmest, and the light theme is the best of the three on
paper. But sage, amber and clay are neighbours, so three of the four meanings look alike at a
glance. That is a poor trade for a product about telling an estimate from a proof.
