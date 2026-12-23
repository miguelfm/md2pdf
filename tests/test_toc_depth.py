import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / 'md2pdf.latex'


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class TocDepthTests(unittest.TestCase):
    def render(self, depth=None):
        command = ['pandoc', '--standalone', '--to', 'latex',
                   '--template', str(TEMPLATE), '--toc']
        if depth is not None:
            command += ['--toc-depth', str(depth)]
        result = subprocess.run(command, input='# Tema\n\nTexto.\n',
                                text=True, capture_output=True, check=True)
        return result.stdout

    def test_explicit_depth_reaches_latex(self):
        for depth in (1, 2, 3):
            with self.subTest(depth=depth):
                self.assertTrue(
                    r'\setcounter{tocdepth}{' + str(depth) + '}'
                    in self.render(depth), f'profundidade {depth} ausente')

    def test_default_remains_three(self):
        self.assertTrue(r'\setcounter{tocdepth}{3}' in self.render(),
                        'profundidade por defecto ausente')


@unittest.skipUnless(all(shutil.which(tool) for tool in
                       ('pandoc', 'lualatex', 'pdftotext', 'pdfinfo')),
                     'faltan ferramentas de PDF')
class TocPaginationTests(unittest.TestCase):
    def test_short_and_long_indexes_keep_their_content(self):
        def convert(directory, count):
            source = Path(directory) / f'indice-{count}.md'
            source.write_text('# Proba do índice\n\n' + '\n\n'.join(
                f'## Tema {number}\n\nTexto de proba.' for number in range(count)))
            # Un índice que non remata córtao o propio md2pdf
            result = subprocess.run(
                [sys.executable, '-m', 'md2pdf', str(source), '--timeout', '45'],
                cwd=TEMPLATE.parent, capture_output=True, text=True)
            return source.with_suffix('.pdf'), result

        with tempfile.TemporaryDirectory() as temp, ThreadPoolExecutor() as pool:
            jobs = {count: pool.submit(convert, temp, count) for count in (3, 70)}
            for count, job in jobs.items():
                with self.subTest(entries=count):
                    pdf, result = job.result()
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    text = subprocess.check_output(
                        ['pdftotext', '-layout', str(pdf), '-'], text=True)
                    first = text.split('\f')[0]
                    self.assertIn('Proba do índice', first)
                    self.assertIn('Índice', first)
                    self.assertIn('Tema 0', first)
                    self.assertGreaterEqual(text.count(f'Tema {count - 1}'), 2)
                    info = subprocess.check_output(['pdfinfo', str(pdf)], text=True,
                                                   encoding='utf-8', errors='replace')
                    pages = int(info.split('Pages:')[1].splitlines()[0])
                    self.assertLess(pages, 30)


if __name__ == '__main__':
    unittest.main()
