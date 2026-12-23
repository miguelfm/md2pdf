"""Auxiliares que deixa LaTeX nunha conversión e aproveita a seguinte.

Neles van o índice e as referencias. Se a edición non os move, unha soa pasada
que parta deles dá o PDF definitivo, e latex-passes.lua aforra as demais.

Gárdase un ficheiro por documento na caché persoal, nunca ao lado do documento.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from .assets import asset_names
from .cache import prune, user_cache
from .config import INSTALL_DIR
from .programs import fingerprint

# Déixao latex-passes.lua cando unha pasada escribe o mesmo que leu. Non se garda:
# con el, na conversión seguinte non se faría ningunha.
_FINAL = 'input.final'
_NOT_SAVED = frozenset({'.tex', '.log', '.pdf', '.final'})


def is_final(directory: Path) -> bool:
    """Se a última pasada escribiu o que leu: o índice e as referencias están ben."""
    return (directory / _FINAL).is_file()


def restore(source: Path, directory: Path) -> bool:
    """Pon en `directory` os da conversión anterior de `source`, se os hai."""
    entry = _entry(source)
    if not entry:
        return False
    try:
        version, files = json.loads(entry.read_text(encoding='utf-8'))
        if version != _version():
            return False
        contents = {directory / name: text.encode('latin-1') for name, text in files.items()}
    except (OSError, ValueError, TypeError, AttributeError):    # non hai, ou está danado
        return False
    for path, content in contents.items():
        path.write_bytes(content)
    return True


def save(source: Path, directory: Path) -> None:
    """Garda os de `directory` para a conversión seguinte de `source`."""
    entry = _entry(source)
    if not entry or not is_final(directory):
        return
    try:
        files = {path.name: path.read_bytes().decode('latin-1')
                 for path in directory.glob('input.*') if path.suffix not in _NOT_SAVED}
        # Levan os títulos do documento: que non os lea outra conta
        entry.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        entry.write_text(json.dumps([_version(), files]), encoding='utf-8')
        prune(entry.parent)
    except OSError:
        pass                    # o PDF xa está; a conversión seguinte irá desde cero


def discard(source: Path) -> None:
    """Borra os de `source`."""
    entry = _entry(source)
    if entry:
        try:
            entry.unlink(missing_ok=True)
        except OSError:
            pass


def _entry(source: Path) -> Path | None:
    """Onde van os de `source`. Un documento temporal non se volve converter."""
    source = source.resolve()
    if source.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        return None
    name = hashlib.sha256(os.fsencode(source)).hexdigest()[:32]
    return user_cache() / 'latex' / f'{name}.json'


def _version() -> str:
    """Cambia ao actualizar md2pdf ou LaTeX."""
    files = [shutil.which('lualatex') or '', *(INSTALL_DIR / name for name in asset_names()),
             *sorted(Path(__file__).parent.rglob('*.py'))]
    return hashlib.sha256(json.dumps([*map(fingerprint, files)]).encode()).hexdigest()
