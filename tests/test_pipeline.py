"""A cadea completa: o que ten que saír en cada formato."""
import contextlib
import io
import re
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from md2pdf.config import CALLOUT_BLOCKQUOTE_TYPES, _pandoc_version
from md2pdf.converter import convert_one
from md2pdf.engines import docx, html, lualatex

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = {'lualatex': ROOT / 'md2pdf.latex', 'html': ROOT / 'md2pdf.html', 'docx': None}

try:
    import pymupdf
except ImportError:
    pymupdf = None


class PipelineCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def convert(self, markdown, suffix, engine='lualatex', **options):
        """Devolve a ruta do documento e o que se avisou."""
        source = self.root / 'doc.md'
        source.write_text(markdown, encoding='utf-8')
        output, messages = self.root / f'doc{suffix}', io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(messages):
            success = convert_one(source, output, TEMPLATES[engine], engine=engine, **options)
        self.assertTrue(success, messages.getvalue())
        return output, messages.getvalue()

    def latex(self, markdown, **options):
        """O LaTeX do corpo do documento."""
        path, _ = self.convert(markdown, '.tex', **options)
        return path.read_text(encoding='utf-8').split(r'\begin{document}')[1]


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class LatexTests(PipelineCase):
    def test_small_table_with_line_breaks_keeps_its_natural_width(self):
        latex = self.latex('# T\n\n| A | Prezo <br> (€) |\n|---|--:|\n| un <br> dous | 1 |\n')
        self.assertIn(r'\begin{tabular}{@{}lr@{}}', latex)
        self.assertIn(r'\vtop{\ialign{\strut#\hfil\cr un\cr dous\cr }}', latex)
        self.assertRegex(latex, r'(?s)\\vtop\{\\ialign\{\\strut\\hfil#\\cr .*Prezo\}\\cr')

    def test_paragraph_stays_with_the_figure_it_introduces(self):
        figure = '![Pé](x.png)\n'
        self.assertRegex(self.latex(f'# T\n\nVese aquí:\n\n{figure}'),
                         r'aquí:\{.*\\par\}\\nopagebreak\s+\\begin\{figure\}')
        self.assertNotIn(r'\nopagebreak', self.latex(f'# T\n\nVese aquí.\n\n{figure}'))

    def test_identifiers_are_link_targets(self):
        """Pandoc codifica as tiles; en LaTeX, a imaxe perdía o identificador."""
        elements = {
            'atención': '::: {.note #atención}\n\nNota.\n\n:::\n',
            'tarefa': '::: {.task id="tarefa"}\n\nFai isto.\n\n:::\n',
            'par': ':::: {.columns #par}\n\n::: {.column #dereita}\n\nUn.\n\n:::\n\n::::\n',
            'dereita': '', 'foto': '![](x.png){#foto}\n', 'fig:b': '![](x.png){#fig:b}\n',
            'fig:c': '![Pé](x.png){#fig:c}\n', 'codigo': '```{.java #codigo}\nint a;\n```\n',
        }
        links = ' '.join(f'[x](#{name})' for name in elements)
        latex = self.latex(f'# T\n\n{links} @fig:b\n\n' + '\n'.join(elements.values()))
        # As versións antigas de Pandoc usan \hyperlink e \hypertarget
        links = re.findall(r'\\(hyperref\[|hyperlink\{)([^]}]+)[]}]', latex)
        self.assertEqual(len(links), len(elements) + 1)
        for command, target in links:
            anchor = 'label' if command == 'hyperref[' else 'hypertarget'
            self.assertEqual(latex.count(rf'\{anchor}{{{target}}}'), 1, target)

    def test_image_with_identifier_stays_with_its_paragraph(self):
        latex = self.latex('# T\n\nVese aquí:\n\n![](x.png){#foto}\n')
        self.assertRegex(latex, r'aquí:\{.*\\par\}\\nopagebreak\s+\{.*\\leavevmode\s*'
                                r'(\\protect)?\\(phantomsection\\label|hypertarget)\{foto\}')

    def test_code_without_spaces_longer_than_the_line_can_split(self):
        option = r'\fvset{breaknonspaceingroup=true}'
        self.assertIn(option, self.latex(f'# T\n\n```bash\ncurl {"x" * 80}\n```\n'))
        self.assertNotIn(option, self.latex(f'# T\n\n```bash\n{"composer " * 12}\n```\n'))

    def test_language_comes_from_the_option_the_metadata_or_the_default(self):
        document = '---\nlang: en\n---\n\n# T\n'
        for expected, markdown, options in (
                ('english', document, {}), ('spanish', document, {'lang': 'es-ES'}),
                ('galician', document, {'no_metadata': True}), ('galician', '# T\n', {})):
            path, _ = self.convert(markdown, '.tex', **options)
            text = path.read_text(encoding='utf-8')
            self.assertIn(r'\setmainlanguage{%s}' % expected, text)
            others = re.search(r'\\setotherlanguages\{(.*)\}', text).group(1)
            self.assertNotIn(expected, others)

    def test_index_is_left_out_when_it_would_be_empty(self):
        for markdown, expected in (('# T\n\nTexto.\n', False), ('# T\n\n## Sección\n', True)):
            path, _ = self.convert(markdown, '.tex')
            text = path.read_text(encoding='utf-8')
            self.assertEqual(r'\tableofcontents' in text.split(r'\begin{document}')[1], expected)


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class OtherFormatsTests(PipelineCase):
    def test_docx_numbers_figures_and_tables_and_resolves_references(self):
        path, messages = self.convert(
            '# T\n\nVer @fig:a, @Tbl:b e @fig:nada.\n\n![Pé](x.svg){#fig:a}\n\n'
            '| A |\n|---|\n| 1 |\n\n: Datos {#tbl:b}\n', '.docx', 'docx')
        text = subprocess.run(['pandoc', '-t', 'plain', '--wrap=none', str(path)],
                              capture_output=True, text=True, check=True).stdout
        self.assertIn('Ver figura 1, Táboa 1 e @fig:nada.', text)
        self.assertIn('Figura 1. Pé', text)
        self.assertIn('Táboa 1. Datos', text)
        self.assertIn('referencia sen destino: @fig:nada', messages)
        if _pandoc_version() >= (3, 8):         # idioma do corrector de Word
            with zipfile.ZipFile(path) as docx:
                self.assertIn('<w:lang w:val="gl"', docx.read('word/styles.xml').decode())

    def test_docx_table_of_contents_title(self):
        path, _ = self.convert('# T\n\n## Sección\n', '.docx', 'docx')
        with zipfile.ZipFile(path) as docx:
            self.assertIn('>Índice</w:t>', docx.read('word/document.xml').decode())

    def test_missing_attachment_is_explained_without_internals(self):
        with self.assertRaises(self.failureException) as failure:
            self.convert('# T\n\n[x](nada.txt){.attach}\n', '.html', 'html')
        self.assertIn('non existe o ficheiro adxunto nada.txt', str(failure.exception))
        self.assertNotIn('.lua', str(failure.exception))

    def test_quotes_in_metadata_do_not_break_the_html(self):
        path, _ = self.convert('---\nsubject: Un "tema" & <outro>\nkeywords: [a, "b \\"c\\""]\n'
                               '---\n\n# T\n', '.html', 'html')
        html = path.read_text(encoding='utf-8')
        self.assertIn('content="Un &quot;tema&quot; &amp; &lt;outro&gt;"', html)
        self.assertIn('content="a, b &quot;c&quot;"', html)

    def test_filters_do_not_depend_on_the_system_encoding(self):
        # En Windows, lower() estragaba «Táboa». A ruta tamén pode levar acentos
        directory = self.root / 'Núñez'
        directory.mkdir()
        probe = directory / 'proba.lua'
        probe.write_text("""
            local changed = 0
            for byte = 128, 255 do
              local char = string.char(byte)
              if char:lower() ~= char or char:find('[%w%s%p]') then changed = changed + 1 end
            end
            io.stderr:write(changed)
            """, encoding='utf-8')
        for engine in (lualatex, docx, html):
            with self.subTest(engine.__name__):
                self.assertEqual(engine.FILTERS[0], 'locale.lua')
                first = shutil.copy(ROOT / engine.FILTERS[0], directory)
                result = subprocess.run(['pandoc', '-t', 'native', '-L', first, '-L', probe],
                                        input=b'', capture_output=True)
                self.assertEqual((result.returncode, result.stderr), (0, b'0'))

    def test_every_callout_name_works_in_the_three_formats(self):
        names = sorted({*CALLOUT_BLOCKQUOTE_TYPES.values(), 'nota', 'atención', 'Atención',
                        'atencion', 'perigo', 'tarefa', 'NOTE'})
        document = '# T\n\n' + '\n'.join(f'::: {{.{name}}}\nAviso {name}\n:::\n' for name in names)
        self.assertEqual(self.latex(document).count(r'\begin{tcolorbox}'), len(names))
        html, _ = self.convert(document, '.html', 'html')
        self.assertEqual(html.read_text(encoding='utf-8').count('class="callout-title"'),
                         len(names))
        docx, _ = self.convert(document, '.docx', 'docx')
        with zipfile.ZipFile(docx) as archive:
            body = archive.read('word/document.xml').decode()
        # A etiqueta de cada un vai en negra e no estilo Callout
        self.assertEqual(len(re.findall(r'w:val="Callout" ?/></w:pPr><w:r><w:rPr>'
                                        r'(?:(?!</w:rPr>).)*<w:b ', body)), len(names))


@unittest.skipUnless(shutil.which('lualatex') and pymupdf, 'faltan lualatex ou PyMuPDF')
class PdfTests(PipelineCase):
    def test_task_lists_and_special_characters_compile(self):
        path, _ = self.convert('# T\n\n- [ ] pendente 50% & $a_1$ #1\n- [x] feito ~ ^ \\ {}\n',
                               '.pdf')
        text = pymupdf.open(path)[0].get_text()
        self.assertIn('pendente 50%', text)
        self.assertIn('feito', text)

    def test_content_that_does_not_fit_is_split_or_reported(self):
        cells = iter(range(1000))
        def rubric(rows, prefix=''):
            lines = ['| Criterio | Moi ben | Ben | Regular | Mal |', '|---|---|---|---|---|']
            lines += ['| ' + ' | '.join(['Criterio'] + [
                f'{"palabra explicada " * 18}fin{next(cells)}.' for _ in range(4)]) + ' |'
                for _ in range(rows)]
            return '\n'.join(prefix + line for line in lines)
        def listing(prefix, lines, words):
            return '\n'.join(prefix + line for line in (
                '```bash', *(f'echo {"palabra " * words}fin{next(cells)}.' for _ in range(lines)),
                '```'))
        items = [f'- fin{next(cells)}.' for _ in range(60)]
        line = '+----------+----------+\n'
        grid = line + '| Tema     | Puntos   |\n' + line.replace('-', '=') + line.join(
            ''.join(f'| {"T" if not n else "":<8} | {item:<8} |\n'
                    for n, item in enumerate(items[start:start + 15]))
            for start in range(0, 60, 15)) + line
        token = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9' * 4
        path, messages = self.convert(
            f'# T\n\n## Curta\n\n{rubric(5)}\n\n## Longa\n\n{rubric(8)}\n\n'
            f'> [!NOTE]\n> Nota\n>\n{rubric(5, "> ")}\n\n- Lista:\n\n{rubric(5, "  ")}\n\n'
            f'> [!TIP]\n> Solución\n>\n{listing("> ", 60, 1)}\n\n{listing("", 9, 60)}\n\n'
            f'{grid}\n'
            f'Un token: `{token}`.\n\n```bash\ncurl {token}\n```\n\n'
            # Texto xirado: LaTeX compono á dereita, onde non cabería
            '```{=latex}\n\\hfill\\rotatebox{90}{' + 'etiqueta ' * 9 + '}\n```\n', '.pdf')
        self.assertNotIn('papel', messages)
        with pymupdf.open(path) as pdf:
            text = ''.join(page.get_text() for page in pdf)
        found = re.findall(r'fin(\d+)\.', re.sub(r'[\s↪]+', '', text))
        self.assertEqual({int(n) for n in found}, set(range(next(cells))))

        if _pandoc_version() < (3, 1, 11):
            return      # non reenvía os avisos de LaTeX
        formula = '# T\n\n$$ ' + ' + '.join(f'a_{{{n}}}' for n in range(60)) + ' $$\n'
        self.assertIn('na páxina 1 hai contido que sae do papel',
                      self.convert(formula, '.pdf', toc=False)[1])
        with self.assertRaisesRegex(self.failureException, '--strict: hai contido'):
            self.convert(formula, '.pdf', toc=False, strict=True)

    def test_tall_figure_leaves_room_for_its_caption(self):
        pymupdf.Pixmap(pymupdf.csGRAY, (0, 0, 100, 400), 0).save(self.root / 'alta.png')
        paragraph = 'Un parágrafo de recheo que ocupa algo máis dunha liña. ' * 6 + '\n\n'
        path, _ = self.convert('# T\n\n' + paragraph * 3 + '![Pé longo](alta.png)\n\n'
                               + paragraph * 40, '.pdf')
        bottoms = []
        for page in pymupdf.open(path):
            lines = [line['bbox'][3] for block in page.get_text('dict')['blocks']
                     for line in block.get('lines', []) if line['bbox'][3] < page.rect.height - 45]
            bottoms.append(max(lines))
            for caption in page.search_for('Pé longo'):
                image = page.get_image_rects(page.get_images()[0][0])[0]
                self.assertLess(image.y1, caption.y0)
                self.assertLess(caption.y1, page.rect.height - 45)
                figure_page = page.number
        # A páxina que segue á figura énchese coma as demais
        self.assertAlmostEqual(bottoms[figure_page + 1], bottoms[figure_page + 2], delta=20)

    def test_tall_image_shares_the_page_with_its_paragraph(self):
        pymupdf.Pixmap(pymupdf.csGRAY, (0, 0, 100, 400), 0).save(self.root / 'alta.png')
        images = ['![](alta.png)', '![](alta.png){#foto}', '![](alta.png){width=40%}',
                  '![Pé](alta.png)', f'![{"Pé moi longo. " * 40}](alta.png)']
        path, messages = self.convert('# T\n\n' + '\n\n'.join(
            f'Antes.\n\n{"Un texto que ocupa tres liñas. " * 7}Imaxe{n}:\n\n{image}'
            for n, image in enumerate(images)), '.pdf')
        self.assertNotIn('papel', messages)
        pages = {n: page for page in pymupdf.open(path)
                 for n in re.findall(r'Imaxe(\d):', page.get_text())}
        self.assertEqual(len(pages), len(images))
        for n, page in pages.items():
            with self.subTest(imaxe=images[int(n)][:30]):
                image, = page.get_image_info()
                lines = [line['bbox'] for block in page.get_text('dict')['blocks']
                         for line in block.get('lines', [])]
                above = {round(line[3]) for line in lines if line[3] <= image['bbox'][1] + 2}
                self.assertGreaterEqual(len(above), 2)      # sen liñas soltas
                bottom = max(line[3] for line in lines if 'Pé' in page.get_textbox(line)
                             ) if 'Pé' in page.get_text() else image['bbox'][3]
                self.assertLess(bottom, page.rect.height - 43)

    def test_wide_image_glued_to_text_goes_to_the_next_line(self):
        """TeX prefería saír da páxina antes que deixar unha liña tan curta."""
        for name, size in (('ancha', (900, 100)), ('icona', (16, 16))):
            pymupdf.Pixmap(pymupdf.csGRAY, (0, 0, *size), 0).save(self.root / f'{name}.png')
        wide = '![](ancha.png)'
        path, messages = self.convert(
            f'# T\n\nVese aquí:\n{wide}\n\n- Punto: [{wide}](https://example.org)\n\n'
            f'{wide} {wide}\n\n'
            # Estas caben onde están
            f'Preme ![](icona.png) na foto: {wide}{{width=60%}}\n\n'
            f'{wide}{{width=50%}} {wide}{{width=50%}}\n', '.pdf', toc=False)
        self.assertNotIn('papel', messages)
        page, = pymupdf.open(path)
        glued, item, one, two, icon, photo, left, right = (
            pymupdf.Rect(image['bbox']) for image in page.get_image_info())
        for text, image in (('Vese aquí:', glued), ('Punto:', item)):
            line = page.search_for(text)[0]
            self.assertLess(line.y1 - 2, image.y0, text)
            self.assertLess(image.y0, line.y1 + 8, text)        # sen liña baleira
            self.assertLess(image.x1, page.rect.width - 62, text)
        self.assertAlmostEqual(two.y0 - one.y1, 5, delta=1)
        word = page.search_for('Preme')[0]
        for image in (icon, photo):
            self.assertGreater(image.x0, word.x1)
            self.assertTrue(word.y0 < image.y1 < word.y1, image)
        self.assertAlmostEqual(left.y1, right.y1, places=1)

    @unittest.skipIf(_pandoc_version() < (3, 1, 11), 'Pandoc non reenvía os avisos de LaTeX')
    def test_image_off_the_paper_is_reported(self):
        pymupdf.Pixmap(pymupdf.csGRAY, (0, 0, 100, 400), 0).save(self.root / 'alta.png')
        for option, off in (('width=\\linewidth,height=1.2\\textheight', True),
                            ('width=\\linewidth,height=.9\\textheight', False),
                            ('width=\\paperwidth,height=5cm,keepaspectratio=false', True),
                            ('angle=90,width=\\linewidth', False)):
            with self.subTest(option):
                _, messages = self.convert(
                    f'# T\n\n```{{=latex}}\n\\includegraphics[{option}]{{alta.png}}\n```\n', '.pdf')
                self.assertEqual('sae do papel' in messages, off)


if __name__ == '__main__':
    unittest.main()
