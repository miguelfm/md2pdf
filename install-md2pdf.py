#!/usr/bin/env python3
"""
install-md2pdf.py — Instala md2pdf para a persoa usuaria, en Linux ou Windows.

Uso:
    python install-md2pdf.py           # Instalar ou actualizar
    python install-md2pdf.py --remove  # Desinstalar

Onde instala:
    Linux    ~/.local/share/md2pdf/, co lanzador ~/.local/bin/md2pdf
    Windows  %LOCALAPPDATA%\md2pdf\, co lanzador md2pdf.cmd

O lanzador usa sempre o Python co que se executa este instalador: para que
atope as bibliotecas dun entorno virtual, hai que instalar desde el.
"""

import sys

if sys.version_info < (3, 10):
    sys.exit('md2pdf precisa Python 3.10 ou posterior; este é o '
             + sys.version.split()[0])

import argparse
import importlib.util
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

try:
    from md2pdf.assets import asset_names
    from md2pdf.diagrams.cache import user_cache
except ImportError as error:
    sys.exit(f'ERRO: falta o paquete md2pdf ao lado do instalador ({error}).\n'
             'Execútao desde unha copia completa do repositorio.')

WINDOWS = sys.platform == 'win32'
PACKAGE_DIR = 'md2pdf'
RUNNER = 'md2pdf_runner.py'
COMMAND = 'md2pdf.cmd'

# Personalización que se copia só se existe
OPTIONAL_FILES = ['reference.docx']

# Ficheiros de versións anteriores que xa non forman parte do proxecto.
LEGACY_FILES = ['drake-jb-pandoc.typ', 'mermaid.lua', 'br.lua']

PROGRAMS = [
    ('pandoc', 'necesario'),
    ('lualatex', 'necesario para PDF'),
    ('mmdc', 'opcional: diagramas Mermaid'),
    ('d2', 'opcional: diagramas D2'),
    ('dot', 'opcional: diagramas Graphviz'),
    ('pdfcrop', 'opcional: recorta os diagramas Graphviz'),
]
MODULES = [
    ('yaml', 'PyYAML', 'opcional: clave diagrams nos metadatos'),
    ('vl_convert', 'vl-convert-python', 'opcional: gráficas Vega-Lite'),
    ('pymupdf', 'PyMuPDF', 'opcional: comproba os diagramas e mide a súa letra'),
    ('PIL', 'Pillow', 'opcional: comproba os diagramas en PNG'),
]


def get_install_dirs() -> tuple[Path, Path]:
    """Devolve (bin_dir, data_dir) segundo o SO."""
    if WINDOWS:
        base = Path(os.environ.get('LOCALAPPDATA',
                                   Path.home() / 'AppData' / 'Local'))
        return base / 'md2pdf', base / 'md2pdf'
    return (Path.home() / '.local' / 'bin',
            Path.home() / '.local' / 'share' / 'md2pdf')


# ── Copia ─────────────────────────────────────────────────────

def _copy_files(source_dir: Path, data_dir: Path) -> None:
    """Instala o paquete e os seus activos.

    Primeiro cópiase todo a un cartafol aparte: se algo falla (disco cheo,
    ficheiro que falta), a versión anterior segue enteira.
    """
    names = asset_names()
    missing = [name for name in names if not (source_dir / name).is_file()]
    if missing:
        sys.exit(f'ERRO: en {source_dir} faltan: {", ".join(missing)}')
    names += [name for name in OPTIONAL_FILES if (source_dir / name).is_file()]

    with tempfile.TemporaryDirectory(prefix='.instalando-', dir=data_dir,
                                     ignore_cleanup_errors=True) as directory:
        staging = Path(directory)
        shutil.copytree(source_dir / PACKAGE_DIR, staging / PACKAGE_DIR,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for name in names:
            shutil.copy2(source_dir / name, staging / name)

        installed = data_dir / PACKAGE_DIR
        if installed.exists():
            installed.rename(staging / 'anterior')
        (staging / PACKAGE_DIR).rename(installed)
        for name in names:
            os.replace(staging / name, data_dir / name)
    print(f'  ✓ Paquete e {len(names)} activos → {data_dir}')


def _remove_files(paths: list[Path]) -> None:
    for path in paths:
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
        else:
            continue
        print(f'  ✓ Eliminado: {path}')


# ── Lanzadores ────────────────────────────────────────────────

def _make_linux_wrapper(bin_dir: Path, data_dir: Path) -> None:
    """Crea o script executábel ~/.local/bin/md2pdf."""
    code = (
        'import sys\n'
        # Con -c, Python busca os módulos primeiro no cartafol actual: un
        # random.py que houbese ao lado do documento executábase.
        'sys.path[:] = filter(None, sys.path)\n'
        f'sys.path.insert(0, {str(data_dir)!r})\n'
        'from md2pdf.__main__ import main\n'
        'main()\n'
    )
    launcher = bin_dir / 'md2pdf'
    launcher.write_text(
        '#!/bin/sh\n# md2pdf — xerado por install-md2pdf.py\nexec '
        + shlex.quote(sys.executable) + ' -c ' + shlex.quote(code) + ' "$@"\n',
        encoding='utf-8')
    launcher.chmod(0o755)
    print(f'  ✓ Lanzador → {launcher}')


def _make_windows_wrapper(source_dir: Path, data_dir: Path) -> None:
    """Crea o lanzador md2pdf.cmd para Windows."""
    runner = data_dir / RUNNER
    shutil.copy2(source_dir / RUNNER, runner)
    line = f'@"{sys.executable}" "{runner}" %*\r\n'
    try:
        # cmd.exe le o ficheiro na codificación da consola, non en UTF-8: con
        # tiles no nome de usuario, non atopaba as rutas.
        content = line.encode('oem' if WINDOWS else 'ascii')
    except UnicodeEncodeError:
        content = ('@chcp 65001 >nul\r\n' + line).encode()
    # write_bytes: write_text cambiaría \r\n por \r\r\n
    (data_dir / COMMAND).write_bytes(content)
    print(f'  ✓ Lanzador → {data_dir / COMMAND}')


def _check_path(bin_dir: Path) -> None:
    """Avisa se bin_dir non está no PATH."""
    def normal(path: str | Path) -> str:
        return os.path.normcase(os.path.normpath(path))

    if normal(bin_dir) in map(normal, os.environ.get('PATH', '').split(os.pathsep)):
        return
    print(f'\n  ⚠ {bin_dir} non está no PATH. Para engadilo:')
    if WINDOWS:
        # Só o PATH da persoa usuaria: $env:PATH mestura nel o do sistema
        print('    $p = [Environment]::GetEnvironmentVariable("PATH", "User")\n'
              f'    [Environment]::SetEnvironmentVariable("PATH", "$p;{bin_dir}", "User")\n'
              '    (en PowerShell; despois abre outro terminal)')
        return
    shell = Path(os.environ.get('SHELL', 'bash')).name
    line = {'fish': 'fish_add_path ~/.local/bin',
            'zsh': 'echo \'export PATH="$HOME/.local/bin:$PATH"\' >> ~/.zshrc'}
    print('    ' + line.get(
        shell, 'echo \'export PATH="$HOME/.local/bin:$PATH"\' >> ~/.bashrc'))


# ── Dependencias ──────────────────────────────────────────────

def _missing_latex_packages(source_dir: Path) -> list[str]:
    """Paquetes que cargan o template e o preámbulo e que TeX non atopa."""
    names = set()
    for source in (*source_dir.glob('md2pdf*.tex'), source_dir / 'md2pdf.latex'):
        for line in source.read_text(encoding='utf-8').splitlines():
            match = re.match(r'\s*\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}', line)
            if match:
                names.update(f'{name.strip()}.sty' for name in match[1].split(','))
    found = subprocess.run(['kpsewhich', *names], capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=30)
    present = {Path(line).name for line in found.stdout.splitlines()}
    return sorted(names - present)


def _check_dependencies(source_dir: Path) -> None:
    print('\n  ── Dependencias ──')
    rows = [(shutil.which(name) is not None, name, use) for name, use in PROGRAMS]
    rows += [(importlib.util.find_spec(module) is not None, name, use)
             for module, name, use in MODULES]
    for found, name, use in rows:
        mark = '✓' if found else '✗' if use.startswith('necesario') else '○'
        print(f'    {mark} {name}' + ('' if found else f'  ({use})'))
    print(f'    Python do lanzador: {sys.executable}')
    if shutil.which('kpsewhich'):
        try:
            missing = _missing_latex_packages(source_dir)
        except (OSError, subprocess.TimeoutExpired):
            return
        if missing:
            print(f'    ✗ Faltan paquetes de LaTeX: {" ".join(missing)}\n'
                  '      Búscaos con: tlmgr search --global --file NOME.sty')


# ── Principal ─────────────────────────────────────────────────

def install() -> None:
    source_dir = Path(__file__).resolve().parent
    bin_dir, data_dir = get_install_dirs()
    print('\n  Instalación de md2pdf\n')
    for directory in (bin_dir, data_dir):
        directory.mkdir(parents=True, exist_ok=True)

    _copy_files(source_dir, data_dir)
    _remove_files([data_dir / name for name in LEGACY_FILES])
    if WINDOWS:
        _make_windows_wrapper(source_dir, data_dir)
    else:
        _make_linux_wrapper(bin_dir, data_dir)
    _check_path(bin_dir)
    _check_dependencies(source_dir)
    print('\n  ✓ Instalación completa. Proba con: md2pdf apuntes.md\n'
          '    Todas as opcións: md2pdf --help\n')


def remove() -> None:
    bin_dir, data_dir = get_install_dirs()
    print('\n  Desinstalación de md2pdf\n')
    launchers = ([data_dir / RUNNER, data_dir / COMMAND] if WINDOWS
                 else [bin_dir / 'md2pdf'])
    _remove_files([*launchers, data_dir / PACKAGE_DIR, user_cache(),
                   *(data_dir / name
                     for name in [*asset_names(), *OPTIONAL_FILES, *LEGACY_FILES])])
    if data_dir.is_dir():
        if any(data_dir.iterdir()):
            print(f'  ○ Consérvase {data_dir}: ten ficheiros que non son de md2pdf')
        else:
            data_dir.rmdir()
    print('\n  ✓ Desinstalación completa.\n')


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        # Unha consola de Windows que non teña ✓ non debe deter a instalación
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
    parser = argparse.ArgumentParser(description='Instalar/desinstalar md2pdf')
    parser.add_argument('--remove', action='store_true', help='Desinstalar md2pdf')
    remove() if parser.parse_args().remove else install()


if __name__ == '__main__':
    main()
