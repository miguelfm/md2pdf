"""
assets.py — Busca dos activos (templates, filtros Lua, temas…) e verificación
das dependencias externas.

Os activos viven en INSTALL_DIR, o directorio que contén o paquete: a raíz do
repositorio durante o desenvolvemento e ~/.local/share/md2pdf en Linux.
"""

import shutil
import sys
from pathlib import Path

from .config import INSTALL_DIR, TEMPLATE_NAMES, _pandoc_template_dirs

# Os filtros non van aquí: decláraos cada motor na súa lista FILTERS
_BASE_ASSETS = (
    'md2pdf.latex', 'md2pdf-preamble.tex', 'md2pdf-print.tex', 'md2pdf-night.tex',
    'toc-width.tex', 'toc-width.lua', 'md2pdf.html', 'md2pdf.css',
    'drake-jb.theme', 'javadoc.xml',
)


class MissingAssetError(RuntimeError):
    """Falta un ficheiro da instalación sen o que a saída sería incorrecta."""

    def __init__(self, name: str) -> None:
        super().__init__(f'a instalación está incompleta: falta {name} en '
                         f'{INSTALL_DIR}. Volve executar install-md2pdf.py')


def _find_asset(name: str) -> Path | None:
    """Ruta dun activo opcional, ou None se non está instalado."""
    candidate = INSTALL_DIR / name
    return candidate if candidate.exists() else None


def require_asset(name: str) -> Path:
    """Ruta dun activo imprescindible. Saltalo en silencio daría un documento
    sen táboas, callouts ou adxuntos ben compostos."""
    found = _find_asset(name)
    if found is None:
        raise MissingAssetError(name)
    return found


def asset_names() -> list[str]:
    """Todos os ficheiros que acompañan ao paquete: o que copia o instalador."""
    from .engines import docx, html, lualatex       # importan este módulo
    filters = {name for engine in (lualatex, docx, html) for name in engine.FILTERS}
    return [*_BASE_ASSETS, *sorted(filters)]


def find_template(engine: str) -> Path | None:
    """Template Pandoc do motor: o instalado con md2pdf ou, se non, o do
    directorio de templates de Pandoc. DOCX non usa ningún."""
    name = TEMPLATE_NAMES[engine]
    if name is None:
        return None
    found = _find_asset(name)
    if found:
        return found
    return next((directory / name for directory in _pandoc_template_dirs()
                 if (directory / name).exists()), None)


def _find_preamble() -> Path | None:
    """Personalizacións LaTeX que se engaden ao template."""
    return _find_asset('md2pdf-preamble.tex')


def resolve_highlight(highlight: str) -> str:
    """Estilo de resaltado: 'auto' é o tema do proxecto ou, se falta, pygments."""
    if highlight != 'auto':
        # Pandoc execútase desde o cartafol do documento
        path = Path(highlight)
        return str(path.absolute()) if path.is_file() else highlight
    theme = _find_asset('drake-jb.theme')
    return str(theme) if theme else 'pygments'


def check_dependencies(engine: str) -> None:
    """Verifica que Pandoc e o motor están instalados; se non, remata."""
    required = ['pandoc'] + (['lualatex'] if engine == 'lualatex' else [])
    missing = [name for name in required if shutil.which(name) is None]
    if not missing:
        return
    print(f"\n  ERRO: Non se atopan: {', '.join(missing)}\n", file=sys.stderr)
    if engine == 'lualatex':
        print('  Instalación (PDF):\n'
              '    Arch:    sudo pacman -S pandoc-cli texlive-luatex '
              'texlive-latexextra texlive-fontsextra\n'
              '    Windows: Pandoc e TeX Live; ver docs/INSTALL_WINDOWS.md',
              file=sys.stderr)
    else:
        print('  Instalación:\n'
              '    Arch:    sudo pacman -S pandoc-cli\n'
              '    Windows: winget install JohnMacFarlane.Pandoc', file=sys.stderr)
    sys.exit(1)
