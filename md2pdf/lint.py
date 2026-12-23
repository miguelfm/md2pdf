"""
lint.py — Validación previa do Markdown antes de procesalo.

Detecta problemas estruturais que causarían erros en Pandoc/LaTeX ou un
resultado distinto do que se escribiu:
  - Marca BOM ao inicio do ficheiro
  - Front matter YAML sen pechar, ou que chega ata un --- do corpo
  - Bloques de código sen linguaxe especificada
  - Bloques de código non pechados
  - Callouts :::tipo sen liña baleira a continuación
  - Callouts non pechados
  - ::: de peche sen callout aberto
  - Múltiples cabeceiras de nivel 1 (#)
  - Cabeceiras pegadas ao parágrafo anterior, que Pandoc imprime coma texto

O front matter pechado non xera aviso, porque o material leva sempre
metadatos. As súas liñas quedan fóra das comprobacións do corpo.
"""

import re

from .markdown import code_language, headings, regions, split_front_matter

_RE_FM_OPEN = re.compile(r'---[ \t]*\r?\n(?![ \t]*(?:\r?\n|\Z))')
# Liñas que non se esperan dentro dos metadatos. Un «# » só pode ser un
# comentario YAML, así que non se conta.
_RE_MARKDOWN_IN_FM = re.compile(r'^(?:#{2,6}\s+\S|`{3,}|~{3,}|:::)')
_RE_FENCE = re.compile(r'^\s*(`{3,}(?=[^`]*$)|~{3,})')
_RE_CALLOUT_OPEN = re.compile(r'^(:{3,})\s*(?:\{[ \t]*[.#]?([\w-]+)|([\w-]+))')
_RE_CALLOUT_CLOSE = re.compile(r'^:{3,}$')


def lint_md(text: str) -> list[str]:
    """
    Valida un ficheiro Markdown e devolve unha lista de avisos.
    Non modifica o texto.
    """
    issues: list[str] = []

    # ── BOM ───────────────────────────────────────────────────
    if text.startswith('\ufeff'):
        issues.append(
            'liña 1: o ficheiro empeza cunha marca BOM '
            '(gardalo en UTF-8 sen BOM; o front matter pode non recoñecerse)'
        )
        text = text[1:]

    # ── YAML front matter ─────────────────────────────────────
    yaml, body = split_front_matter(text)
    skipped = text[:len(text) - len(body)].count('\n')
    if yaml is not None:
        body_like = [n for n, line in enumerate(yaml.splitlines(), 2)
                     if _RE_MARKDOWN_IN_FM.match(line.strip())]
        if body_like:
            issues.append(
                f'liñas 1-{skipped}: o front matter contén liñas de Markdown '
                f'(a primeira na liña {body_like[0]}); probablemente falta o '
                f'peche e o bloque chega ata un --- do corpo'
            )
    elif _RE_FM_OPEN.match(text) and not re.search(r'(?m)^(?:---|\.\.\.)[ \t]*$', text[3:]):
        issues.append(
            'liña 1: front matter YAML sen pechar '
            '(falta a liña --- ou ... de peche)'
        )

    # ── Bloques de código ─────────────────────────────────────
    lines = body.split('\n')
    prose = list(lines)         # as mesmas liñas, coas do código baleiras
    for region in regions(body):
        if region.kind == 'fence' and not code_language(region.info):
            issues.append(
                f'liña {skipped + region.line}: bloque de código sen linguaxe '
                f'(usar `text` para saídas planas)'
            )
        for n in range(region.line - 1, region.line - 1
                       + body.count('\n', region.start, region.stop - 1) + 1):
            prose[n] = ''

    callout_stack: list[int] = []    # liñas onde abriu cada callout
    unclosed = False
    for n, line in enumerate(prose, 1):
        i = skipped + n
        stripped = line.strip()
        if not stripped:
            continue

        fence = _RE_FENCE.match(line)
        if fence and not unclosed:
            # As vallas pechadas xa non están en prose
            unclosed = True
            issues.append(
                f'liña {i}: bloque de código aberto pero nunca '
                f'pechado (falta {fence.group(1)} de peche)'
            )

        # ── Callouts ───────────────────────────────────────────
        opened = _RE_CALLOUT_OPEN.match(stripped)
        if opened:
            callout_stack.append(i)
            if n < len(lines) and lines[n].strip():
                issues.append(
                    f'liña {i}: callout `{opened.group(1)}'
                    f'{opened.group(2) or opened.group(3)}` sen liña '
                    f'baleira a continuación'
                )
            continue
        if _RE_CALLOUT_CLOSE.match(stripped):
            if callout_stack:
                callout_stack.pop()
            else:
                issues.append(
                    f'liña {i}: `:::` de peche sen callout aberto '
                    f'correspondente'
                )
            continue

    for open_line in callout_stack:
        issues.append(
            f'liña {open_line}: callout aberto pero nunca pechado '
            f'(falta ::: de peche)'
        )

    # ── Cabeceiras ────────────────────────────────────────────
    found = list(headings(body))
    for heading in found:
        if not heading.detached:
            issues.append(
                f'liña {skipped + heading.line}: cabeceira sen liña baleira '
                f'diante: sairá coma texto, cos #'
            )
    h1_lines = [skipped + h.line for h in found if h.level == 1 and h.detached]
    if len(h1_lines) > 1:
        issues.append(
            f'múltiples cabeceiras de nivel 1 (#) nas liñas: '
            f'{", ".join(map(str, h1_lines))} '
            f'(só debe haber un # Título ao inicio)'
        )

    return issues
