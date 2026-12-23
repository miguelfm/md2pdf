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
