"""Cartafol persoal de caché: diagramas e imaxes xa debuxados e auxiliares de LaTeX.

Os diagramas estaban antes no cartafol temporal do sistema, cun nome fixo: nun
equipo compartido, outra conta podía crealo antes e deixar os diagramas sen
debuxar ou pór nel o que quixese.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

MAX_AGE_DAYS = 60
_SUFFIXES = frozenset({'.pdf', '.svg', '.png', '.json'})


def user_cache() -> Path:
    """Cartafol de caché de md2pdf, segundo o costume de cada sistema."""
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local'
        return Path(base) / 'md2pdf' / 'cache'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Caches' / 'md2pdf'
    return Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'md2pdf'


def cache_dir(fallback: Path | None = None) -> Path:
    """Cartafol dos diagramas. Se non se pode escribir nel, `fallback`."""
    directory = user_cache() / 'diagrams'
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=directory):
            pass
    except OSError:
        directory = fallback or Path(tempfile.mkdtemp(prefix='md2pdf-'))
    # A ruta real: o Python da Microsoft Store escribe noutro sitio, que os
    # demais programas non ven pola ruta orixinal.
    return directory.resolve()


def store(result: Path, output: Path) -> None:
    """Pon un debuxo na caché.

    Windows non deixa substituír un ficheiro mentres o le outra conversión que
    acaba de debuxar o mesmo; é cousa dun intre.
    """
    for wait in (.05, .1, .2, .4, .8):
        try:
            os.replace(result, output)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(result, output)


def prune(directory: Path) -> None:
    """Retira o que leva dous meses sen usarse e os restos de execucións cortadas."""
    limit = time.time() - MAX_AGE_DAYS * 24 * 3600
    for entry in directory.iterdir():
        temporary = entry.name.startswith('render-')
        try:
            if (temporary or entry.suffix in _SUFFIXES) and entry.stat().st_mtime < limit:
                shutil.rmtree(entry) if temporary else entry.unlink()
        except OSError:
            pass            # xa o retirou outro proceso, ou está en uso
