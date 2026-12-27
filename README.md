# Dothex

Fonts that draw each hex digit as a column of four dots: its value in binary, 8 at the top, 1 at the bottom. A hash takes about 30% of the width it does in Inter at the same font size, and it's still ordinary text, so it selects and copies as hex.

![The same SHA-256 hash in Dothex Joined Variable with every axis at its maximum, Square 150, Round 75, Joined, and Square](preview.png)

[See the specimen page](https://claude.ai/artifact/2kqpQN1RCgZeaP3JHn3DDA), or open `index.html`.

## Fonts

All are in [`fonts/`](fonts), as TTF and WOFF2.

| Font | Dots |
|---|---|
| Dothex Round 75 | circles, 0.75 of the character width |
| Dothex Round | circles, exactly the character width, so neighbours touch |
| Dothex Square | squares, exactly the character width, so they sit flush |
| Dothex Square 120 | squares, 1.2 × the character width, so they overlap |
| Dothex Square 150 | squares, 1.5 × the character width, so single gaps shrink to half |
| Dothex Joined | rounded squares with an 11% gap, melted together wherever they touch, by a side or a corner |
| Dothex Joined Variable | variable, with three axes: `wght` 100–1000 (a 35% gap at 100, 11% at 400, none at 700, then overlapping up to 1.5 × the character width), `ROND` 0–100 (outer corners), `MELT` 0–100 (inside corners and diagonal necks) |
| Dothex | variable: weight 100 is Round 75, 400 Round, 700 Square, 900 Square 120, 1000 Square 150 |

Only `0-9` and lowercase `a-f` are changed. Everything else, including `A-F`, is Inter UI Regular. Zero is an empty column.

Both Joined fonts use contextual alternates (`calt`), which browsers and most apps turn on by default. Each digit switches to a version that joins the digit before it, so every character can still be selected on its own. Without `calt`, or with CSS `letter-spacing`, the columns stay separate. Lines of text don’t join each other.

```css
@font-face { font-family: "Dothex Square"; src: url("fonts/DothexSquare.woff2") format("woff2"); }
.hash { font-family: "Dothex Square"; }
```

## Building

`build.py` makes the fonts and `index.html` (from `page.html`). It needs the `Inter-UI-Regular.ttf` and `Inter-UI-Bold.ttf` files from Inter UI 2.4, in the same folder.

```sh
uv venv && uv pip install fonttools brotli skia-pathops
.venv/bin/python build.py path/to/Inter-UI-Regular.ttf
```

## Prior art

We looked for prior art and could only find [braille-encode](https://github.com/qntm/braille-encode). It uses the same layout, one column per hex digit with the most significant bit at the top, but it converts binary data into Unicode Braille characters. Dothex is a font, so the text itself stays ordinary hex.

## Licence

The code and page are under the [MIT License](LICENSE). The fonts, including the copies embedded in `index.html`, are based on [Inter](https://rsms.me/inter/) by Rasmus Andersson, so they stay under the [SIL Open Font License 1.1](fonts/OFL.txt). It's also permissive: you can use, modify and redistribute them, but not sell them on their own, and modified versions must keep the same licence.
