---
author: "Example author"
---

# md2pdf smoke test

The installers convert this document to check the whole environment.

Unicode character check: á, é, í, ó, ú, ñ. A link to [Pandoc](https://pandoc.org).

## Code, callout, table and equation

```python
print("Hello, world!")
```

> [!NOTE]
> The installation should preserve fonts, accented characters, and this information box.

| Component | Purpose |
|---|---|
| Pandoc | Conversion |
| LuaLaTeX | PDF |

An equation: $E = mc^2$.

## SVG image

![A figure in SVG](data:image/svg+xml,%3Csvg%20xmlns=%22http://www.w3.org/2000/svg%22%20viewBox=%220%200%20200%2050%22%3E%3Cstyle%3E:root%20%7B%20--line:%20%236c8ebf%20%7D%3C/style%3E%3Crect%20x=%221%22%20y=%221%22%20width=%22198%22%20height=%2248%22%20rx=%228%22%20fill=%22%23dae8fc%22%20stroke=%22var%28--line%29%22/%3E%3Ctext%20x=%22100%22%20y=%2231%22%20text-anchor=%22middle%22%20font-family=%22sans-serif%22%20font-size=%2216%22%3ESVG:%20%C3%A1,%20%C3%A9,%20%C3%AD,%20%C3%B1%3C/text%3E%3C/svg%3E)

## Diagrams

```{.dot caption="Graphviz"}
digraph { rankdir=LR; Client -> Server -> Database }
```

```{.d2 caption="D2"}
direction: right
client -> server: request
```

```{.mermaid caption="Mermaid"}
flowchart LR
  A[Browser] --> B[Server]
```

```{.vega-lite caption="Vega-Lite"}
{
  "data": {"values": [{"name": "one", "value": 3}, {"name": "two", "value": 5}]},
  "mark": "bar",
  "encoding": {
    "x": {"field": "name", "type": "nominal", "title": "Name"},
    "y": {"field": "value", "type": "quantitative", "title": "Value"}
  }
}
```
