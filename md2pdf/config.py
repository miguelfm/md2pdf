"""
config.py — Constantes globais e utilidades de configuración.

Non ten dependencias internas; todos os demais módulos importan deste.
"""

import os
import subprocess
import sys
from pathlib import Path


# ── Motores e extensións ──────────────────────────────────────
ENGINES = ('lualatex', 'docx', 'html')
DEFAULT_ENGINE = 'lualatex'

TEMPLATE_NAMES = {
    'lualatex': 'md2pdf.latex',
    'docx':     None,   # DOCX usa reference.docx, non template
    'html':     'md2pdf.html',
}

OUTPUT_EXTENSIONS = {
    'lualatex': '.pdf',
    'docx':     '.docx',
    'html':     '.html',
}

# ── Directorio de instalación ────────────────────────────────
# Os activos (templates, filtros Lua, preamble.tex…) instálanse no directorio
# PAI do paquete md2pdf/.  Durante o desenvolvemento, o PAI é o directorio raíz
# do repositorio, onde tamén están os activos.
#   ~/.local/share/md2pdf/          ← INSTALL_DIR
#     md2pdf/                       ← este paquete
#       config.py                   ← __file__
#     md2pdf.latex
#     auto-table-widths.lua
#     …
INSTALL_DIR: Path = Path(__file__).resolve().parent.parent


# ── Fontes con fallback ───────────────────────────────────────
# Por defecto o corpo do texto é sans-serif (Source Sans 3) para máxima
# lexibilidade en pantalla e coherencia técnica con código e diagramas.
# O modo serif (Source Serif 4) está dispoñible coa opción --serif (ideal para papel).
FONT_CANDIDATES: dict[str, list[str]] = {
    'main':  ['Source Sans 3', 'Source Sans Pro', 'Source Sans'],
    'serif': ['Source Serif 4', 'Source Serif Pro', 'Source Serif'],
    'sans':  ['Source Sans 3', 'Source Sans Pro', 'Source Sans'],
    'mono':  ['Source Code Pro'],
}

_font_cache: dict[tuple[str, ...], str] = {}


def _font_installed(name: str, *options: str) -> bool:
    try:
        result = subprocess.run(
            ['luaotfload-tool', *options, f'--find={name}'],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=60,         # a primeira vez ten que crear o índice de fontes
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    # En Windows, se a ruta do perfil leva tiles, luaotfload-tool non fai nada, e
    # sen dar erro. LuaLaTeX si vai ben, así que a fonte dáse por instalada.
    return 'found!' in result.stdout.lower() or not (result.stdout + result.stderr).strip()


def _detect_font(role: str) -> str:
    """Primeira das fontes candidatas que está instalada no sistema.

    Consúltase o índice de fontes tal como está (--no-reload). Só se non
    aparece ningunha se repite a busca deixando que o rexenere, porque iso
    tarda varios segundos por cada fonte que falta.
    """
    candidates = tuple(FONT_CANDIDATES[role])
    if candidates not in _font_cache:
        _font_cache[candidates] = next(
            (name for options in (['--no-reload'], []) for name in candidates
             if _font_installed(name, *options)),
            candidates[0])
    return _font_cache[candidates]


def missing_fonts() -> list[str]:
    """Fontes do documento das que LuaLaTeX non atopa nin unha alternativa."""
    return [candidates[0] for role, candidates in FONT_CANDIDATES.items()
            if role != 'main' and not _font_installed(_detect_font(role))]


# ── Admonitions automáticos en cabeceiras ────────────────────
# Engade un emoji ao inicio das cabeceiras que coincidan co patrón.
HEADING_ADMONITIONS: dict[str, str] = {
    'Tarefa':    '🎯',
    'Exercicio': '✏️',
    'Reto':      '🏆',
    'Exemplo':   '▶️',
}


# ── Callouts ─────────────────────────────────────────────────
# Conversión de sintaxe GitHub/Obsidian "> [!TYPE]" á sintaxe Pandoc ":::type"
CALLOUT_BLOCKQUOTE_TYPES: dict[str, str] = {
    'NOTE':     'note',
    'NOTA':     'note',
    'TIP':      'tip',
    'CONSELLO': 'consello',
    'WARNING':  'warning',
    'ATENCIÓN': 'warning',
    'ATENCION': 'warning',
    'DANGER':   'danger',
    'PERIGO':   'perigo',
    'INFO':     'info',
    'TASK':     'task',
    'TAREFA':   'task',
    'TASK-BOX': 'task-box',
    'TASKBOX':  'taskbox',
}

# Emojis ao inicio dun blockquote que indican un callout.
# A orde importa: emojis con variante (️) antes da versión simple.
CALLOUT_EMOJI_MAP: list[tuple[str, str]] = [
    ('⚠️',  'warning'),
    ('⚠',   'warning'),
    ('💡',  'tip'),
    ('📘',  'info'),
    ('📝',  'note'),
    ('⛔',  'danger'),
    ('🎯',  'task'),
]


# ── Polyglossia ───────────────────────────────────────────────
# polyglossia usa nomes completos, non códigos ISO 639-1
_POLYGLOSSIA_LANG: dict[str, str] = {
    'gl': 'galician',
    'es': 'spanish',
    'en': 'english',
    'pt': 'portuguese',
    'fr': 'french',
    'de': 'german',
    'it': 'italian',
    'ca': 'catalan',
    'eu': 'basque',
}


def _to_polyglossia(lang: str) -> str:
    """Converte un código de lingua (gl, es-ES) ao nome que usa polyglossia."""
    return _POLYGLOSSIA_LANG.get(lang.lower().replace('_', '-').split('-')[0], lang)


# ── Pandoc ────────────────────────────────────────────────────

_pandoc_version_cache: tuple[int, ...] | None = None


def _pandoc_version() -> tuple[int, ...]:
    """Versión de Pandoc instalada, p. ex. (3, 11). (0,) se non se pode ler."""
    global _pandoc_version_cache
    if _pandoc_version_cache is None:
        try:
            first = subprocess.run(
                ['pandoc', '--version'], capture_output=True, text=True,
                encoding='utf-8', errors='replace', timeout=10,
            ).stdout.splitlines()[0]
            _pandoc_version_cache = tuple(
                int(part) for part in first.split()[1].split('.') if part.isdigit()
            )
        except (FileNotFoundError, subprocess.TimeoutExpired, IndexError, ValueError):
            _pandoc_version_cache = (0,)
    return _pandoc_version_cache


def _pandoc_highlight_flag() -> str:
    """Opción de resaltado: --syntax-highlighting desde Pandoc 3.8, que marca
    --highlight-style como obsoleta."""
    if _pandoc_version() >= (3, 8):
        return '--syntax-highlighting'
    return '--highlight-style'


def _pandoc_math_flag(method: str) -> str:
    """Opción de matemáticas: --math-method=<método> desde Pandoc 3.11, que marca
    --mathml, --mathjax, --katex… como obsoletas."""
    if _pandoc_version() >= (3, 11):
        return f'--math-method={method}'
    return f'--{method}'


def _pandoc_template_dirs() -> list[Path]:
    """Devolve os directorios de templates de Pandoc segundo a plataforma."""
    dirs: list[Path] = []
    if sys.platform == 'win32':
        appdata = os.environ.get('APPDATA', '')
        if appdata:
            dirs.append(Path(appdata) / 'pandoc' / 'templates')
    else:
        dirs.append(Path.home() / '.local' / 'share' / 'pandoc' / 'templates')
        dirs.append(Path.home() / '.pandoc' / 'templates')
    return dirs
