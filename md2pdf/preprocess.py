"""
preprocess.py — Preprocesamento do Markdown antes de pasalo a Pandoc.

Operacións:
  - Eliminar YAML front matter (xa extraído por metadata.py)
  - Converter callouts "> [!TYPE]" e emojis á sintaxe ":::type" de Pandoc
  - Normalizar os divs e garantir liña baleira tras a súa apertura
  - Converter as cabeceiras subliñadas (Setext) en cabeceiras con #
  - Eliminar separadores --- entre seccións e o índice manual
  - Eliminar numeración manual das cabeceiras
  - Engadir emojis automáticos en cabeceiras (Tarefa, Exercicio…)
  - Pór o # Título de primeiro, onde Pandoc o recoñece como título

Todas actúan só sobre a prosa: os bloques de código e os comentarios apártanse
antes e volven tal cal ao final. A única corrección que levan as vallas é a
linguaxe text cando non teñen ningunha. Os emojis convérteos emoji.lua xa sobre
o documento lido por Pandoc.
"""

import re
import sys
import uuid

from .config import (
    CALLOUT_BLOCKQUOTE_TYPES,
    CALLOUT_EMOJI_MAP,
    HEADING_ADMONITIONS,
)
from .markdown import Region, code_language, find_heading, regions, split_front_matter


# ── Código á parte ────────────────────────────────────────────

_MARK = 'MD2PDFPROTECTED'


class _Vault:
    """Garda o código e os comentarios e deixa no seu sitio unha marca."""

    def __init__(self) -> None:
        self._prefix = _MARK + uuid.uuid4().hex
        self._saved: list[str] = []
        self.fixed = 0          # bloques aos que se lles puxo linguaxe

    def hide(self, text: str) -> str:
        parts, end = [], 0
        for region in regions(text):
            original = text[region.start:region.stop]
            if region.kind == 'fence' and not code_language(region.info):
                original = _as_text(region, original)
                self.fixed += 1
            newline = '\n' if original.endswith('\n') else ''
            # A marca leva a sangría do bloque para seguir na súa lista
            indent = original[:len(original) - len(original.lstrip(' \t'))]
            self._saved.append(original[len(indent):len(original) - len(newline)])
            parts += [text[end:region.start], indent,
                      f'{self._prefix}N{len(self._saved) - 1}E', newline]
            end = region.stop
        return ''.join(parts) + text[end:]

    def restore(self, text: str) -> str:
        pattern = re.compile(self._prefix + r'N(\d+)E')
        # Un bloque dun callout pode levar outra marca dentro
        while pattern.search(text):
            text = pattern.sub(lambda m: self._saved[int(m.group(1))], text)
        return text


def _as_text(region: Region, original: str) -> str:
    """Ponlle a linguaxe text a unha valla que non ten ningunha."""
    opener, newline, rest = original.partition('\n')
    if region.info.startswith('{'):
        # Bloque con atributos pero sen clase: engádese .text e consérvanse o
        # identificador e o resto.
        fixed = region.marker + '{.text ' + region.info[1:].lstrip()
    else:
        fixed = region.marker + 'text'
    return opener[:opener.index(region.marker)] + fixed + newline + rest


# ── Callouts ──────────────────────────────────────────────────

_RE_QUOTE = re.compile(r'^(?P<indent>[ \t]*)>[ ]?(?P<content>.*)$')
# Obsidian admite tamén [!nota]- e [!nota]+ (callouts pregables)
_RE_CALLOUT = re.compile(r'^\s*\[!(?P<type>[\w-]+)\][-+]?(?:\s+(?P<title>.*?))?\s*$')


def _callout_start(content: str) -> tuple[str, list[str]] | None:
    """Tipo e primeiras liñas se a cita empeza coma un callout."""
    match = _RE_CALLOUT.match(content)
    if match:
        kind = CALLOUT_BLOCKQUOTE_TYPES.get(match['type'].upper())
        title = match['title']
        return (kind, [f'**{title}**', ''] if title else []) if kind else None
    text = content.lstrip('> ')
    for emoji, kind in CALLOUT_EMOJI_MAP:
        if text.startswith(emoji):
            first = text[len(emoji):].lstrip()
            return kind, [first] if first else []
    return None


def _convert_callout_blockquotes(lines: list[str]) -> list[str]:
    """
    Converte bloques de callout á sintaxe de divs Pandoc (:::type).

    Soporta dous formatos de entrada:

    1. Sintaxe GitHub/Obsidian:
        > [!NOTE]
        > Texto do callout.

    2. Blockquotes con emoji ao inicio:
        > 💡 **Recomendación:** Texto.

    Saída (para ambos):
        ::: tip

        Texto do callout.

        :::

    De cada liña só se quita o > e un espazo: o resto da sangría pertence ao
    contido, que pode ter listas aniñadas ou código.
    """
    result: list[str] = []
    i = 0
    while i < len(lines):
        quote = _RE_QUOTE.match(lines[i])
        start = _callout_start(quote['content']) if quote else None
        if not start:
            result.append(lines[i])
            i += 1
            continue
        kind, content = start
        indent = quote['indent']
        i += 1
        while i < len(lines) and (line := _RE_QUOTE.match(lines[i])):
            content.append(line['content'])
            i += 1
        block = [f'::: {kind}', '', *content, '', ':::', '']
        result.extend(indent + line if line.strip() else '' for line in block)
    return result


# ── Divs ──────────────────────────────────────────────────────

_RE_DIV_SHORT = re.compile(r'^(\s*:{3,})\s*([\w-]+)\s*\{([^}]*)\}')
_RE_DIV_OPEN = re.compile(r'^\s*:{3,}\s*(?:\{[ \t]*[.#]?[\w-]+|[\w-]+)')


def _normalize_divs(lines: list[str]) -> list[str]:
    """'::: task-box{height=4cm}' pasa a '::: {.task-box height=4cm}', e cada
    apertura leva detrás a liña baleira que precisa Pandoc."""
    result: list[str] = []
    for i, line in enumerate(lines):
        line = _RE_DIV_SHORT.sub(r'\1 {.\2 \3}', line)
        result.append(line)
        if _RE_DIV_OPEN.match(line) and i + 1 < len(lines) and lines[i + 1].strip():
            result.append('')
    return result


# ── Cabeceiras, separadores e índice ──────────────────────────

_RE_UNDERLINE = re.compile(r'^(=+|-+)[ \t]*$')
# Liñas que non poden ser o texto dunha cabeceira subliñada
_RE_NOT_SETEXT = re.compile(
    rf'^(?:\s*$|\s{{4,}}|\s*(?:[#>|<]|:::|\$\$|\[TOC\]|{_MARK}|(?:[-*+]|\d+[.)])\s))')
_RE_NUMBERED = re.compile(r'^(#+)\s+\d+(?:\.\d+)*\.?\s+(.*)')
_RE_TOC_ENTRY = re.compile(r'^\s*(?:\d+\.|[-*+])\s*\[.*\]\(#')
_RE_ADMONITIONS = [(re.compile(rf'\b{re.escape(word)}s?\b'), emoji)
                   for word, emoji in HEADING_ADMONITIONS.items()]


def _setext_to_atx(lines: list[str]) -> list[str]:
    """As cabeceiras subliñadas pasan a # e ##, para que as recoñezan os demais
    pasos; en particular, --- baixo un texto non é un separador."""
    result: list[str] = []
    for line in lines:
        underline = _RE_UNDERLINE.match(line)
        if (underline and result and not _RE_NOT_SETEXT.match(result[-1])
                and (len(result) == 1 or not result[-2].strip())):
            result[-1] = ('#' if line[0] == '=' else '##') + ' ' + result[-1].strip()
            continue
        result.append(line)
    return result


def _heading_emoji(line: str) -> str:
    """Pon a icona das cabeceiras de Tarefa, Exercicio… se aínda non a teñen."""
    match = re.match(r'^(#+\s+)(.*)', line)
    if not match:
        return line
    hashes, text = match.groups()
    prefix = re.sub(r'^[*_]+', '', text)[:5]
    if any(emoji in prefix for _, emoji in _RE_ADMONITIONS):
        return line
    for pattern, emoji in _RE_ADMONITIONS:
        if pattern.search(text):
            return f'{hashes}{emoji} {text}'
    return line


def _clean_prose(lines: list[str]) -> list[str]:
    """Retira índice manual, separadores e numeración das cabeceiras.

    Xestiona calquera tipo de índice:
      - Manual (## Índice + lista de ligazóns)
      - Automático ([TOC] de Typora)
      - Sen índice
    """
    result: list[str] = []
    in_toc = False
    for line in lines:
        stripped = line.strip()
        if stripped == '[TOC]':
            continue
        if stripped.casefold() in ('## índice', '## índice de contidos'):
            in_toc = True
            continue
        if in_toc:
            if not stripped or _RE_TOC_ENTRY.match(line):
                continue
            in_toc = False
        if stripped == '---':
            continue
        line = _RE_NUMBERED.sub(r'\1 \2', line)
        result.append(_heading_emoji(line))
    return result


def _title_first(text: str) -> str:
    """Leva o # Título ao comezo se ten algo diante, como un comentario.

    Pandoc só toma por título unha cabeceira de nivel 1 que abra o documento;
    en calquera outro sitio, LuaLaTeX fallaba con «No \\title given».
    """
    heading = find_heading(text, 1)
    if not heading or heading.first:
        return text
    return (text[heading.start:heading.stop] + '\n\n'
            + text[:heading.start] + text[heading.stop:].lstrip('\n'))


# ── API pública ───────────────────────────────────────────────

def preprocess_md(text: str, engine: str = 'lualatex',
                  callouts: bool = True) -> str:
    """Limpa o Markdown antes de pasalo a Pandoc, sen tocar o código.

    `engine` consérvase na interface: hoxe o resultado é o mesmo para todos os
    motores, porque o que é propio de cada un faise nos filtros Lua.
    """
    _, text = split_front_matter(text)
    vault = _Vault()
    text = vault.hide(text)
    if callouts:
        # O código que ía dentro dunha cita só se ve coma tal ao quitar os >
        text = vault.hide('\n'.join(_convert_callout_blockquotes(text.split('\n'))))
    if vault.fixed:
        what = '1 bloque' if vault.fixed == 1 else f'{vault.fixed} bloques'
        print(f'  ⚠  Auto-fixado: {what} de código sen linguaxe → text', file=sys.stderr)
    lines = _clean_prose(_setext_to_atx(text.split('\n')))
    text = '\n'.join(_normalize_divs(lines))
    return _title_first(vault.restore(text)).rstrip('\n') + '\n'
