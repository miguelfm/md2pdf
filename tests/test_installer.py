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

    def test_windows_package_list_matches_the_guide(self):
        script = (ROOT / 'scripts/windows/01-system.ps1').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/INSTALL_WINDOWS.md').read_text(encoding='utf-8')
        packages = re.search(r"\$packages = '([^']+)'", script).group(1)
        self.assertIn(f'tlmgr install {packages}\n', guide)


@unittest.skipIf(sys.platform == 'win32', 'instalación en Linux')
class InstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bin, self.data = self.root / 'bin', self.root / "datos d'Ana"
        self.installer = load_installer()
        for target, value in (('get_install_dirs', (self.bin, self.data)),
                              ('user_cache', self.root / 'cache')):
            patcher = patch.object(self.installer, target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_quietly(self, function):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            function()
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


class WindowsLauncherTests(unittest.TestCase):
    def content(self, directory):
        installer = load_installer()
        data = Path(directory)
        with contextlib.redirect_stdout(io.StringIO()):
            installer._make_windows_wrapper(ROOT, data)
        self.assertEqual((data / 'md2pdf_runner.py').read_bytes(),
                         (ROOT / 'md2pdf_runner.py').read_bytes())
        return (data / 'md2pdf.cmd').read_bytes()

    def test_one_line_with_literal_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(
                self.content(directory).decode(),
                f'@"{sys.executable}" "{Path(directory) / "md2pdf_runner.py"}" %*\r\n')

    def test_path_outside_the_console_encoding(self):
        with tempfile.TemporaryDirectory(prefix='María-') as directory, \
                patch.object(sys, 'platform', 'linux'):
            first, second, _ = self.content(directory).decode().split('\r\n')
            self.assertEqual(first, '@chcp 65001 >nul')
            self.assertIn('María-', second)


if __name__ == '__main__':
    unittest.main()
