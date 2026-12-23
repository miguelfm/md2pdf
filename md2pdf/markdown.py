"""
markdown.py — Lectura da estrutura do Markdown: front matter, vallas e cabeceiras.

É o único sitio no que se decide que é código e que é texto. Antes facíano por
separado o lint, o preprocesador, os diagramas, o paquete IMS e as inxeccións de
LuaLaTeX, cada un coas súas regras, e un «#» ou un «:::» dun exemplo de código
líase unhas veces coma código e outras coma texto do documento.

As regras son as do lector de Pandoc, que é quen interpreta o resultado:
  - o front matter empeza na primeira liña e detrás do --- non hai liña baleira;
  - unha valla péchase co mesmo carácter, polo menos coa mesma lonxitude e sen
    texto detrás; unha valla sen peche non abre ningún bloque;
  - dentro dun elemento de lista a sangría cóntase desde o seu contido;
  - unha cabeceira pegada á liña de texto anterior non é unha cabeceira.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path


def read_text(path: Path) -> str:
    """Contido dun documento ou dun ficheiro de metadatos, en UTF-8."""
    try:
        # utf-8-sig le igual un ficheiro con BOM ou sen el, e elimina a marca
        return path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError as error:
        raise ValueError(f'{path.name} non está en UTF-8 (byte {error.start}); '
                         f'gárdao con esa codificación') from error


# ── Front matter ──────────────────────────────────────────────

_RE_FRONT_MATTER = re.compile(
    r'---[ \t]*\r?\n(?![ \t]*\r?\n)(?P<yaml>.*?)^(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)',
    re.DOTALL | re.MULTILINE,
)
# «clave: valor», «clave:» ou «"clave": valor»
_RE_YAML_KEY = re.compile(r'^["\']?[\w.-]+["\']?[ \t]*:(?=\s|$)', re.MULTILINE)


def split_front_matter(text: str) -> tuple[str | None, str]:
    """Separa o YAML inicial do corpo: (yaml, corpo), ou (None, texto) se non hai.

    Un documento que empeza por unha raia --- non ten front matter: a raia vai
    seguida dunha liña baleira, ou o que hai ata a seguinte raia non ten claves.
    """
    match = _RE_FRONT_MATTER.match(text)
    if not match:
        return None, text
    yaml = match.group('yaml')
    has_content = any(line.strip() and not line.lstrip().startswith('#')
                      for line in yaml.splitlines())
    if has_content and not _RE_YAML_KEY.search(yaml):
        return None, text
    return yaml, text[match.end():]


# ── Vallas e comentarios ──────────────────────────────────────

_RE_LINE = re.compile(r'[^\n]*\n|[^\n]+')
_RE_FENCE_OPEN = re.compile(r'(?P<marker>`{3,}|~{3,})(?P<info>.*)$')
_RE_LIST_MARKER = re.compile(
    r'(?:[-*+]|\(?(?:\d{1,9}|[A-Za-z]|[ivxlcdm]+|[IVXLCDM]+|#|@[\w-]*)[.)]|[:~])'
    r'(?P<gap>[ \t]+)(?=\S)')


@dataclass(frozen=True)
class Region:
    """Parte do documento que non é prosa: código ou un comentario HTML."""
    kind: str          # 'fence', 'indented' ou 'comment'
    start: int         # posición no texto; inclúe a sangría da primeira liña
    stop: int          # despois do salto de liña final
    line: int          # número da primeira liña, desde 1
    indent: str = ''   # espazos que aliñan co contido do bloque
    marker: str = ''   # só nas vallas: ``` ou ~~~, coa súa lonxitude
    info: str = ''     # só nas vallas: linguaxe e atributos
    body: str = ''     # só nas vallas: contido sen a sangría da valla


def _width(text: str) -> int:
    return len(text.expandtabs(4))


def _dedent(line: str, width: int) -> str:
    """Quita ata `width` columnas de sangría."""
    while width > 0 and line[:1] in (' ', '\t'):
        width -= 4 if line[0] == '\t' else 1
        line = line[1:]
    return line


def regions(text: str) -> Iterator[Region]:
    """Percorre o texto e devolve, en orde, as partes que non son prosa."""
    lines = _RE_LINE.findall(text)
    starts, position = [], 0
    for line in lines:
        starts.append(position)
        position += len(line)
    starts.append(position)

    containers: list[int] = []      # columna do contido de cada lista aberta
    after_blank = True
    i = 0
    while i < len(lines):
        clean = lines[i].rstrip('\r\n')
        stripped = clean.lstrip(' \t')
        if not stripped:
            after_blank = True
            i += 1
            continue

        lead = clean[:len(clean) - len(stripped)]
        column = _width(lead)
        # Unha liña con menos sangría pecha a lista, agás se só continúa o
        # parágrafo do elemento.
        if after_blank or _RE_LIST_MARKER.match(stripped) or stripped[0] in '`~':
            while containers and column < containers[-1]:
                containers.pop()
        base = max((c for c in containers if c <= column), default=0)

        if column - base >= 4 and after_blank:
            end = last = i
            while end + 1 < len(lines):
                following = lines[end + 1].rstrip('\r\n')
                if following.strip():
                    if _width(following[:len(following) - len(following.lstrip())]) - base < 4:
                        break
                    last = end + 1
                end += 1
            yield Region('indented', starts[i], starts[last + 1], i + 1, ' ' * column)
            i = last + 1
            after_blank = False
            continue

        # Marcadores de lista: o contido, e as vallas que poida abrir na mesma
        # liña, empezan despois deles.
        offset = len(lead)
        while match := _RE_LIST_MARKER.match(clean, offset):
            if _width(clean[:match.end()]) - _width(clean[:match.start()]) > 8:
                break
            offset = match.end()
            containers.append(_width(clean[:offset]))
        opened_in_item = offset > len(lead)

        opening = _RE_FENCE_OPEN.match(clean, offset)
        if (opening and (opened_in_item or column - base < 4)
                and not (opening['marker'][0] == '`' and '`' in opening['info'])):
            marker = opening['marker']
            fence_column = _width(clean[:offset])
            closing = re.compile(rf'[ \t]*{re.escape(marker[0])}{{{len(marker)},}}[ \t]*$')
            limit = (containers[-1] if containers else 0) + 3
            for j in range(i + 1, len(lines)):
                candidate = lines[j].rstrip('\r\n')
                if closing.match(candidate) and _width(
                        candidate[:len(candidate) - len(candidate.lstrip())]) <= limit:
                    body = ''.join(_dedent(line, fence_column) for line in lines[i + 1:j])
                    yield Region(
                        'fence', starts[i] + (offset if opened_in_item else 0),
                        starts[j + 1], i + 1, ' ' * fence_column, marker,
                        opening['info'].strip(), re.sub(r'\r?\n\Z', '', body))
                    i = j
                    # Detrás empeza un bloque novo, como tras unha liña baleira.
                    after_blank = True
                    break
            else:
                after_blank = False
            i += 1
            continue

        if stripped.startswith('<!--'):
            stop = text.find('-->', starts[i])
            if stop >= 0:
                last = i
                while starts[last + 1] <= stop:
                    last += 1
                yield Region('comment', starts[i], starts[last + 1], i + 1, lead)
                i = last + 1
                after_blank = True
                continue

        after_blank = False
        i += 1


def fences(text: str) -> Iterator[Region]:
    """Os bloques de código con valla, na orde do documento."""
    return (region for region in regions(text) if region.kind == 'fence')


# ── Cabeceiras ────────────────────────────────────────────────

_RE_ATX = re.compile(r'(?P<hashes>#{1,6})[ \t]+(?P<title>\S.*?)[ \t]*\r?$')


@dataclass(frozen=True)
class Heading:
    level: int
    title: str         # Markdown da cabeceira, sen os # nin os atributos
    start: int         # posición da liña
    stop: int          # final da liña, sen o salto
    line: int
    first: bool        # non hai nada diante, agás liñas baleiras
    detached: bool     # empeza bloque: se non, Pandoc léea como texto


def headings(text: str) -> Iterator[Heading]:
    """Cabeceiras ATX (# Título) que están fóra do código e dos comentarios."""
    skip = list(regions(text))
    position, number = 0, 0
    first, block_start = True, True
    for line in _RE_LINE.findall(text):
        number += 1
        start, position = position, position + len(line)
        while skip and skip[0].stop <= start:
            skip.pop(0)
        if skip and skip[0].start < position:
            first, block_start = False, True
            continue
        clean = line.rstrip('\r\n')
        if not clean.strip():
            block_start = True
            continue
        match = _RE_ATX.match(clean)
        if match:
            title = re.sub(r'\s+\{[^{}]*\}$', '', match['title'])
            title = re.sub(r'\s+#+$', '', title)
            yield Heading(len(match['hashes']), title, start, start + len(clean),
                          number, first, block_start)
        first = False
        block_start = bool(match and block_start) or clean.lstrip().startswith(':::')


def find_heading(text: str, level: int) -> Heading | None:
    """Primeira cabeceira dese nivel que Pandoc vai recoñecer como tal."""
    return next((h for h in headings(text) if h.level == level and h.detached), None)


# ── Linguaxe dun bloque ───────────────────────────────────────

# Primeira clase dun bloque de atributos: {.java}, {#id .java}, { .java }
_RE_CLASS = re.compile(r'(?:^\{|\s)\.([\w+-]+)(?=[\s}])')


def code_language(info: str) -> str:
    """
    Linguaxe dun bloque de código a partir do seu texto de información.

    Pandoc admite dúas formas: a curta, ```java, e a de atributos,
    ```{.java #id caption="..."}, na que a linguaxe é a primeira clase.
    Un bloque en bruto, ```{=latex}, leva o seu formato: «=latex».
    Devolve a cadea baleira se non hai linguaxe en ningunha delas.
    """
    info = info.strip()
    if not info:
        return ''
    raw = re.fullmatch(r'\{\s*(=[\w-]+)\s*\}', info)
    if raw:
        return raw.group(1)
    if info.startswith('{'):
        match = _RE_CLASS.search(info)
        return match.group(1) if match else ''
    return re.split(r'[\s{]', info)[0]
