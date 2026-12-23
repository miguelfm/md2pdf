"""Imaxes SVG do documento: convértense a PDF para LaTeX e a PNG para Word."""
import contextlib
import gzip
import io
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote
from xml.etree import ElementTree

from md2pdf import converter, programs, svg
from tests.test_pipeline import PipelineCase, pymupdf

BROWSER = programs.find_browser()
RUN_TOOL = svg.run_tool
FILL = '<rect width="100%" height="100%" fill="#036"/>'


def image(attributes='width="80" height="40"', content=FILL):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'
            f' {attributes}>{content}</svg>')


def png(size):
    """Unha foto vermella, sen Pillow."""
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, size, size), False)
    picture.set_rect(picture.irect, (255, 0, 0))
    return picture.tobytes('png')


class ReadingTests(unittest.TestCase):
    def test_documents_that_may_have_images(self):
        for text in ('![](a.svg)', '![](A.SVG "x")', '![][a]\n\n[a]: b.svgz', '![](data:image/svg+xml,x)',
                     '![a](https://img.shields.io/x)', '![a][b]\n\n[b]: https://img.shields.io/x'):
            self.assertTrue(svg.may_have_images(text), text)
        for text in ('Un texto.', '![](a.png)', '[ligazón](https://example.com)'):
            self.assertFalse(svg.may_have_images(text), text)

    def test_natural_size(self):
        for attributes, size in {
            'width="80" height="40"': (80, 40),
            'width="80px" height="4e1"': (80, 40),
            'width="1in" height="2.54cm"': (96, 96),
            'width="72pt" height="25.4mm"': (96, 96),
            'viewBox="0 0 120 60"': (120, 60),
            'viewBox="-10,-10,120,60" width="100%"': (120, 60),
            'viewBox="0 0 120 60" width="30"': (30, 15),
            'viewBox="0 0 120 60" height="30"': (60, 30),
            'viewBox="0 0 0 60"': (300, 150),
            '': (300, 150),
        }.items():
            measured = svg._natural_size(ElementTree.fromstring(image(attributes)))
            self.assertEqual(tuple(round(side, 3) for side in measured), size, attributes)

    def test_fonts_that_are_not_here_get_a_similar_one(self):
        def completed(text):
            root = ElementTree.fromstring(image(content=text))
            svg._complete_fonts(root)
            return ElementTree.tostring(root, encoding='unicode')

        for names, expected in {
            'Fira Sans': 'Fira Sans, sans-serif', 'Fira Code': 'Fira Code, monospace',
            'Century Schoolbook L': 'Century Schoolbook L, serif',
            'MS Sans Serif': 'MS Sans Serif, sans-serif', 'Arial, serif': 'Arial, serif',
            'var(--letra)': 'var(--letra)',
        }.items():
            self.assertIn(f'font-family="{expected}"', completed(f'<text font-family="{names}"/>'))
            self.assertIn(f'font-family: {expected};', completed(
                f'<text style="font-family: {names}; fill: red"/>'))
        # O nome dunha fonte que vén no SVG non se pode tocar
        css = '@font-face { font-family: Propia; src: url(x) } text { font-family: Propia }'
        self.assertIn(css.replace('Propia }', 'Propia , sans-serif}'),
                      completed(f'<style>{css}</style>'))


@unittest.skipUnless(pymupdf, 'require PyMuPDF')
class ConversionCase(PipelineCase):
    """Cunha caché propia e, se non se di outra cousa, cun navegador fingido."""

    def setUp(self):
        super().setUp()
        self.runs = []
        for target in (patch.object(svg, 'cache_dir', return_value=self.root / 'caché'),
                       patch.object(svg, 'find_browser', return_value='navegador'),
                       patch.object(svg, 'run_tool', side_effect=self.print_page)):
            target.start()
            self.addCleanup(target.stop)
        (self.root / 'caché').mkdir()

    def print_page(self, command, context):
        """O que faría o navegador, cunha páxina toda da cor do primeiro recheo."""
        self.runs.append(context.temp_dir)
        content = (context.temp_dir / 'image.svg').read_text(encoding='utf-8')
        page = (context.temp_dir / 'page.html').read_text(encoding='utf-8')
        width, height = map(float, re.search(r'size: ([\d.]+)px ([\d.]+)px', page).groups())
        with pymupdf.open() as document:
            sheet = document.new_page(width=width * .75, height=height * .75)
            if 'fill="#036"' in content:
                sheet.draw_rect(sheet.rect, fill=(0, .2, .4))
            document.save(context.temp_dir / 'page.pdf')
        return ''

    def write(self, name, content=image()):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def pictures(self, latex):
        """Tamaño, en px, de cada imaxe do LaTeX."""
        sizes = []
        for path in re.findall(r'\\includegraphics(?:\[[^]]*\])*\{([^}]*)\}', latex):
            with pymupdf.open(path) as document:
                rect = document[0].rect
            sizes.append((round(rect.width / .75, 2), round(rect.height / .75, 2)))
        return sizes


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class DocumentTests(ConversionCase):
    def test_every_way_of_placing_an_image(self):
        self.write('a.svg')
        self.write('carpeta con ñ/b c.svg', image('width="30" height="60"'))
        self.write('d.svgz', gzip.compress(image('width="50" height="50"').encode()))
        data = quote(image('width="20" height="10"'))
        latex = self.latex(
            '# T\n\nNa liña ![a](a.svg) e ![b](<carpeta con ñ/b c.svg>).\n\n'
            '![Con pé](a.svg){#fig:a width=50%}\n\n'
            '| A | B |\n|---|---|\n| 1 | ![](d.svgz) |\n\n'
            f'![][ref]\n\n![](data:image/svg+xml,{data})\n\n[ref]: a.svg\n')
        self.assertNotIn('includesvg', latex)
        self.assertEqual(sorted(self.pictures(latex)),
                         [(20, 10), (30, 60), (50, 50), (80, 40), (80, 40), (80, 40)])
        self.assertIn('Con pé', latex)
        self.assertEqual(len(self.runs), 4, 'a mesma imaxe debúxase unha soa vez')

    def test_the_document_goes_on_without_a_bad_image(self):
        self.write('boa.svg')
        self.write('cortada.svg', image()[:-9])
        self.write('branca.svg', image(content=''))
        self.write('sen.svg', '<svg width="9" height="9"/>')
        markdown = ('# T\n\n![Boa](boa.svg) ![Cortada](cortada.svg) ![Branca](branca.svg) '
                    '![Sen](sen.svg) fin\n')
        path, messages = self.convert(markdown, '.tex')
        latex = path.read_text(encoding='utf-8').split(r'\begin{document}')[1]
        self.assertEqual(self.pictures(latex), [(80, 40)])
        # No seu lugar queda a descrición
        words = re.sub(r'\\\w+|[{}\s]+', ' ', latex.split('.pdf}')[1]).split()
        self.assertEqual(words[:4], ['Cortada', 'Branca', 'Sen', 'fin'])
        for expected in ('cortada.svg: non é un SVG correcto', 'branca.svg: non se puido debuxar',
                         'sen.svg: non empeza por <svg xmlns='):
            self.assertIn(expected, messages)
        with self.assertRaisesRegex(AssertionError, '--strict: fallou a conversión das imaxes'):
            self.convert(markdown, '.tex', strict=True)

    def test_word_shows_it_in_its_natural_size(self):
        self.write('a.svg', image('width="96" height="48"'))
        path, _ = self.convert('# T\n\n![](a.svg)\n', '.docx', engine='docx')
        with zipfile.ZipFile(path) as package:
            media = [name for name in package.namelist() if name.startswith('word/media/')]
            document = package.read('word/document.xml').decode()
            width, height = struct.unpack('>II', package.read(media[0])[16:24])
        self.assertEqual([Path(name).suffix for name in media], ['.png'])
        self.assertGreaterEqual(width, svg.MIN_SIDE - 1)
        self.assertAlmostEqual(width / height, 2, delta=.01)
        inch = 914400
        extent = [int(side) for side in re.search(r'wp:extent cx="(\d+)" cy="(\d+)"',
                                                  document).groups()]
        self.assertAlmostEqual(extent[0], inch, delta=inch / 100)
        self.assertAlmostEqual(extent[1], inch / 2, delta=inch / 100)

    def test_a_huge_image_fits_in_memory(self):
        self.write('a.svg', image('width="30000" height="15000"'))
        path, _ = self.convert('# T\n\n![](a.svg)\n', '.docx', engine='docx')
        with zipfile.ZipFile(path) as package:
            name = next(name for name in package.namelist() if name.startswith('word/media/'))
            size = struct.unpack('>II', package.read(name)[16:24])
        self.assertEqual(size, (svg.MAX_PNG_SIDE, svg.MAX_PNG_SIDE // 2))

    def test_html_keeps_the_image(self):
        self.write('a.svg')
        path, _ = self.convert('# T\n\n![](a.svg)\n', '.html', engine='html')
        self.assertIn('data:image/svg+xml', path.read_text(encoding='utf-8'))
        self.assertFalse(self.runs)

    def test_it_is_only_drawn_again_if_it_changes(self):
        self.write('a.svg')
        first = self.latex('# T\n\n![](a.svg)\n')
        self.assertEqual(self.latex('# T\n\n![](a.svg)\n'), first)
        self.assertEqual(len(self.runs), 1)
        self.write('a.svg', image('width="80" height="41"'))
        self.assertEqual(self.pictures(self.latex('# T\n\n![](a.svg)\n')), [(80, 41)])
        self.assertEqual(len(self.runs), 2)
        self.assertFalse(list((self.root / 'caché').glob('render-*')), 'temporais')

    def test_other_documents_are_read_only_once(self):
        with patch.object(converter, '_run_pandoc', wraps=converter._run_pandoc) as pandoc:
            self.latex('# T\n\n![](foto.png) e `a.txt`\n')
            self.assertEqual(pandoc.call_count, 1)

    def test_pictures_inside_the_image(self):
        self.write('fotos/unha foto.png', png(4))
        self.write('fotos/a.svg', image(
            content=FILL + '<image xlink:href="unha%20foto.png" width="9" height="9"/>'
                           '<image href="perdida.png" width="9" height="9"/>'))
        with patch.object(svg, 'store', side_effect=lambda result, output: self.drawn.append(
                (result.parent / 'image.svg').read_text(encoding='utf-8'))):
            self.drawn = []
            _, messages = self.convert('# T\n\n![](fotos/a.svg)\n', '.tex')
        self.assertIn('a.svg: non se atopa perdida.png, que leva dentro', messages)
        self.assertIn('data:image/png;base64,', self.drawn[0])

    def test_addresses_that_are_badly_written(self):
        # urlsplit() non as admite, e un nome tan longo non o admite o sistema
        self.write('a.svg', image(content=f'{FILL}<image href="file://[x/a.png"/>'
                                          f'<image href="{"z" * 400}.png"/>'))
        _, messages = self.convert(
            '# T\n\n![](a.svg) ![Rota](http://[x/b.svg) ![Outra](file://[x/c.svg)\n', '.tex')
        self.assertEqual(len(self.runs), 1)
        self.assertRegex(messages, r'a\.svg: non se atopa file://\[x/a\.png, z+…, que leva dentro')

    @unittest.skipUnless(sys.platform == 'win32', 'rutas de rede de Windows')
    def test_an_image_does_not_reach_other_computers(self):
        # Só con preguntar se existe, Windows xa lle manda a conta ao outro equipo
        targets = ('//alleo/fotos/a.png', r'\\alleo\fotos\a.png', '%5C%5Calleo%5Cfotos%5Ca.png',
                   'file:////alleo/fotos/a.png')
        root = svg._parse(image(content=''.join(
            f'<image href="{target}"/>' for target in targets)).encode())
        with patch.object(Path, 'is_file', autospec=True, return_value=False) as asked:
            self.assertEqual(svg._embed_files(root, Path('C:/apuntes')), list(targets))
        self.assertEqual([call.args[0] for call in asked.call_args_list
                          if 'alleo' in call.args[0].drive], [])

    def test_a_downloaded_image_does_not_read_local_files(self):
        secret = self.write('foto.png', png(4))
        content = image(content=f'{FILL}<image href="{secret.as_uri()}" width="9" height="9"/>')
        self.latex(f'# T\n\n![](data:image/svg+xml,{quote(content)})\n')
        self.assertEqual(len(self.runs), 1)
        with patch.object(svg, '_local_path', wraps=svg._local_path) as local:
            self.latex(f'# T\n\n![](data:image/svg+xml,{quote(content)})\n')
        self.assertTrue(all(call.args[0].startswith('data:') for call in local.call_args_list))


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class DownloadTests(ConversionCase):
    def setUp(self):
        super().setUp()
        answers = {
            '/distintivo': ('image/svg+xml;charset=utf-8', image()),
            '/texto.svg': ('text/plain', image('width="30" height="30"')),
            '/foto': ('image/png', 'non é un SVG'),
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                kind, content = answers.get(self.path, ('text/html', ''))
                self.send_response(200 if content else 404)
                self.send_header('Content-Type', kind)
                self.end_headers()
                self.wfile.write(content.encode())

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.address = f'http://127.0.0.1:{server.server_port}'

    def test_only_svg_images_are_converted(self):
        names = ('distintivo', 'texto.svg', 'foto', 'perdida.svg')
        images = ' '.join(f'![]({self.address}/{name})' for name in names)
        latex = self.latex(f'# T\n\nImaxes {images}\n')
        for name, converted in zip(names, (True, True, False, False)):
            self.assertEqual(f'{self.address}/{name}' not in latex, converted, name)
        self.assertEqual(len(self.runs), 2)


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class ProgramTests(ConversionCase):
    def test_without_programs_it_says_what_to_install(self):
        self.write('a.svg')
        self.write('b.svg')
        with patch.object(svg, 'find_browser', return_value=None), \
                patch.object(svg.shutil, 'which', return_value=None):
            path, messages = self.convert('# T\n\n![Un](a.svg) ![Dous](b.svg)\n', '.tex')
        self.assertIn('2 imaxes sen converter: fai falta un navegador', messages)
        self.assertIn('Para instalalo: ', messages)
        self.assertRegex(path.read_text(encoding='utf-8'), r'Un\}? \{?Dous')

    def test_the_error_of_the_program(self):
        self.write('a.svg')
        with patch.object(svg, 'run_tool', return_value='devolveu 127: falta libnss3.so'):
            _, messages = self.convert('# T\n\n![](a.svg)\n', '.tex')
        self.assertIn('a.svg: devolveu 127: falta libnss3.so', messages)

    @unittest.skipUnless(shutil.which('rsvg-convert'), 'require rsvg-convert')
    def test_rsvg_convert_is_enough(self):
        self.write('a.svg')
        with patch.object(svg, 'find_browser', return_value=None), \
                patch.object(svg, 'run_tool', RUN_TOOL):
            latex = self.latex('# T\n\n![](a.svg)\n')
        self.assertEqual(self.pictures(latex), [(80, 40)])

    @unittest.skipUnless(BROWSER, 'require un navegador')
    def test_a_real_browser(self):
        self.write('a.svg', image(
            'viewBox="0 0 24 24" width="24.5"',
            '<style>:root { --cor: #c00 } rect { fill: var(--cor) }</style>'
            '<rect width="24" height="24"/><foreignObject width="24" height="24">'
            '<p xmlns="http://www.w3.org/1999/xhtml" style="font: 6px sans-serif">Ñandú</p>'
            '</foreignObject>'))
        with patch.object(svg, 'find_browser', return_value=BROWSER), \
                patch.object(svg, 'run_tool', RUN_TOOL):
            latex = self.latex('# T\n\n![](a.svg)\n')
        path, = re.findall(r'\{([^{}]*\.pdf)\}', latex)
        with pymupdf.open(path) as document:
            page, = document
            self.assertEqual([round(side / .75, 1) for side in page.rect.br], [24.5, 24.5])
            self.assertEqual(page.get_text().split(), ['Ñandú'])
            self.assertEqual(page.get_images(), [], 'ten que ser vectorial')
            corner = page.get_pixmap(clip=(0, 16, 2, 18)).pixel(0, 0)
        self.assertEqual([round(level / 51) * 51 for level in corner], [204, 0, 0])


class FindBrowserTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def program(self, path):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('')
        path.chmod(0o755)
        return str(path)

    def find(self, windows, **variables):
        with patch.dict(os.environ, {'PUPPETEER_CACHE_DIR': str(self.root / 'puppeteer'),
                                     **variables}), patch.object(programs, 'WINDOWS', windows):
            return programs.find_browser()

    def test_the_newest_one_of_mermaid(self):
        for version in ('9.0.1', '146.0.7680.153', '131.0.6778.204'):
            newest = self.program(f'puppeteer/chrome-headless-shell/win64-{version}/'
                                  'chrome-headless-shell-win64/chrome-headless-shell.exe')
        self.assertIn('win64-146.', self.find(True))
        self.assertNotEqual(self.find(True), newest)

    def test_edge_comes_with_windows(self):
        folders = {'ProgramFiles': str(self.root / 'pf'), 'LOCALAPPDATA': str(self.root / 'local'),
                   'ProgramFiles(x86)': str(self.root / 'x86')}
        self.assertIsNone(self.find(True, **folders))
        chrome = self.program('pf/Google/Chrome/Application/chrome.exe')
        self.assertEqual(Path(self.find(True, **folders)), Path(chrome))
        edge = self.program('x86/Microsoft/Edge/Application/msedge.exe')
        self.assertEqual(Path(self.find(True, **folders)), Path(edge))

    def test_the_one_of_ubuntu_cannot_see_the_files(self):
        with patch.object(programs.shutil, 'which',
                          lambda name: '/snap/bin/chromium' if name == 'chromium' else None):
            self.assertIsNone(self.find(False))
        with patch.object(programs.shutil, 'which', lambda name: f'/usr/bin/{name}'):
            self.assertEqual(self.find(False), '/usr/bin/chromium')


if __name__ == '__main__':
    unittest.main()
