# Configurable diagrams

md2pdf supports Mermaid, D2, Graphviz, and Vega-Lite. `dot` and `graphviz` are aliases. The external renderers are optional and must be installed separately; their executables must be on `PATH`. See [VEGA-LITE.md](VEGA-LITE.md) for the Python-based chart renderer.

## Usage

````markdown
```{.d2 #fig:architecture layout=elk width=90% caption="Application architecture"}
client -> server: HTTP
server -> data: SQL
```

See @fig:architecture.

```{.dot layout=neato width=12cm caption="Connection graph"}
graph {
    a -- b;
    b -- c;
    c -- a;
}
```
````

An identifier and caption produce a standard Pandoc image/figure. `@fig:...` references work in the three formats, without `pandoc-crossref`. Do not combine `caption` with a second manual “Figure N.” caption for the same figure. Captions are literal text, rather than rich Markdown. A diagram without a caption is centered, but has no number.

## Options

| Renderer | Options |
|---|---|
| All | `width`, `height`, `caption`, and `#identifier` (or `id=...`) |
| D2 | `layout=dagre\|elk\|tala`, numeric `theme`, `sketch=true\|false`, `pad=<pixels>`, numeric `dark-theme` |
| Graphviz | `layout=dot\|neato\|fdp\|sfdp\|circo\|twopi\|osage\|patchwork` |
| Mermaid | `layout=dagre\|elk` (also `tidy-tree` where available), `theme`, `look=classic\|handDrawn` |
| Vega-Lite | `theme`; see [the chart guide](VEGA-LITE.md) |

Dimensions must be positive and use `%`, `px`, `pt`, `cm`, `mm`, or `in`. With only width or height, Pandoc handles aspect ratio. Explicitly setting both may distort the image.

D2 light themes use IDs `0–8`, `100–105`, or `300–303`; SVG dark themes include `200–201`. md2pdf draws it with a padding of 5 pixels, instead of D2's 100, unless `pad` says otherwise. TALA requires its engine and applicable license.

Mermaid theme values are `base`, `dark`, `default`, `forest`, `neutral`, `neo`, `neo-dark`, `redux`, `redux-dark`, `redux-color`, `redux-dark-color`, and `null`. Availability depends on the installed Mermaid CLI; newer themes and looks require compatible versions. Internal directives such as `%%{init: ...}%%` remain usable.

An invalid value preserves the block as code and emits a warning. Arbitrary command-line arguments are not accepted. Renderer requirements can differ by output: LuaLaTeX requests PDF, DOCX requests PNG, and HTML requests SVG. D2 is the exception: its PDF export is an 8×8-inch sheet with the diagram as a picture, so LuaLaTeX receives a PNG. PNG diagrams are drawn at three times their size, about 300 dpi on paper.

## Document defaults

Nested `diagrams:` YAML requires PyYAML:

```sh
python -m pip install PyYAML
```

```yaml
---
diagrams:
  mermaid:
    layout: elk
    theme: forest
    look: handDrawn
  d2:
    layout: elk
    theme: 0
    sketch: false
    pad: 20
  graphviz:
    layout: dot
  vega-lite:
    theme: fivethirtyeight
---
```

The same settings work in `metadata.yaml`. Precedence is evaluated per option:

**Block attribute → front matter → metadata.yaml → default.**

`--no-metadata` disables YAML defaults, but leaves block attributes active. Malformed diagram YAML or missing PyYAML when these settings are used aborts conversion with an explicit error.

## Paths, caching, and trust

Renderers run in the Markdown file's directory, so relative imports and images start there, but write nothing in it. Up to four diagrams are drawn at once. External resources are not automatically downloaded or packaged.

Diagrams are cached for each user, and those unused for 60 days are deleted:

| System | Cache directory |
|---|---|
| Linux | `$XDG_CACHE_HOME/md2pdf/diagrams`, normally `~/.cache/md2pdf/diagrams` |
| macOS | `~/Library/Caches/md2pdf/diagrams` |
| Windows | `%LOCALAPPDATA%\md2pdf\cache\diagrams` |

A diagram is redrawn when its text, its rendering options, or the program change. Figure attributes, such as the width or the caption, do not count. A block that cites other files (D2 imports and icons, Graphviz or Mermaid images) is always redrawn, because those files can change on their own.

A program is recognized by the path, size, and modification time of its launcher. An update that leaves the launcher as it was, such as one of Chromium or of a font, goes unnoticed: delete the cache directory then. Vega-Lite uses the installed `vl-convert-python` version instead. Each renderer also has a `render_tag` that is bumped when its output changes, so that only its diagrams are rebuilt.

Outputs are published through atomic replacement after a successful run and format validation. Cached files are checked on reuse; a damaged entry triggers a warning and regeneration. An invalid result never replaces a valid entry.

Fences of three or more backticks or tildes are recognized in one pass. A diagram shown as an example inside a longer fence is not executed. One inside a list item is drawn and stays in its item. Those inside quotations are left as code, unless the quotation is a callout.

**Attribute validation does not sandbox the diagram languages. Process trusted documents only.**

## Verification

From the repository root:

```sh
python -m unittest discover -s tests -v
```

Tests with fake renderers cover integration, commands, formats, failures, options, caching, and compatibility. They do not replace visual checks with the real executables.

## Validation and readability

Install optional checks into the same Python environment used for the installer:

```sh
python -m pip install PyMuPDF Pillow
python install-md2pdf.py
```

These libraries are optional for existing installations. The installer also reports which renderers, libraries, and LaTeX packages are missing; it does not install them. Launchers use the interpreter selected at installation time. If that interpreter or virtual environment moves, rerun the installer with the intended Python.

| Format | Validation |
|---|---|
| SVG | Valid XML, an `svg` root, a positive `viewBox` when present, and graphic elements outside definitions. CSS visibility is not evaluated. |
| PDF | Header and trailer; with pypdf, a one-page structure with content; with PyMuPDF, opening without repair, a valid single page, and rasterization to detect pages without rendered marks. PyMuPDF takes precedence. |
| PNG | Header, dimensions, chunks, and CRC; with Pillow, decoding and detection of complete transparency. Image meaning is not evaluated. |

White content on transparency is retained for dark-background documents. Very fine or pale details may need manual inspection. Missing optional libraries produce a warning about the reduced validation level. These checks do not guarantee a correct, visible, readable final document: inspect representative PDFs, particularly figures with backgrounds, custom styles, or external resources.

## Label sizing and fonts

The target label size is **12 pt in PDF** and **`.96rem` in HTML**, close to the default 13 pt PDF body. Without explicit width, md2pdf calculates a width intended to reach this size:

- It measures the most prevalent text size in the generated PDF using PyMuPDF, or SVG `font-size` attributes. For PNG, or without a measurement library, it uses the renderer's nominal size.
- Graphviz renders graph, node, and edge text at 12 pt. Explicit `fontsize` and `fontname` attributes take precedence.
- Mermaid renders with `fontSize: 16px` (12 pt at 96 DPI). md2pdf queries `mmdc --help` once and adds `--pdfFit` only when supported; Mermaid CLI 12 removed it.
- PNG diagrams, including those of D2 in PDF, count three pixels for each one of the drawing, and end up at the same text size as the others.
- Graphviz, Mermaid, and Vega-Lite use Source Sans 3; D2 retains its renderer-specific font behavior. For Vega-Lite the family must be quoted, `"Source Sans 3"`: unquoted, the trailing `3` makes it invalid CSS and vl-convert falls back to Times New Roman, which earlier verification mistook for an unresolved OTF font.
- Width is limited to the text line and height to 560 pt (about 20 cm). A diagram that cannot fit at the target size is reduced.

With PyMuPDF, a warning is emitted if estimated final text is more than 10% below the target, including when a manual width causes the reduction. This uses the engine's reference text width, which may differ for custom margins or columns; text converted to outlines cannot be measured. Explicit width and height retain priority.

A horizontal flow with more than four nodes may become too small: change orientation, shorten labels, or split it rather than shrinking it further.

```sh
md2pdf document.md --strict
```

`--strict` stops before Pandoc when diagram errors occur, as well as for structural lint errors. Small-text and reduced-validation warnings do not abort conversion. Without strict mode, a failed diagram stays as source code and a final message reports unrendered graphics. Enable strict mode in automated delivery commands.

Additional integration checks use:

```sh
python -m pip install PyMuPDF Pillow PyYAML 'vl-convert-python>=1.7,<2'
python -m unittest discover -s tests -v
```

## Renderer architecture

- **`base.py`**: `BaseRenderer`, with what every type of diagram has to offer, and `run_tool`, which runs its program with a time limit.
- **`renderers.py`** and **`vegalite.py`**: one class for each program. It declares its fence languages, executables, and options with their valid values, and implements `render()`. A new renderer only has to be added to the `RENDERERS` list.
- **`processor.py`**: finds the blocks, applies their options and the document defaults, draws what is not in the cache, and writes the images into the Markdown.
- **`cache.py`**, **`validation.py`**, and **`common.py`**: cache directory and expiry, checks of the generated files, and size of the figures.
