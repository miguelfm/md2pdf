#!/usr/bin/env python3
r"""
install-md2pdf.py — Instala md2pdf para a persoa usuaria, en Linux ou Windows.

Uso:
    python install-md2pdf.py           # Instalar ou actualizar
    python install-md2pdf.py --check   # E comprobalo con conversións reais
    python install-md2pdf.py --remove  # Desinstalar

Onde instala:
    Linux    ~/.local/share/md2pdf/, co lanzador ~/.local/bin/md2pdf
    Windows  %LOCALAPPDATA%\md2pdf\, cos lanzadores md2pdf.cmd (cmd, PowerShell
             e make) e bin\md2pdf (Git Bash)

Engade ao PATH os cartafoles que falten. O lanzador usa o Python co que se
executa este instalador; se lle falta algunha biblioteca, un entorno propio con
todas elas, no cartafol venv da instalación. Os programas (Pandoc, LaTeX,
Graphviz…) non os instala: di con que orde facelo. En Windows instálaos
scripts/windows/02-user.ps1, que tamén executa este instalador.
"""

import sys

if sys.version_info < (3, 10):
    sys.exit('md2pdf precisa Python 3.10 ou posterior; este é o '
             + sys.version.split()[0])

import argparse
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

try:
    from md2pdf.assets import asset_names
    from md2pdf.config import missing_fonts
    from md2pdf.cache import user_cache
    from md2pdf.programs import (WINDOWS, dirs_outside, extend_path, find_browser,
                                 install_commands, registry_path, same_dir)
except ImportError as error:
    sys.exit(f'ERRO: falta o paquete md2pdf ao lado do instalador ({error}).\n'
             'Execútao desde unha copia completa do repositorio.')

PACKAGE_DIR = 'md2pdf'
RUNNER = 'md2pdf_runner.py'
COMMAND = 'md2pdf.cmd'
SH_COMMAND = Path('bin', 'md2pdf')      # aparte: aquí o paquete ten ese nome
PRIVATE_ENV = 'venv'
SAMPLE = Path('scripts', 'proba.md')

# Personalización que se copia só se existe
OPTIONAL_FILES = ['reference.docx']

# Ficheiros de versións anteriores que xa non forman parte do proxecto.
LEGACY_FILES = ['drake-jb-pandoc.typ', 'mermaid.lua', 'br.lua']

PROGRAMS = {
    'pandoc': 'necesario',
    'lualatex': 'necesario para PDF',
    'dot': 'opcional: diagramas Graphviz',
    'pdfcrop': 'opcional: recorta os diagramas Graphviz',
    'd2': 'opcional: diagramas D2',
    'mmdc': 'opcional: diagramas Mermaid',
}
# Módulo: (o que hai que pedirlle a pip, para que serve)
MODULES = {
    'yaml': ('PyYAML', 'opcional: clave diagrams nos metadatos'),
    'vl_convert': ('vl-convert-python>=1.7,<2', 'opcional: gráficas Vega-Lite'),
    'pymupdf': ('PyMuPDF', 'opcional: imaxes SVG e comprobación dos diagramas'),
    'PIL': ('Pillow', 'opcional: comproba os diagramas en PNG'),
}
# Bloque de scripts/proba.md que debuxa cada un
DIAGRAM_BLOCKS = {'dot': 'dot', 'd2': 'd2', 'mmdc': 'mermaid', 'vl_convert': 'vega-lite'}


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


# ── Python ────────────────────────────────────────────────────

def _missing_modules(python: str | Path) -> list[str]:
    """Bibliotecas de MODULES que non ten ese Python; todas, se non arrinca."""
    code = ('import sys\nfrom importlib.util import find_spec\n'
            'print(*(name for name in sys.argv[1:] if not find_spec(name)))')
    try:
        result = subprocess.run([python, '-c', code, *MODULES], capture_output=True,
                                text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return list(MODULES)
    return list(MODULES) if result.returncode else result.stdout.split()


def _create_private_env(directory: Path) -> None:
    """Crea o entorno e instala nel todas as bibliotecas que poida."""
    print('  … Instalando as bibliotecas de Python nun entorno propio')
    created = subprocess.run([sys.executable, '-m', 'venv', '--clear', directory],
                             capture_output=True, text=True, errors='replace')
    if created.returncode:
        shutil.rmtree(directory, ignore_errors=True)
        hint = ('. Instala antes: ' + install_commands('venv')[0]
                if 'python3-venv' in created.stdout else f':\n{created.stderr.strip()}')
        print(f'  ⚠ Non se puido crear o entorno de Python{hint}')
        return
    requirements = [requirement for requirement, _ in MODULES.values()]
    pip = [_python_of(directory), '-m', 'pip', 'install', '--quiet', '--retries=1',
           '--disable-pip-version-check', '--only-binary=:all:']
    if subprocess.run([*pip, *requirements]).returncode:
        # A que non teña versión para este Python non debe deixar sen as demais
        for requirement in requirements:
            subprocess.run([*pip, requirement])


def _python_of(env: Path) -> Path:
    return env / ('Scripts/python.exe' if WINDOWS else 'bin/python')


def _choose_python(data_dir: Path) -> str:
    """Python que usará o lanzador: este mesmo, se ten todas as bibliotecas.

    Se non, un entorno propio dentro da instalación. Así non se toca o Python do
    sistema, que en Linux adoita estar prohibido, e md2pdf segue a funcionar
    aínda que se borre o cartafol desde o que se instalou.
    """
    if not _missing_modules(sys.executable):
        return sys.executable
    private = data_dir / PRIVATE_ENV
    if _missing_modules(_python_of(private)):
        _create_private_env(private)
    return str(min((sys.executable, _python_of(private)),
                   key=lambda python: len(_missing_modules(python))))


# ── Lanzadores ────────────────────────────────────────────────

def _make_linux_wrapper(bin_dir: Path, data_dir: Path, python: str) -> Path:
    """Crea o script executábel ~/.local/bin/md2pdf."""
    # Todo nunha liña: outros scripts len nela o Python e a ruta de md2pdf
    code = '; '.join((
        'import sys',
        # Con -c, Python busca os módulos primeiro no cartafol actual: un
        # random.py que houbese ao lado do documento executábase.
        'sys.path[:] = filter(None, sys.path)',
        f'sys.path.insert(0, {str(data_dir)!r})',
        'from md2pdf.__main__ import main',
        'main()',
    ))
    launcher = bin_dir / 'md2pdf'
    launcher.write_text(
        '#!/bin/sh\n# md2pdf — xerado por install-md2pdf.py\nexec '
        + shlex.quote(python) + ' -c ' + shlex.quote(code) + ' "$@"\n',
        encoding='utf-8')
    launcher.chmod(0o755)
    print(f'  ✓ Lanzador → {launcher}')
    return launcher


def _ascii_path(path: Path) -> Path:
    """Se a ruta leva tiles, a súa forma curta: C:\\Users\\ANANEZ~1\\..."""
    if WINDOWS and not str(path).isascii():
        import ctypes
        short = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetShortPathNameW(str(path.parent), short, len(short)):
            return Path(short.value, path.name)
    return path


def _make_windows_wrappers(source_dir: Path, data_dir: Path, python: str) -> Path:
    """Crea md2pdf.cmd e, para Git Bash, bin/md2pdf. Devolve o primeiro."""
    runner = data_dir / RUNNER
    shutil.copy2(source_dir / RUNNER, runner)
    interpreter, target = _ascii_path(Path(python)), _ascii_path(runner)
    # cmd.exe le o ficheiro na codificación que teña a consola nese momento. Só
    # se non hai rutas curtas se cambia, porque o terminal queda con ela.
    content = f'@"{interpreter}" "{target}" %*\r\n'
    if not content.isascii():
        content = '@chcp 65001 >nul\r\n' + content
    launcher = data_dir / COMMAND
    # write_bytes: write_text cambiaría \r\n por \r\r\n
    launcher.write_bytes(content.encode())

    # Bash non engade .cmd ao nome que se escribe. O seu terminal non é unha
    # consola de Windows, e sen UTF-8 as tiles das mensaxes saían mal.
    command = shlex.join([interpreter.as_posix(), target.as_posix()])
    bash_launcher = data_dir / SH_COMMAND
    bash_launcher.parent.mkdir(exist_ok=True)
    bash_launcher.write_bytes(
        '#!/bin/sh\n# md2pdf para Git Bash — xerado por install-md2pdf.py\n'
        f'export PYTHONUTF8=1\nexec {command} "$@"\n'.encode())
    print(f'  ✓ Lanzadores → {launcher} e {bash_launcher}')
    return launcher


# ── PATH ──────────────────────────────────────────────────────

def _edit_user_path(edit: Callable[[list[str]], list[str]]) -> bool:
    """Cambia en Windows o PATH da conta. Devolve se quedou distinto."""
    import ctypes
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, 'Environment', 0,
                            winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            value, kind = winreg.QueryValueEx(key, 'Path')
        except FileNotFoundError:
            value, kind = '', winreg.REG_EXPAND_SZ
        entries = [entry for entry in value.split(os.pathsep) if entry]
        edited = edit(entries)
        if edited == entries:
            return False
        # Co mesmo tipo: de REG_EXPAND_SZ depende que valla %USERPROFILE%
        winreg.SetValueEx(key, 'Path', 0, kind, os.pathsep.join(edited))
    # Os terminais que se abran desde agora xa o verán
    HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x1A, 2
    ctypes.windll.user32.SendMessageTimeoutW(
        HWND_BROADCAST, WM_SETTINGCHANGE, 0, 'Environment', SMTO_ABORTIFHUNG, 5000, None)
    return True


def _add_to_shell_path() -> Path | None:
    """Engade ~/.local/bin ao PATH no ficheiro de inicio do shell.

    Devolve o ficheiro, ou None se non se coñece ese shell.
    """
    home, shell = Path.home(), Path(os.environ.get('SHELL', '')).name
    line = ('case ":$PATH:" in *":$HOME/.local/bin:"*) ;; '
            '*) export PATH="$HOME/.local/bin:$PATH" ;; esac')
    if shell == 'bash':
        startup = home / '.bashrc'
    elif shell == 'zsh':
        startup = Path(os.environ.get('ZDOTDIR') or home) / '.zshrc'
    elif shell == 'fish':
        config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
        startup = config / 'fish' / 'conf.d' / 'md2pdf.fish'
        line = ('contains -- $HOME/.local/bin $PATH; '
                'or set -gx PATH $HOME/.local/bin $PATH')
    else:
        return None
    content = startup.read_text(encoding='utf-8') if startup.exists() else ''
    if line not in content:
        startup.parent.mkdir(parents=True, exist_ok=True)
        with startup.open('a', encoding='utf-8') as file:
            file.write(('' if content.endswith('\n') or not content else '\n')
                       + f'\n# Engadido por install-md2pdf.py\n{line}\n')
    return startup


def _update_path(launcher: Path, terminal_path: list[str]) -> None:
    """Fai que un terminal novo atope md2pdf e, en Windows, os programas que usa."""
    bin_dir, path = launcher.parent, terminal_path
    known = set(map(same_dir, terminal_path))
    if WINDOWS:
        present = set(map(same_dir, registry_path()))
        wanted = [str(bin_dir), str((bin_dir / SH_COMMAND).parent),
                  *dirs_outside(registry_path())]
        new = [directory for directory in wanted if same_dir(directory) not in present]
        if _edit_user_path(lambda entries: [*entries, *new]):
            print(*(f'  ✓ Engadido ao PATH: {directory}' for directory in new), sep='\n')
        path = registry_path()
    elif same_dir(bin_dir) not in known:
        startup = _add_to_shell_path()
        print(f'  ✓ Engadido ao PATH, en {startup}: {bin_dir}' if startup else
              f'  ⚠ {bin_dir} non está no PATH: engádeo na configuración do teu shell')
        path = [str(bin_dir), *terminal_path]
    if same_dir(bin_dir) not in known:
        print('    Abre outro terminal para usar md2pdf: este ten o PATH anterior')
    found = shutil.which('md2pdf', path=os.pathsep.join(path))
    if found and same_dir(found) != same_dir(launcher):
        print(f'  ⚠ Hai outro md2pdf antes no PATH, e é o que se vai executar: {found}')


# ── Dependencias ──────────────────────────────────────────────

def _missing_latex_files(source_dir: Path) -> list[str]:
    """O que usan o template e o preámbulo e TeX non atopa."""
    # O formato de LaTeX, as matemáticas e a partición de palabras en galego
    names = {'lmroman12-regular.otf', 'STIXTwoMath-Regular.otf', 'loadhyph-gl.tex'}
    for source in (*source_dir.glob('md2pdf*.tex'), source_dir / 'md2pdf.latex'):
        for line in source.read_text(encoding='utf-8').splitlines():
            match = re.match(r'\s*\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}', line)
            if match:
                names.update(f'{name.strip()}.sty' for name in match[1].split(','))
    found = subprocess.run(['kpsewhich', *names], capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=60)
    present = {Path(line).name for line in found.stdout.splitlines()}
    return sorted(names - present)


def _missing_for_latex(source_dir: Path) -> list[str]:
    print('  … Comprobando LaTeX e as súas fontes')
    try:
        # Se hai fontes novas, actualiza o índice; a primeira vez, tarda
        subprocess.run(['luaotfload-tool', '--update'], capture_output=True, timeout=600)
        return [*_missing_latex_files(source_dir), *missing_fonts()]
    except (OSError, subprocess.TimeoutExpired) as error:
        return [str(error)]


def _check_dependencies(source_dir: Path, python: str) -> set[str]:
    """Amosa o que hai e como se instala o que non. Devolve o que falta."""
    programs = [name for name in PROGRAMS if not shutil.which(name)]
    if not find_browser() and not shutil.which('rsvg-convert'):
        programs.append('rsvg-convert')
    modules = _missing_modules(python)
    latex = [] if 'lualatex' in programs else _missing_for_latex(source_dir)

    print('\n  ── Dependencias ──')
    rows = [(name, name, use) for name, use in PROGRAMS.items()]
    rows += [('rsvg-convert', 'navegador ou rsvg-convert', 'opcional: imaxes SVG')]
    rows += [(module, re.split('[<>=]', name)[0], use)
             for module, (name, use) in MODULES.items()]
    for key, name, use in rows:
        found = key not in programs and key not in modules
        mark = '✓' if found else '✗' if use.startswith('necesario') else '○'
        print(f'    {mark} {name}' + ('' if found else f'  ({use})'))
    if latex:
        print(f'    ✗ LaTeX non atopa: {", ".join(latex)}')
    print(f'    Python do lanzador: {python}')

    if programs or latex:
        script = source_dir / 'scripts' / 'windows' / '02-user.ps1'
        commands = ([f'powershell -ExecutionPolicy Bypass -File "{script}"'] if WINDOWS
                    else install_commands(*programs, *(['lualatex'] if latex else [])))
        print('\n  Para instalar o que falta:', *commands, sep='\n    ')
    return {*programs, *modules, *(['latex'] if latex else [])}


def _try_conversions(source_dir: Path, launcher: Path, missing: set[str]) -> bool:
    """Converte aos tres formatos un documento con todo o que está instalado."""
    text = (source_dir / SAMPLE).read_text(encoding='utf-8')
    for name in missing & DIAGRAM_BLOCKS.keys():
        text = re.sub(rf'^```{{\.{DIAGRAM_BLOCKS[name]} .*?^```\n', '', text,
                      flags=re.MULTILINE | re.DOTALL)
    if 'rsvg-convert' in missing:
        text = re.sub(r'^!\[.*\]\(data:image/svg.*\n', '', text, flags=re.MULTILINE)
    work = Path(tempfile.mkdtemp(prefix='md2pdf-proba-'))
    (work / SAMPLE.name).write_text(text, encoding='utf-8')
    print('\n  ── Comprobación ──')
    good = True
    for engine in ('lualatex', 'docx', 'html'):
        if engine == 'lualatex' and 'lualatex' in missing:
            continue
        result = subprocess.run([str(launcher), SAMPLE.name, '--strict', '-e', engine],
                                cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding='utf-8', errors='replace')
        print(*(f'  {line}' for line in result.stdout.splitlines() if line.strip()),
              sep='\n')
        good = good and result.returncode == 0
    print(f'    Os documentos de proba están en {work}')
    return good


# ── Principal ─────────────────────────────────────────────────

def install(check: bool = False, change_path: bool = True) -> bool:
    """Instala ou actualiza. Devolve se md2pdf quedou en condicións de usarse."""
    if WINDOWS and 'WindowsApps' in sys.base_prefix:
        sys.exit('ERRO: este Python é o da Microsoft Store. Garda os ficheiros nun lugar '
                 'que os demais programas\nnon ven, e md2pdf non se atoparía. Instala o '
                 'de python.org: winget install Python.Python.3.14')
    terminal_path = os.environ.get('PATH', '').split(os.pathsep)
    extend_path()
    source_dir = Path(__file__).resolve().parent
    bin_dir, data_dir = get_install_dirs()
    print('\n  Instalación de md2pdf\n')
    for directory in (bin_dir, data_dir):
        directory.mkdir(parents=True, exist_ok=True)

    python = _choose_python(data_dir)
    _copy_files(source_dir, data_dir)
    _remove_files([data_dir / name for name in LEGACY_FILES])
    launcher = (_make_windows_wrappers(source_dir, data_dir, python) if WINDOWS
                else _make_linux_wrapper(bin_dir, data_dir, python))
    if change_path:
        _update_path(launcher, terminal_path)
    missing = _check_dependencies(source_dir, python)

    if 'pandoc' in missing:
        print('\n  ⚠ md2pdf quedou instalado, pero sen Pandoc non pode converter nada.\n')
        return False
    if check and not _try_conversions(source_dir, launcher, missing):
        print('\n  ⚠ md2pdf quedou instalado, pero algunha conversión falla: mira os '
              'erros de arriba.\n')
        return False
    if missing & {'lualatex', 'latex'}:
        print('\n  ✓ Instalación completa para DOCX e HTML. Para PDF falta LaTeX.\n'
              '    Proba con: md2pdf apuntes.md -e html')
    else:
        print('\n  ✓ Instalación completa. Proba con: md2pdf apuntes.md')
    print('    Todas as opcións: md2pdf --help\n')
    return True


def remove() -> None:
    bin_dir, data_dir = get_install_dirs()
    print('\n  Desinstalación de md2pdf\n')
    if WINDOWS:
        sh_dir = (data_dir / SH_COMMAND).parent
        launchers = [data_dir / RUNNER, data_dir / COMMAND, sh_dir]
        ours = {same_dir(data_dir), same_dir(sh_dir)}
        if _edit_user_path(lambda entries: [
                entry for entry in entries
                if same_dir(os.path.expandvars(entry)) not in ours]):
            print('  ✓ Quitado do PATH')
    else:
        launchers = [bin_dir / 'md2pdf']
    _remove_files([*launchers, data_dir / PACKAGE_DIR, data_dir / PRIVATE_ENV, user_cache(),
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
        # Unha consola de Windows que non teña ✓ non debe deter a instalación, e
        # as mensaxes teñen que saír en orde coas de pip e as de md2pdf
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace', line_buffering=True)
    parser = argparse.ArgumentParser(description='Instalar ou desinstalar md2pdf')
    parser.add_argument('--check', action='store_true',
                        help='comprobar a instalación convertendo un documento de proba')
    parser.add_argument('--no-path', action='store_true', help='non cambiar o PATH')
    parser.add_argument('--remove', action='store_true', help='desinstalar md2pdf')
    args = parser.parse_args()
    if args.remove:
        remove()
    else:
        sys.exit(0 if install(args.check, change_path=not args.no_path) else 1)


if __name__ == '__main__':
    main()
