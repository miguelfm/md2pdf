"""Liña de ordes: rutas, varios documentos, mensaxes e códigos de saída."""
import contextlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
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

    def test_wildcards_that_the_terminal_does_not_expand(self):
        # Como chegan en Windows desde PowerShell e cmd
        for name in ('U1A10.md', 'U1A2.md', 'outro.txt', '[notas] 1.md'):
            self.write(name)
        result = self.run_cli('U*.md', '[notas]*', 'nada*.md', '-e', 'html')
        self.assertEqual(result.returncode, 0, result.stderr)
        starts = [line.split('📄 ')[1].split(' →')[0]
                  for line in result.stdout.splitlines() if '📄' in line]
        self.assertEqual(starts, ['U1A2.md', 'U1A10.md', '[notas] 1.md'])
        self.assertIn('nada*.md non existe', result.stderr)

    def test_natural_order_and_ignored_files(self):
        for name in ('U1A10', 'U1A2'):
            self.write(f'{name}.md')
        self.write('nota.txt')
        result = self.run_cli('.', 'nota.txt', 'non-esta.md', '-e', 'html')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(result.stdout.index('U1A2.md'), result.stdout.index('U1A10.md'))
        self.assertIn('nota.txt non é un ficheiro .md', result.stderr)
        self.assertIn('non-esta.md non existe', result.stderr)

    def test_output_extension_chooses_the_format(self):
        self.write('a.md')
        for name, start in (('b.docx', b'PK'), ('b.html', b'<!DOCTYPE html>'),
                            ('b.HTM', b'<!DOCTYPE html>'), ('b.tex', b'%')):
            result = self.run_cli('a.md', '-o', name)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((self.root / name).read_bytes().startswith(start), name)

    def test_exit_codes(self):
        self.write('a.md')
        self.write('b.md')
        self.write('mal.md', '# Título\n\n```\nsen linguaxe\n```\n')
        for expected, args in (
            (2, ('a.md', 'b.md', '-o', 'x.pdf')),
            (2, ('a.md', '--ims', 'x.zip', '-o', 'y.zip')),
            (2, ('a.md', '--ims-title', 'Tema')),
            (2, ('a.md', '--jobs', '0')),
            (2, ('a.md', '-o', 'x.txt')),
            (2, ('a.md', '-e', 'docx', '-o', 'x.pdf')),
            (1, ('non-esta.md',)),
            (1, ('mal.md', '--strict', '-e', 'html')),
            (0, ('mal.md', '-e', 'html')),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.run_cli(*args).returncode, expected)
        self.assertFalse((self.root / 'x.pdf').exists())

    def test_not_utf8_and_unwritable_output_are_explained(self):
        (self.root / 'l.md').write_bytes('# Título é\n'.encode('latin-1'))
        self.assertIn('l.md non está en UTF-8', self.run_cli('l.md').stderr)
        self.write('sub/a.md')
        (self.root / 'sub/metadata.yaml').write_bytes('author: Xosé\n'.encode('latin-1'))
        for arguments in (('-e', 'html'), ('--ims', 'x.zip')):
            result = self.run_cli('sub/a.md', *arguments)
            self.assertEqual(result.returncode, 1)
            self.assertIn('metadata.yaml non está en UTF-8', result.stderr)
            self.assertNotIn('Traceback', result.stderr)
        self.write('a.md')
        (self.root / 'cartafol.html').mkdir()
        result = self.run_cli('a.md', '-o', 'cartafol.html', '-e', 'html')
        self.assertEqual(result.returncode, 1)
        self.assertIn('non se pode escribir', result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        (self.root / 'md2pdf_debug').write_text('')     # onde --debug quere un cartafol
        result = self.run_cli('a.md', '--debug', '-e', 'html')
        self.assertEqual(result.returncode, 1)
        self.assertIn('md2pdf_debug', result.stderr)
        self.assertNotIn('Traceback', result.stderr)


@unittest.skipUnless(os.name == 'posix' and shutil.which('pandoc'),
                     'precisa sinais POSIX e pandoc')
class InterruptionTests(unittest.TestCase):
    """Un proceso de -j xa rematou e o outro agarda por un Pandoc que non acaba."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ('bin', 'lento', 'tmp'):
            (self.root / name).mkdir()
        for name in ('a.md', 'lento/b.md'):
            (self.root / name).write_text('# Título\n\nTexto.\n', encoding='utf-8')
        fake = self.root / 'bin/pandoc'
        fake.write_text(f"""#!/bin/sh
case "$PWD $*" in
    *--version*) ;;
    */lento*) echo $$ $PPID > pid.tmp; mv pid.tmp pid; exec sleep 60 ;;
esac
exec {shutil.which('pandoc')} "$@"
""")
        fake.chmod(0o755)

    def start(self):
        """Lanza md2pdf e devolve o proceso, o Pandoc parado e quen o lanzou."""
        process = subprocess.Popen(
            [sys.executable, '-m', 'md2pdf', 'a.md', 'lento/b.md', '-e', 'html', '-j', '2'],
            cwd=self.root, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True,
            # Lanzado de fondo desde un script, herdaría Ctrl+C desactivado
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
            env={**os.environ, 'PYTHONPATH': str(ROOT), 'PYTHONDONTWRITEBYTECODE': '1',
                 'TMPDIR': str(self.root / 'tmp'),
                 'PATH': f'{self.root / "bin"}{os.pathsep}{os.environ["PATH"]}'})
        self.addCleanup(self.kill, process.pid)
        limit = time.monotonic() + 30
        while not ((self.root / 'a.html').exists() and (self.root / 'lento/pid').exists()):
            self.assertLess(time.monotonic(), limit, 'non chegou a arrancar')
            time.sleep(0.02)
        pandoc, worker = map(int, (self.root / 'lento/pid').read_text().split())
        self.addCleanup(self.kill, pandoc)
        return process, pandoc, worker

    @staticmethod
    def kill(pid):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)

    def test_signals_leave_nothing_behind(self):
        for name, code in (('SIGINT', 130), ('SIGTERM', 143)):
            with self.subTest(signal=name):
                process, pandoc, _ = self.start()
                if name == 'SIGINT':            # Ctrl+C chega a todo o grupo
                    os.killpg(process.pid, signal.SIGINT)
                else:
                    process.terminate()
                _, errors = process.communicate(timeout=20)
                self.assertEqual(process.returncode, code)
                self.assertNotIn('Traceback', errors)
                with self.assertRaises(ProcessLookupError):
                    os.kill(pandoc, 0)
                self.assertEqual(list((self.root / 'tmp').iterdir()), [])
                (self.root / 'a.html').unlink()
                (self.root / 'lento/pid').unlink()

    def test_worker_killed_by_the_system_is_explained(self):
        process, _, worker = self.start()
        os.kill(worker, signal.SIGKILL)
        output, errors = process.communicate(timeout=20)
        self.assertEqual(process.returncode, 1)
        self.assertIn('-j', errors)
        self.assertNotIn('Traceback', errors)
        self.assertIn('1 convertidos, ✗ 1 con erros', output)


if __name__ == '__main__':
    unittest.main()
