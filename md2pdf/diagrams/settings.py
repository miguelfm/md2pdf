"""Valores por defecto dos diagramas: a clave `diagrams` dos metadatos.

É o único dato aniñado que se le dos metadatos, e o único que precisa PyYAML.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..markdown import split_front_matter
from .renderers import RENDERERS

_NAMES = {alias: renderer.name for renderer in RENDERERS
          for alias in (renderer.name, *renderer.languages)}


def load_diagram_defaults(text: str, metadata_file: Path | None = None) -> dict[str, dict]:
    """Opcións por tipo de diagrama; o front matter ten prioridade."""
    sources = [split_front_matter(text)[0] or '']
    if metadata_file:
        sources.insert(0, metadata_file.read_text(encoding='utf-8-sig'))
    defaults: dict[str, dict] = {}
    for source in sources:
        if not re.search(r'^diagrams\s*:', source, re.MULTILINE):
            continue
        for name, options in _read_yaml(source).items():
            if name not in _NAMES or not isinstance(options, dict):
                raise ValueError(f'Configuración de diagramas incorrecta: {name}')
            defaults.setdefault(_NAMES[name], {}).update(options)
    return defaults


def _read_yaml(source: str) -> dict:
    try:
        import yaml
    except ImportError as error:
        raise ValueError('Os metadatos diagrams requiren PyYAML: '
                         'python -m pip install PyYAML') from error
    try:
        document = yaml.safe_load(source)
    except yaml.YAMLError as error:
        raise ValueError(f'YAML de diagramas incorrecto: {error}') from error
    if not isinstance(document, dict):
        raise ValueError('Os metadatos deben ser un mapa YAML')
    config = document.get('diagrams') or {}
    if not isinstance(config, dict):
        raise ValueError('diagrams debe ser un mapa YAML')
    return config
