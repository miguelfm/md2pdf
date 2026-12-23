"""Instalación, actualización e desinstalación nun cartafol persoal de proba."""
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from md2pdf import programs
from md2pdf.assets import asset_names

ROOT = Path(__file__).resolve().parents[1]
ASSET_SUFFIXES = {'.lua', '.tex', '.latex', '.html', '.css', '.theme', '.xml'}


def load_installer():
    spec = importlib.util.spec_from_file_location('installer', ROOT / 'install-md2pdf.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AssetListTests(unittest.TestCase):
    def test_every_asset_of_the_repository_is_installed(self):
        present = {path.name for path in ROOT.iterdir() if path.suffix in ASSET_SUFFIXES}
        self.assertEqual(set(asset_names()), present)

    def test_latex_packages_are_the_same_everywhere(self):
        script = (ROOT / 'scripts/windows/common.ps1').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/INSTALL_WINDOWS.md').read_text(encoding='utf-8')
        packages = ' '.join(programs.LATEX_PACKAGES)
        self.assertIn(f"$texPackages = '{packages}'", script)
        self.assertIn(f'tlmgr install {packages}\n', guide)

    def test_powershell_scripts_are_ascii(self):
        # Windows PowerShell leos na codificación ANSI do sistema
        for script in (ROOT / 'scripts/windows').glob('*.ps1'):
            self.assertTrue(script.read_bytes().isascii(), script.name)

    def test_the_sample_has_a_block_for_each_renderer(self):
        sample = (ROOT / 'scripts/proba.md').read_text(encoding='utf-8')
        self.assertEqual(sorted(re.findall(r'^```\{\.([\w-]+) caption=', sample, re.M)),
                         sorted(load_installer().DIAGRAM_BLOCKS.values()))

    def test_the_sample_only_has_what_is_installed(self):
        installer, samples = load_installer(), []
        for missing in (set(), {'dot', 'rsvg-convert'}):
            with patch.object(installer.subprocess, 'run') as run, \
                    contextlib.redirect_stdout(io.StringIO()):
                run.return_value = subprocess.CompletedProcess([], 0, stdout='')
                self.assertTrue(installer._try_conversions(ROOT, Path('md2pdf'), missing))
            work = Path(run.call_args.kwargs['cwd'])
            self.addCleanup(shutil.rmtree, work)
            samples.append((work / 'proba.md').read_text(encoding='utf-8'))
        for text in ('](data:image/svg+xml', '{.dot '):
            self.assertEqual([text in sample for sample in samples], [True, False], text)
        self.assertIn('{.d2 ', samples[1])


@unittest.skipIf(sys.platform == 'win32', 'instalación en Linux')
class InstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bin, self.data = self.root / '.local' / 'bin', self.root / "datos d'Ana"
        self.installer = load_installer()
        self.patch(self.installer, 'get_install_dirs', return_value=(self.bin, self.data))
        self.patch(self.installer, 'user_cache', return_value=self.root / 'cache')
        # Sen descargar bibliotecas nin comprobar o LaTeX deste equipo
        self.patch(self.installer, '_missing_modules', return_value=[])
        self.patch(self.installer, '_missing_for_latex', return_value=[])
        self.enter({'HOME': str(self.root), 'SHELL': '/bin/bash'})

    def patch(self, target, name, **options):
        patcher = patch.object(target, name, **options)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def enter(self, variables):
        patcher = patch.dict(os.environ, variables)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_quietly(self, function, *args, **options):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            function(*args, **options)
        return output.getvalue()

    def test_install_update_and_remove(self):
        self.data.mkdir()
        for name in ('br.lua', 'o-meu.theme'):
            (self.data / name).write_text('')
        for _ in range(2):
            self.run_quietly(self.installer.install)
        self.assertEqual({path.name for path in self.data.iterdir()},
                         {*asset_names(), 'md2pdf', 'o-meu.theme'})
        self.assertFalse(list(self.data.rglob('__pycache__')))

        self.run_quietly(self.installer.remove)
        self.assertEqual([path.name for path in self.data.iterdir()], ['o-meu.theme'])
        self.assertEqual(list(self.bin.iterdir()), [])

    def test_failed_update_keeps_the_previous_version(self):
        self.run_quietly(self.installer.install)
        marker = self.data / 'md2pdf' / 'versión anterior'
        marker.write_text('')
        with patch.object(self.installer.shutil, 'copy2', side_effect=OSError('disco cheo')), \
                self.assertRaises(OSError):
            self.run_quietly(self.installer.install)
        self.assertTrue(marker.exists())
        self.assertFalse(list(self.data.glob('.instalando-*')))

    def test_a_new_terminal_finds_md2pdf(self):
        for shell, startup in (('bash', '.bashrc'), ('zsh', '.zshrc'),
                               ('fish', '.config/fish/conf.d/md2pdf.fish')):
            if not shutil.which(shell):
                continue
            with self.subTest(shell=shell):
                program = shutil.which(shell)
                self.enter({'SHELL': program, 'ZDOTDIR': '', 'XDG_CONFIG_HOME': ''})
                file = self.root / startup
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text('# meu, sen salto final')
                for _ in range(2):
                    os.environ['PATH'] = '/usr/bin:/bin'
                    self.run_quietly(self.installer.install)
                self.assertEqual(file.read_text().count('install-md2pdf.py'), 1)
                self.assertTrue(file.read_text().startswith('# meu, sen salto final\n'))
                found = subprocess.run(
                    [program, '-ic', 'command -v md2pdf'], capture_output=True, text=True,
                    env={'HOME': str(self.root), 'PATH': '/usr/bin:/bin', 'TERM': 'dumb'})
                self.assertEqual(found.stdout.strip(), str(self.bin / 'md2pdf'), found.stderr)

    def test_path_is_left_alone_when_it_is_right_or_on_request(self):
        self.run_quietly(self.installer.install, change_path=False)
        self.enter({'PATH': f'{self.bin}{os.pathsep}{os.environ["PATH"]}'})
        self.run_quietly(self.installer.install)
        self.assertFalse((self.root / '.bashrc').exists())

    def test_another_md2pdf_first_in_the_path_is_reported(self):
        other = self.root / 'outro' / 'md2pdf'
        other.parent.mkdir()
        other.write_text('#!/bin/sh\n')
        other.chmod(0o755)
        self.enter({'PATH': os.pathsep.join([str(other.parent), str(self.bin),
                                             os.environ['PATH']])})
        self.assertIn(str(other), self.run_quietly(self.installer.install))

    @unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
    def test_launcher_ignores_the_modules_of_the_current_directory(self):
        self.run_quietly(self.installer.install)
        work = self.root / 'traballo'
        work.mkdir()
        for name in ('json', 'random', 'argparse'):
            (work / f'{name}.py').write_text('raise SystemExit("módulo alleo")')
        for name in ('a', 'b'):
            (work / f'{name}.md').write_text('# Título\n\nTexto\n')
        result = subprocess.run(
            [str(self.bin / 'md2pdf'), 'a.md', 'b.md', '-e', 'html', '--jobs', '2'],
            cwd=work, capture_output=True, text=True,
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((work / 'a.html').exists() and (work / 'b.html').exists())


class PythonTests(unittest.TestCase):
    """O Python do lanzador: este, se ten as bibliotecas; se non, un propio."""

    def choose(self, missing, created=()):
        """`missing` é o que lle falta a cada un; `created`, ao entorno acabado de crear."""
        installer, state = load_installer(), dict(missing)
        with tempfile.TemporaryDirectory() as directory:
            private = installer._python_of(Path(directory) / installer.PRIVATE_ENV)

            def create(_):
                state['propio'] = list(created)

            with patch.object(installer, '_missing_modules', side_effect=lambda python: state[
                    'propio' if Path(python) == private else 'este']), \
                    patch.object(installer, '_create_private_env', side_effect=create) as run:
                chosen = installer._choose_python(Path(directory))
            return 'propio' if chosen == str(private) else 'este', run.called

    def test_this_one_when_nothing_is_missing(self):
        self.assertEqual(self.choose({'este': [], 'propio': ['yaml']}), ('este', False))

    def test_a_private_one_is_created_and_kept(self):
        self.assertEqual(self.choose({'este': ['yaml'], 'propio': ['yaml', 'PIL']}),
                         ('propio', True))
        self.assertEqual(self.choose({'este': ['yaml'], 'propio': []}), ('propio', False))

    def test_this_one_when_the_private_one_cannot_be_created(self):
        every = ['yaml', 'PIL']
        self.assertEqual(self.choose({'este': every, 'propio': every}, every), ('este', True))
        self.assertEqual(self.choose({'este': every, 'propio': every}, ['PIL']),
                         ('propio', True))

    def test_modules_are_looked_for_in_the_given_python(self):
        installer = load_installer()
        with patch.object(installer, 'MODULES', {'json': None, 'non_existe': None}):
            self.assertEqual(installer._missing_modules(sys.executable), ['non_existe'])
            self.assertEqual(installer._missing_modules('/non/hai/python'),
                             ['json', 'non_existe'])


class WindowsLauncherTests(unittest.TestCase):
    def content(self, directory):
        installer = load_installer()
        data = Path(directory)
        with contextlib.redirect_stdout(io.StringIO()):
            installer._make_windows_wrappers(ROOT, data, sys.executable)
        self.assertEqual((data / 'md2pdf_runner.py').read_bytes(),
                         (ROOT / 'md2pdf_runner.py').read_bytes())
        return (data / 'md2pdf.cmd').read_bytes()

    def test_one_line_with_literal_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(
                self.content(directory).decode(),
                f'@"{sys.executable}" "{Path(directory) / "md2pdf_runner.py"}" %*\r\n')

    @unittest.skipIf(sys.platform == 'win32', 'en Windows úsase a ruta curta')
    def test_path_outside_the_console_encoding(self):
        with tempfile.TemporaryDirectory(prefix='María-') as directory:
            first, second, _ = self.content(directory).decode().split('\r\n')
            self.assertEqual(first, '@chcp 65001 >nul')
            self.assertIn('María-', second)

    @unittest.skipUnless(shutil.which('sh'), 'sh non está instalado')
    def test_git_bash_launcher(self):
        with tempfile.TemporaryDirectory(prefix="d'Ana Núñez ") as directory:
            self.content(directory)
            launcher = Path(directory, 'bin', 'md2pdf')
            self.assertNotIn(b'\r', launcher.read_bytes())
            shutil.copytree(ROOT / 'md2pdf', Path(directory, 'md2pdf'))
            result = subprocess.run(['sh', str(launcher), '--help'], capture_output=True,
                                    encoding='utf-8')
        self.assertIn('usage: md2pdf', result.stdout, result.stderr)


if __name__ == '__main__':
    unittest.main()
