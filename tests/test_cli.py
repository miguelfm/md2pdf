"""Liña de ordes: rutas, varios documentos, mensaxes e códigos de saída."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('pandoc') and shutil.which('lualatex'),
                     'faltan pandoc ou lualatex')
class CliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, text='# Título\n\nTexto.\n'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, '-m', 'md2pdf', *args], cwd=self.root,
            capture_output=True, text=True, timeout=120,
            env={**os.environ, 'PYTHONPATH': str(ROOT), 'PYTHONDONTWRITEBYTECODE': '1'})

    def test_relative_paths_from_another_directory(self):
        self.write('sub/doc.md', '# Título\n\n![Imaxe](x.svg)\n')
        self.write('sub/x.svg', '<svg xmlns="http://www.w3.org/2000/svg" '
                                'width="9" height="9"/>')
        result = self.run_cli('sub/doc.md', '-o', 'novo/saida.html', '-e', 'html')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('data:image/svg+xml', (self.root / 'novo/saida.html').read_text())
        self.run_cli('sub/doc.md', '-e', 'html')
        self.assertTrue((self.root / 'sub/doc.html').exists())

    def test_several_at_once_keep_the_order_of_their_messages(self):
        names = [f'd{number}' for number in range(1, 6)]
        for name in names:
            self.write(f'{name}.md')
        self.write('d3.md', '# Título\n\n[x](non-existe.txt){.attach}\n')
        result = self.run_cli(*(f'{name}.md' for name in names), '-e', 'html', '-j', '3')
        self.assertEqual(result.returncode, 1)
        starts = [line.split()[1] for line in result.stdout.splitlines() if '📄' in line]
        self.assertEqual(starts, [f'{name}.md' for name in names])
        self.assertIn('4 convertidos, ✗ 1 con erros', result.stdout)
        self.assertIn('non-existe.txt', result.stderr)
        self.assertEqual({path.stem for path in self.root.glob('*.html')},
                         set(names) - {'d3'})

    def test_natural_order_and_ignored_files(self):
        for name in ('U1A10', 'U1A2'):
            self.write(f'{name}.md')
        self.write('nota.txt')
        result = self.run_cli('.', 'nota.txt', 'non-esta.md', '-e', 'html')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(result.stdout.index('U1A2.md'), result.stdout.index('U1A10.md'))
        self.assertIn('nota.txt non é un ficheiro .md', result.stderr)
        self.assertIn('non-esta.md non existe', result.stderr)

    def test_exit_codes(self):
        self.write('a.md')
        self.write('b.md')
        self.write('mal.md', '# Título\n\n```\nsen linguaxe\n```\n')
        for expected, args in (
            (2, ('a.md', 'b.md', '-o', 'x.pdf')),
            (2, ('a.md', '--ims', 'x.zip', '-o', 'y.zip')),
            (2, ('a.md', '--ims-title', 'Tema')),
            (2, ('a.md', '--jobs', '0')),
            (1, ('non-esta.md',)),
            (1, ('mal.md', '--strict', '-e', 'html')),
            (0, ('mal.md', '-e', 'html')),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.run_cli(*args).returncode, expected)
        self.assertFalse((self.root / 'x.pdf').exists())

    def test_not_utf8_and_unwritable_output_are_explained(self):
        (self.root / 'l.md').write_bytes('# Título é\n'.encode('latin-1'))
        self.assertIn('non está en UTF-8', self.run_cli('l.md').stderr)
        self.write('a.md')
        (self.root / 'cartafol.html').mkdir()
        result = self.run_cli('a.md', '-o', 'cartafol.html', '-e', 'html')
        self.assertEqual(result.returncode, 1)
        self.assertIn('non se pode escribir', result.stderr)
        self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
