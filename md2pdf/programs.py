"""
programs.py — Programas externos: onde están e como se instalan.

En Windows non abonda co PATH do terminal. O instalador de Graphviz non engade
o seu cartafol, e os dos demais non cambian o PATH dos terminais e editores que
xa estaban abertos: o programa estaba instalado e md2pdf dicía que non.
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import sys
from collections.abc import Iterable
from pathlib import Path

WINDOWS = sys.platform == 'win32'

# Cartafoles nos que quedan os programas que poden non estar no PATH
_USUAL_PLACES = (
    ('dot', 'ProgramFiles', 'Graphviz*/bin'),
    ('lualatex', 'SystemDrive', 'texlive/*/bin/windows'),
    ('mmdc', 'APPDATA', 'npm'),
    ('SumatraPDF', 'ProgramFiles', 'SumatraPDF'),
    ('SumatraPDF', 'LOCALAPPDATA', 'SumatraPDF'),
)

# O que usan o template e o preámbulo e non trae un TeX Live básico. É a mesma
# lista de scripts/windows/common.ps1 e de docs/INSTALL_WINDOWS.md.
LATEX_PACKAGES = (
    'attachfile2', 'booktabs', 'caption', 'embedfile', 'enumitem', 'float',
    'fontawesome5', 'footnotehyper', 'framed', 'fvextra', 'hyphen-english',
    'hyphen-galician', 'hyphen-spanish', 'koma-script', 'lineno', 'lua-ul',
    'luacolor', 'lualatex-math', 'luatexbase', 'microtype', 'multirow',
    'needspace', 'pdfcol', 'pdfcrop', 'polyglossia', 'ragged2e', 'setspace',
    'stix2-otf', 'tcolorbox', 'tikzfill', 'unicode-math', 'upquote', 'xurl',
)

_MANAGERS = {
    'arch': 'sudo pacman -S --needed',
    'debian': 'sudo apt install',
    'fedora': 'sudo dnf install',
    'windows': 'winget install',
}
# Paquetes comprobados en Arch, Debian 13, Ubuntu 24.04 e Fedora 45 limpos
_PACKAGES = {
    'pandoc': {'arch': 'pandoc-cli', 'debian': 'pandoc', 'fedora': 'pandoc-cli',
               'windows': 'JohnMacFarlane.Pandoc'},
    'lualatex': {
        'arch': 'texlive-luatex texlive-latexextra texlive-fontsrecommended '
                'texlive-fontsextra texlive-langspanish texlive-binextra',
        'debian': 'texlive-luatex texlive-latex-extra texlive-fonts-recommended '
                  'texlive-fonts-extra texlive-lang-spanish texlive-extra-utils',
        'fedora': f'texlive-scheme-basic texlive-{{{",".join(LATEX_PACKAGES)}}} '
                  'adobe-source-{sans,serif,code}-pro-fonts',
    },
    'dot': {'arch': 'graphviz', 'debian': 'graphviz', 'fedora': 'graphviz',
            'windows': 'Graphviz.Graphviz'},
    # O D2 de Fedora (0.6) xa non pode facer PNG: baixa Playwright dun enderezo
    # que non existe
    'd2': {'arch': 'd2', 'windows': 'Terrastruct.D2'},
    'mmdc': {'arch': 'mermaid-cli'},
    'npm': {'debian': 'npm', 'fedora': 'nodejs-npm', 'windows': 'OpenJS.NodeJS.LTS'},
    'venv': {'debian': 'python3-venv'},
    # Para as imaxes SVG. En Windows non hai paquete, pero Edge vale igual
    'rsvg-convert': {'arch': 'librsvg', 'debian': 'librsvg2-bin',
                     'fedora': 'librsvg2-tools', 'windows': 'Microsoft.Edge'},
}
_PACKAGES['pdfcrop'] = _PACKAGES['lualatex']

# Onde non hai paquete. Con --prefix, npm non precisa permisos de administración.
# Desde npm 12, sen --allow-scripts instálase mmdc sen o navegador co que debuxa,
# e sen dar erro ningún.
_OTHER_WAYS = {
    'mmdc': f'npm install -g {"" if WINDOWS else "--prefix ~/.local "}'
            '--allow-scripts=puppeteer @mermaid-js/mermaid-cli',
    'd2': 'https://d2lang.com/tour/install',
}


# ── Onde están ────────────────────────────────────────────────

def same_dir(path: str | Path) -> str:
    """Forma na que comparar dúas entradas do PATH."""
    return os.path.normcase(os.path.normpath(str(path).strip('"')))


def registry_path() -> list[str]:
    """PATH que vería un terminal novo de Windows: o do sistema e o da conta."""
    import winreg
    entries: list[str] = []
    for root, name in (
        (winreg.HKEY_LOCAL_MACHINE,
         r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'),
        (winreg.HKEY_CURRENT_USER, 'Environment'),
    ):
        try:
            with winreg.OpenKey(root, name) as key:
                value = winreg.QueryValueEx(key, 'Path')[0]
        except OSError:
            continue
        entries += winreg.ExpandEnvironmentStrings(value).split(os.pathsep)
    return [entry for entry in entries if entry]


def dirs_outside(path: Iterable[str]) -> list[str]:
    """Cartafoles dos programas instalados que non se atopan en `path`."""
    path, found = os.pathsep.join(path), []
    for program, variable, pattern in _USUAL_PLACES:
        base = os.environ.get(variable)
        if base and not shutil.which(program, path=path):
            # Con varias versións, a última
            found += [str(directory)
                      for directory in sorted(Path(base + os.sep).glob(pattern))
                      if shutil.which(program, path=str(directory))][-1:]
    return found


def extend_path() -> None:
    """Engade ao PATH deste proceso os cartafoles de programas que lle falten.

    Hérdano os programas que lanza md2pdf, que tamén chaman a outros: Pandoc a
    LuaLaTeX, e pdfcrop a Ghostscript.
    """
    entries = [entry for entry in os.environ.get('PATH', '').split(os.pathsep) if entry]
    if WINDOWS:
        # Sen isto, Windows busca primeiro no cartafol actual: executábase un
        # pandoc.exe que viñese ao lado do documento.
        os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'
        extra = registry_path()
    else:
        extra = [str(Path.home() / '.local' / 'bin')]
    known = set(map(same_dir, entries))
    entries += [entry for entry in extra if same_dir(entry) not in known]
    if WINDOWS:
        entries += dirs_outside(entries)
    os.environ['PATH'] = os.pathsep.join(entries)


def find_browser() -> str | None:
    """Un Chromium que saiba imprimir sen abrir ventá.

    Primeiro o que instala Mermaid CLI, feito para iso, que arrinca bastante antes.
    """
    cache = Path(os.environ.get('PUPPETEER_CACHE_DIR') or Path.home() / '.cache' / 'puppeteer')
    name = 'chrome-headless-shell'
    found = list(cache.glob(f'{name}/*/*/{name}{".exe" if WINDOWS else ""}'))
    if found:
        # O cartafol de cada un é linux-146.0.7680.153, win64-146.0.7680.153…
        return str(max(found, key=lambda path: [
            int(number) for number in re.findall(r'\d+', path.parts[-3])]))
    if WINDOWS:
        places = (Path(os.environ[variable], program)
                  for program in ('Microsoft/Edge/Application/msedge.exe',
                                  'Google/Chrome/Application/chrome.exe')
                  for variable in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA')
                  if variable in os.environ)
        return next((str(path) for path in places if path.is_file()), None)
    # O de Ubuntu, en Snap, non ve os cartafoles temporais nin os ocultos
    return next((path for path in map(shutil.which, (
        'chromium', 'google-chrome-stable', 'google-chrome', 'microsoft-edge-stable',
        'brave')) if path and not path.startswith('/snap/')), None)


def fingerprint(program: str | Path) -> list[str | int]:
    """Ruta, tamaño e data: identifica unha versión do programa, agás que a
    actualización deixe igual o lanzador."""
    program = Path(program).resolve()
    try:
        stat = program.stat()
    except OSError:
        return [str(program)]
    return [str(program), stat.st_size, stat.st_mtime_ns]


# ── Como se instalan ──────────────────────────────────────────

def _system() -> str:
    """Unha das claves de _MANAGERS, ou '' se non se coñece o sistema."""
    if WINDOWS:
        return 'windows'
    try:
        info = platform.freedesktop_os_release()
    except OSError:
        return ''
    return next((name for name in (info['ID'], *info.get('ID_LIKE', '').split())
                 if name in _MANAGERS), '')


def install_commands(*programs: str) -> list[str]:
    """Ordes que instalan estes programas no sistema actual."""
    system, packages, others = _system(), [], []
    if 'mmdc' in programs and system not in _PACKAGES['mmdc'] and not shutil.which('npm'):
        programs = ('npm', *programs)
    for program in programs:
        package = _PACKAGES.get(program, {}).get(system)
        if package:
            packages.append(package)
        elif program in _OTHER_WAYS:
            others.append(_OTHER_WAYS[program])
        elif WINDOWS:
            others.append('docs/INSTALL_WINDOWS.md')
        else:
            others.append(f'{program}: co xestor de paquetes da túa distribución')
    if packages:
        others.insert(0, ' '.join([_MANAGERS[system], *dict.fromkeys(packages)]))
    return list(dict.fromkeys(others))


def missing_program(name: str) -> str:
    """Mensaxe para cando non se atopa un programa."""
    return f'non se atopa `{name}`. Para instalalo: ' + ' e '.join(install_commands(name))
