"""
metadata.py — Extracción e carga de metadatos para os documentos.

Soporta dúas fontes de metadatos, que se len coas mesmas regras:
  1. YAML front matter do propio ficheiro .md
  2. Ficheiro YAML externo (metadata.yaml, u3-metadata.yaml…) no mesmo directorio

Non precisa PyYAML: abonda cun subconxunto de YAML, porque aquí só interesan as
claves de primeiro nivel con valores simples. Os mapas aniñados, como diagrams,
leos diagrams/settings.py.
"""

import json
import re
from pathlib import Path

from .markdown import split_front_matter

# Opcións que len os filtros Lua dos metadatos de Pandoc. Hai que pasarllas á
# parte, porque o preprocesamento retira o front matter.
FILTER_KEYS = ('decimal-align', 'terminal-blocks', 'code-keep-lines',
               'keep-with-next', 'code-compact', 'code-compact-threshold')
FILTER_ALIASES = {'terminal-style': 'terminal-blocks', 'compact-code': 'code-compact',
                  'compact-threshold': 'code-compact-threshold'}

# Claves do front matter que usa md2pdf; as demais pertencen ao documento.
KNOWN_KEYS = frozenset({
    'title', 'author', 'keywords', 'subject', 'activity', 'module', 'course',
    'school', 'subtitle', 'serif', 'body-font', 'font-body', 'inline-pill',
    'toc-auto-width', *FILTER_KEYS, *FILTER_ALIASES,
})

_RE_KEY = re.compile(r'''^(["']?)(?P<key>[\w.-]+)\1[ \t]*:(?:[ \t]+(?P<value>.*))?$''')


def _scalar(raw: str) -> str:
    """Texto dun valor YAML simple: sen as comiñas nin o comentario do final.

    Un «#» só abre un comentario entre espazos: «Tema #3» e «C#» quedan enteiros.
    """
    raw = raw.strip()
    if raw[:1] == '"':
        match = re.match(r'"(?:[^"\\]|\\.)*"', raw)
        if match:
            try:
                return json.loads(match.group(0)).strip()
            except ValueError:
                return match.group(0)[1:-1].strip()
    elif raw[:1] == "'":
        match = re.match(r"'(?:[^']|'')*'", raw)
        if match:
            return match.group(0)[1:-1].replace("''", "'").strip()
    text = re.split(r'(?:^|\s)#(?=\s|$)', raw, maxsplit=1)[0].strip()
    # Unha comiña de apertura sen peche non é YAML válido: sobra
    return text.strip('\'"') if text[:1] in ('"', "'") else text


def _split_flow_list(raw: str) -> list[str]:
    """Elementos dunha lista nunha liña: [a, "b, c"]."""
    items = re.findall(r'''\s*("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^,\[\]]+)''', raw)
    return [text for item in items if (text := _scalar(item))]


def parse_metadata(yaml: str) -> dict[str, str]:
    """Claves de primeiro nivel cos seus valores en texto.

    Unha lista queda separada por comas (autores, palabras clave) e un bloque
    > ou | nunha soa liña. As claves baleiras e os mapas aniñados omítense.
    """
    meta: dict[str, str] = {}
    lines = yaml.splitlines()
    i = 0
    while i < len(lines):
        match = _RE_KEY.match(lines[i].rstrip())
        i += 1
        if not match:
            continue
        nested: list[str] = []
        while i < len(lines) and (not lines[i].strip() or lines[i][0] in ' \t'
                                  or re.match(r'-\s', lines[i])):
            if lines[i].strip():
                nested.append(lines[i].strip())
            i += 1
        raw = (match['value'] or '').strip()
        if re.match(r'[|>][+-]?\d*\s*(?:#.*)?$', raw):
            value = ' '.join(nested)
        elif raw.startswith('['):
            value = ', '.join(_split_flow_list(' '.join([raw, *nested])))
        elif not _scalar(raw):
            value = ', '.join(text for item in nested if item.startswith('- ')
                              if (text := _scalar(item[2:])))
        else:
            value = _scalar(' '.join([raw, *nested]))
        if value:
            meta[match['key'].lower()] = value
    # subtitle é alias de activity
    if 'subtitle' in meta:
        subtitle = meta.pop('subtitle')
        meta.setdefault('activity', subtitle)
    return meta


def _extract_md_metadata(text: str) -> dict[str, str]:
    """Metadatos do front matter dun Markdown, só coas claves de KNOWN_KEYS."""
    yaml, _ = split_front_matter(text)
    return {key: value for key, value in parse_metadata(yaml or '').items()
            if key in KNOWN_KEYS}


def _find_metadata_file(md_path: Path) -> Path | None:
    """
    Busca un ficheiro de metadatos YAML no directorio do ficheiro .md.

    Orde de prioridade:
      1. <prefixo-unidade>-metadata.yaml  (ex: u3-metadata.yaml para U3A*.md)
      2. metadata.yaml / metadata.yml xenérico

    Devolve a ruta ao primeiro que exista, ou None.
    """
    prefixes = ['']
    # Ficheiro específico de unidade: u3-metadata.yaml, u4-metadata.yml…
    unit = re.match(r'^(u\d+)', md_path.stem, re.IGNORECASE)
    if unit:
        prefixes.insert(0, unit.group(1).lower() + '-')
    for prefix in prefixes:
        for ext in ('yaml', 'yml'):
            candidate = md_path.parent / f'{prefix}metadata.{ext}'
            if candidate.exists():
                return candidate
    return None


def _load_metadata_file(path: Path) -> dict[str, str]:
    """Le un ficheiro YAML de metadatos."""
    # utf-8-sig le igual un ficheiro con BOM ou sen el, e elimina a marca
    text = path.read_text(encoding='utf-8-sig')
    # O ficheiro pode levar as raias --- dun documento YAML
    yaml, _ = split_front_matter(text)
    return parse_metadata(text if yaml is None else yaml)


def load_metadata(md_path: Path, text: str) -> tuple[dict[str, str], Path | None]:
    """Metadatos dun documento e o ficheiro externo que os completa, se o hai.

    O front matter ten prioridade, clave a clave, sobre o ficheiro externo.
    """
    meta = _extract_md_metadata(text)
    meta_file = _find_metadata_file(md_path)
    if meta_file:
        meta = {**_load_metadata_file(meta_file), **meta}
    return meta, meta_file


def flag(meta: dict[str, str], *keys: str) -> bool | None:
    """Valor lóxico da primeira clave presente; None se non hai ningunha."""
    for key in keys:
        value = meta.get(key, '').lower()
        if value in ('true', 'yes', 'on', '1'):
            return True
        if value in ('false', 'no', 'off', '0'):
            return False
    return None


def filter_options(options, meta: dict[str, str]) -> dict[str, str]:
    """Opcións dos filtros Lua: as dos metadatos e as da liña de ordes."""
    result: dict[str, str] = {}
    for key, value in meta.items():
        key = FILTER_ALIASES.get(key, key)
        if key in FILTER_KEYS:
            switch = flag({key: value}, key)
            # Os números van tal cal: «code-keep-lines: 0» non é un non
            result[key] = (value if switch is None or value.isdigit()
                           and key in ('code-keep-lines', 'code-compact-threshold')
                           else str(switch).lower())
    if not options.decimal_align:
        result['decimal-align'] = 'false'
    if not options.terminal_blocks:
        result['terminal-blocks'] = 'false'
    return result
