import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Pandoc reparte (\linewidth - 2(n-1)\tabcolsep) entre as n columnas; en A4 con
# marxes de 22 mm, \linewidth = 472.3pt e \tabcolsep = 6pt.
LINE_PT = 472.3
TABCOLSEP_PT = 6

TIPOS_PHP = '''\
| Tipo | Nome en PHP | Valores | Tamaño | Exemplo |
|---|---|---|---|---|
| Enteiro | `int` | Números sen parte decimal, positivos ou negativos | 64 bits na maioría de plataformas | `$idade = 17;` |
| Decimal | `float` | Números con parte decimal ou en notación científica | 64 bits (precisión dobre IEEE 754) | `$prezo = 19.95;` |
| Cadea | `string` | Secuencia de caracteres entre comiñas simples ou dobres | Limitado pola memoria dispoñible | `$nome = "Ana";` |
| Booleano | `bool` | Só pode valer `true` ou `false` | 1 byte | `$activo = true;` |
'''


AMBITOS_INI = '''\
| Ámbito | Onde se pode cambiar |
|---|---|
| `PHP_INI_SYSTEM` | No `php.ini` ou na configuración do servidor web |
| `PHP_INI_PERDIR` | Tamén na configuración por directorio, pero non con `ini_set()` |
| `PHP_INI_USER` | Desde o código con `ini_set()` ou nun ficheiro `.user.ini` |
| `PHP_INI_ALL` | En calquera dos lugares anteriores |
'''

CROWDED_CODES = ('PHP_INI_SYSTEM', 'PHP_INI_PERDIR', 'PHP_INI_USER',
                 'PHP_INI_ALL', 'PHP_INI_SYSTEM', 'PHP_INI_PERDIR')
CROWDED_TABLE = ('| A | B | C | D | E | F |\n|---|---|---|---|---|---|\n| '
                 + ' | '.join(f'`{name}`' for name in CROWDED_CODES) + ' |\n')


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class TableWidthTests(unittest.TestCase):
    def render_latex(self, markdown: str) -> str:
        result = subprocess.run(
            ['pandoc', '-f', 'markdown', '-t', 'latex',
             f'--lua-filter={ROOT / "auto-table-widths.lua"}'],
            input=markdown, capture_output=True, text=True, cwd=ROOT,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def widths(self, markdown: str) -> list[float]:
        return [float(w) for w in
                re.findall(r'\\real\{([0-9.]+)\}', self.render_latex(markdown))]

    def test_short_words_column_fits_its_longest_word(self):
        widths = self.widths(TIPOS_PHP)
        avail = LINE_PT - 2 * TABCOLSEP_PT * (len(widths) - 1)
        # «Booleano» mide ~47pt e «Decimal» 44pt en Source Serif 4 \small.
        self.assertGreaterEqual(widths[0] * avail, 47)
        self.assertAlmostEqual(sum(widths), 1.0, places=3)

    def test_space_comes_from_columns_with_more_text(self):
        widths = self.widths(TIPOS_PHP)
        # As columnas curtas conservan espazo suficiente para o seu contido;
        # o que gaña a primeira sae das de máis texto («Valores», «Tamaño»),
        # que xa parten en dúas liñas.
        self.assertAlmostEqual(widths[1], 0.1080, places=3)
        avail = LINE_PT - 2 * TABCOLSEP_PT * (len(widths) - 1)
        self.assertGreaterEqual(widths[4] * avail, len('$activo') * 7.12)
        self.assertLess(widths[2] + widths[3], 0.4160 + 0.2600)

    def test_minimums_that_do_not_fit_keep_the_smaller_ones(self):
        widths = self.widths('''\
| Dato | Apache con mod_php | Servidor integrado | Terminal |
|---|---|---|---|
| php.ini habitual en Debian | /etc/php/8.5/apache2/php.ini | /etc/php/8.5/cli/php.ini | /etc/php/8.5/cli/php.ini |
| memory_limit | Valor observado en Apache | Valor observado no servidor integrado | Valor observado en CLI |
''')
        avail = LINE_PT - 2 * TABCOLSEP_PT * (len(widths) - 1)
        # Os catro mínimos suman máis da liña. En sans-serif «memory_limit»
        # mide ~72.3pt (75.5pt en serif) e cabe enteira; as rutas de cli (120.9pt),
        # que TeX non pode dividir, como moito invaden 8pt do espazo entre
        # columnas; a ruta de apache2, a máis longa, é a única que se parte.
        self.assertGreaterEqual(widths[0] * avail, 72.0)
        self.assertGreaterEqual(widths[2] * avail, 120.9 - 8)
        self.assertGreaterEqual(widths[3] * avail, 120.9 - 8)
        self.assertAlmostEqual(sum(widths), 1.0, places=3)

    def test_minimums_with_serif_font(self):
        widths = self.widths('''---
body-font: serif
---
| Dato | Apache con mod_php | Servidor integrado | Terminal |
|---|---|---|---|
| php.ini habitual en Debian | /etc/php/8.5/apache2/php.ini | /etc/php/8.5/cli/php.ini | /etc/php/8.5/cli/php.ini |
| memory_limit | Valor observado en Apache | Valor observado no servidor integrado | Valor observado en CLI |
''')
        avail = LINE_PT - 2 * TABCOLSEP_PT * (len(widths) - 1)
        # Con fonte serif («body-font: serif»), «memory_limit» mide 75.5pt
        self.assertGreaterEqual(widths[0] * avail, 75.5)
        self.assertGreaterEqual(widths[2] * avail, 120.9 - 8)
        self.assertGreaterEqual(widths[3] * avail, 120.9 - 8)
        self.assertAlmostEqual(sum(widths), 1.0, places=3)

    def test_equal_dashes_stay_automatic(self):
        rows = ('| Enteiro | Números sen parte decimal, positivos ou negativos, '
                'ata o límite da plataforma | 8 |\n')
        for sep in ('|---|---|---|', '|:---:|---|---:|', '|:---|:---:|---|',
                    '|:-|-|-:|', '| :--- | --- |  ---: |'):
            with self.subTest(sep=sep):
                widths = self.widths('| A | B | C |\n' + sep + '\n' + rows)
                # O cálculo automático dá á columna de texto moito máis ca
                # un terzo; con anchos manuais (guións iguais) serían ~1/3.
                self.assertGreater(widths[1], 0.5)

    def test_different_dashes_are_manual_widths(self):
        widths = self.widths(
            '| A | B | C |\n|------|--|------------|\n'
            '| Enteiro | Números sen parte decimal, positivos ou negativos, '
            'ata o límite da plataforma | 8 |\n')
        # Pandoc: ancho ∝ guións (máis dous puntos) → 6/20, 2/20, 12/20.
        self.assertEqual(len(widths), 3)
        for got, expected in zip(widths, (0.3, 0.1, 0.6)):
            self.assertAlmostEqual(got, expected, places=3)

    def test_table_that_fits_keeps_natural_width(self):
        # «Resto da división enteira» ten máis de 20 caracteres, pero a
        # táboa enteira cabe sen partir en menos do 85 % da liña.
        latex = self.render_latex('''\
| Operador | Operación | Exemplo | Resultado |
|:-:|---|:-:|:-:|
| `+` | Suma | `7 + 2` | 9 |
| `%` | Resto da división enteira | `7 % 2` | 1 |
''')
        self.assertIn(r'\begin{longtable}[]{@{}clcc@{}}', latex)
        self.assertIn(r'\setlength{\LTleft}{\fill}', latex)

    def test_natural_width_ignores_pandoc_relative_widths(self):
        # Unha liña de máis de 72 caracteres fai que Pandoc dea anchos
        # relativos; se a táboa cabe, bórranse e quedan columnas l.
        latex = self.render_latex(
            '| Superglobal | Contido |\n|---|---|\n'
            '| `$_SERVER` | Datos da petición e do servidor: método, ruta, '
            'cabeceiras |\n| `$_GET` | Valores enviados na cadea de consulta |\n')
        self.assertIn(r'\begin{longtable}[]{@{}ll@{}}', latex)

    def test_table_to_fill_keeps_full_width(self):
        latex = self.render_latex(
            '| Dato | Apache | Terminal |\n|---|---|---|\n'
            '| SAPI | | |\n| memory_limit | | |\n')
        self.assertIn(r'\real{', latex)
        self.assertNotIn(r'\setlength{\LTleft}{\fill}', latex)

    def test_short_table_keeps_natural_width(self):
        latex = self.render_latex(
            '| A | B | A && B |\n|---|---|---|\n'
            '| V | V | V |\n| V | F | F |\n| F | F | F |\n')
        self.assertNotIn(r'\real{', latex)
        self.assertIn(r'\setlength{\LTleft}{\fill}', latex)

    def test_short_identifier_is_not_split_at_underscore(self):
        latex = self.render_latex(AMBITOS_INI)
        self.assertIn(r'\mbox{\texttt{PHP\_INI\_SYSTEM}}', latex)
        widths = [float(w) for w in
                  re.findall(r'\\real\{([0-9.]+)\}', latex)]
        avail = LINE_PT - 2 * TABCOLSEP_PT * (len(widths) - 1)
        # Co corpo en Source Sans 3, a Source Code Pro mide 7,118pt por
        # carácter: a columna ten que caber enteiro PHP_INI_SYSTEM.
        self.assertGreaterEqual(widths[0] * avail, 14 * 7.118)

    def test_short_body_expression_is_not_split(self):
        latex = self.render_latex('O operador `$c ? $a : $b` escolle un valor.\n')
        self.assertIn(r'\mbox{\texttt{\$c ? \$a : \$b}}', latex)

    def test_table_expression_keeps_break_points(self):
        latex = self.render_latex('| Expresión |\n|---|\n| `$c ? $a : $b` |\n')
        self.assertNotIn(r'\mbox{\texttt{\$c', latex)
        self.assertIn(r'?\discretionary{}{}{}', latex)

    def test_body_identifier_is_not_split(self):
        for code, tex in (
                ('session_get_cookie_params()', r'session\_get\_cookie\_params()'),
                ("$_SERVER['REQUEST_METHOD']", r"\$\_SERVER['REQUEST\_METHOD']"),
                ('session_regenerate_id(true)', r'session\_regenerate\_id(true)'),
                ('Product::fromArray($row)', r'Product::fromArray(\$row)'),
                ('$monitor->withdraw(2)', r'\$monitor->withdraw(2)'),
                ('$order?->customer->name', r'\$order?->customer->name'),
                ('System.out.println(codes)', r'System.out.println(codes)')):
            with self.subTest(code=code):
                latex = self.render_latex(f'Texto `{code}` longo.\n')
                self.assertIn(r'\mbox{\texttt{' + tex + '}}', latex)

    def test_table_identifier_keeps_table_rule(self):
        # A regra das palabras de ata 40 caracteres é só do texto corrido:
        # nunha cela, protexela obrigaría a ensanchar a columna.
        latex = self.render_latex(
            '| Función | Descrición |\n|---|---|\n'
            '| `session_get_cookie_params()` | As opcións da cookie |\n')
        self.assertNotIn(r'\mbox{\texttt{session', latex)

    def test_very_long_identifier_can_split_at_underscore(self):
        latex = self.render_latex(
            'Texto `a_very_long_identifier_with_more_than_forty_chars` longo.\n')
        self.assertIn(r'\_\discretionary{}{}{}', latex)

    def test_body_code_after_opener_has_no_break_before(self):
        # Pegado a unha paréntese ou a unhas comiñas, o código non leva
        # punto de corte diante: a liña non pode rematar no signo.
        for md, tex in (('(`this::lendButtonActionPerformed`)',
                         r'(\leavevmode\strut\mbox{\texttt{this::'),
                        ('(`count`)', r'(\leavevmode\strut\mbox{\texttt{count}}'),
                        ('«`Product::fromArray($row)`»',
                         r'«\leavevmode\strut\mbox{\texttt{Product::')):
            with self.subTest(md=md):
                latex = self.render_latex(f'Texto {md} longo.\n')
                self.assertIn(tex, latex)
        latex = self.render_latex('Texto con `count` e `this::lendButtonActionPerformed`.\n')
        self.assertIn(r'\allowbreak\mbox{\texttt{count}}', latex)
        self.assertIn(r'\penalty0', latex)

    def test_body_code_after_lone_opener_breaks_before_it(self):
        latex = self.render_latex('Texto con (`cursor.next().isReturned()`).\n')
        flat = ' '.join(latex.split())
        self.assertIn(r'con \hskip0pt plus 8em\penalty0\hskip0pt plus -8em\relax'
                      r'(\leavevmode\strut\mbox{\texttt{cursor.next()', flat)

    def test_body_code_with_spaces_breaks_with_stretch(self):
        latex = self.render_latex(
            'Na condición: `if (cursor.next().isReturned())`.\n')
        self.assertIn(r'\relax\texttt{if \hskip0pt plus 8em\penalty0', latex)


    def test_body_code_breaks_before_operators(self):
        latex = self.render_latex('Texto `$i < strlen($text) - 1` longo.\n')
        self.assertIn('-~1', latex)
        self.assertIn(r'strlen(\$text) \hskip0pt plus 8em', latex)

    def test_body_ellipsis_is_part_of_the_word(self):
        latex = self.render_latex('Nun grupo, con `checked(in_array(...))`.\n')
        self.assertIn(r'\mbox{\texttt{checked(in\_array(...))}}', latex)

    def test_body_inline_tag_is_not_split(self):
        # Caso da U4A4 de PROG: `{@link` quedaba só ao final da liña.
        latex = self.render_latex(
            'Un método con parámetros, como en `{@link String#substring(int)}`.\n')
        flat = ' '.join(latex.split())
        self.assertIn(r'\penalty0\hskip0pt plus -8em\relax'
                      r'\mbox{\texttt{\{@link String\#substring(int)\}}}', flat)

    def test_long_body_inline_tag_keeps_break_points(self):
        latex = self.render_latex(
            'Texto `{@link PayRule#monthlyPayCents() o contrato de todas}` longo.\n')
        self.assertNotIn(r'\mbox{\texttt{\{@link', latex)
        self.assertIn(r'\{@link \hskip0pt plus 8em', latex)

    def test_table_inline_tag_is_not_split(self):
        latex = self.render_latex(
            '| Etiqueta | Que achega |\n|---|---|\n'
            '| `{@link Tipo#metodo()}` | Ligazón a outro elemento da API |\n')
        self.assertIn(r'\mbox{\texttt{\{@link Tipo\#metodo()\}}}', latex)

    def test_body_code_keeps_short_arguments_with_call(self):
        latex = self.render_latex(
            'Texto `evt -> calcButtonActionPerformed(evt)` longo.\n')
        self.assertIn(r'calcButtonActionPerformed(evt)', latex)
        latex = self.render_latex(
            'Texto `Collections.unmodifiableList(originalItemsCollection)` longo.\n')
        self.assertIn(r'unmodifiableList(\allowbreak{}original', latex)

    def test_body_code_with_spaces_keeps_member_access(self):
        latex = self.render_latex('Texto `char letter = id.charAt(8);` longo.\n')
        self.assertIn('id.charAt(8)', latex)
        latex = self.render_latex(
            'Texto `new StringBuilder(code).insert(3, \'-\').toString()` longo.\n')
        self.assertIn(").toString()", latex)
        latex = self.render_latex('Texto `int digit = digitValue(id.charAt(i));` longo.\n')
        self.assertIn('digitValue(id.charAt(i));', latex)
        # Sen espazos e longo, o punto segue sendo un punto de corte.
        latex = self.render_latex(
            'Texto `java.util.concurrent.ConcurrentHashMap.newKeySet()` longo.\n')
        self.assertIn(r'concurrent.\discretionary{}{}{}', latex)

    def test_body_operators_keep_break_points(self):
        # Fóra do acceso a membros, o guión, o igual e os dous puntos seguen
        # sendo puntos de corte, tamén en código sen espazos.
        for code, start, cut in (
                ('$subtotalPrice-$discountAmount', r'\$subtotal', r'Price-'),
                ('$monthlyTotal=$monthlyPrice*12', r'\$monthly', r'Total='),
                ('loans.txt:12:prestamos_activos', 'loans', 'txt:')):
            with self.subTest(code=code):
                latex = self.render_latex(f'Texto `{code}` longo.\n')
                self.assertNotIn(r'\mbox{\texttt{' + start, latex)
                self.assertIn(cut + r'\discretionary{}{}{}', latex)

    def test_long_body_path_keeps_break_points(self):
        latex = self.render_latex('Texto `/var/lib/php/sessions/sess_abc` longo.\n')
        self.assertNotIn(r'\mbox{\texttt{/var', latex)
        self.assertIn(r'/\discretionary{}{}{}', latex)

    def test_manual_narrow_column_relaxes_short_identifier(self):
        latex = self.render_latex(
            '| Código | Descrición |\n|--|------------------|\n'
            '| `PHP_INI_SYSTEM` | Unha descrición suficientemente longa '
            'para que Pandoc respecte os anchos manuais da táboa |\n')
        self.assertNotIn(r'\mbox{\texttt{PHP', latex)
        self.assertIn(r'PHP\_\discretionary{}{}{}INI', latex)
        widths = [float(w) for w in re.findall(r'\\real\{([0-9.]+)\}', latex)]
        self.assertEqual(widths, [0.1, 0.9])

    def test_narrow_column_prefers_spaces_to_underscores(self):
        latex = self.render_latex(
            '| Código | Descrición |\n|---|-----------------|\n'
            '| `a_b c_d e_f` | Unha descrición suficientemente longa '
            'para que Pandoc respecte os anchos manuais da táboa |\n')
        self.assertNotIn(r'\mbox{\texttt{a', latex)
        self.assertIn(r'a\_b \discretionary{}{}{}c\_d', latex)
        self.assertNotIn(r'\_\discretionary', latex)

    def test_crowded_automatic_columns_relax_and_recalculate(self):
        latex = self.render_latex(CROWDED_TABLE)
        self.assertIn(r'\_\discretionary{}{}{}', latex)
        widths = [float(w) for w in re.findall(r'\\real\{([0-9.]+)\}', latex)]
        self.assertAlmostEqual(sum(widths), 1, places=3)
        self.assertGreaterEqual(min(widths) * (LINE_PT - 60), len('SYSTEM') * 7.12)

    def test_columns_of_text_are_not_left_with_a_syllable_per_line(self):
        text = ('Comprender o encapsulamento e aplicalo en clases propias con atributos '
                'privados e métodos públicos ben documentados en cada entrega do curso')
        latex = self.render_latex(
            '| Programación | Avaliación | Documentación | Obxectivos | Encapsulamento '
            '| Participación | Desenvolvemento |\n' + '|---' * 7 + '|\n'
            f'| 1 | 2 | 3 | {text} | 5 | 6 | 7 |\n')
        widths = [float(w) for w in re.findall(r'\\real\{([0-9.]+)\}', latex)]
        self.assertEqual(max(widths), widths[3])
        self.assertAlmostEqual(sum(widths), 1, places=3)

    def test_only_data_longer_than_a_name_splits_anywhere(self):
        split = r'9\discretionary{}{}{}a\discretionary{}{}{}9'
        for template in ('Un hash `{}` no texto.\n', '| A | B |\n|---|---|\n| `{}` | x |\n'):
            self.assertIn(split, self.render_latex(template.format('9a' * 32)))     # SHA-256
            self.assertNotIn(split, self.render_latex(template.format('9a' * 20)))  # SHA-1
        name = r'Illuminate\Http\Client\StrayRequestException'
        self.assertIn(r'Client\textbackslash{}\discretionary{}{}{}StrayRequestException',
                      self.render_latex(f'Lanza `{name}` se falla.\n'))
        self.assertNotIn(r'\discretionary', self.render_latex('A clase `App\\Shop\\Product`.\n'))

    def test_indivisible_code_warns_instead_of_inventing_characters(self):
        result = subprocess.run(
            ['pandoc', '-f', 'markdown', '-t', 'latex',
             f'--lua-filter={ROOT / "auto-table-widths.lua"}'],
            input='| Código | Descrición |\n|--|------------------|\n'
                  '| `abcdefghijklmno` | Unha descrición suficientemente longa '
                  'para activar os anchos manuais na saída de Pandoc |\n',
            capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Código en liña máis ancho ca a súa cela', result.stderr)
        self.assertIn(r'\mbox{\texttt{abcdefghijklmno}}', result.stdout)


@unittest.skipUnless(
    shutil.which('pandoc') and shutil.which('lualatex')
    and shutil.which('pdftotext'),
    'pandoc, lualatex ou pdftotext non están instalados')
class TableWidthPdfTests(unittest.TestCase):
    def test_crowded_codes_stay_inside_columns_with_and_without_pill(self):
        for pill in (False, True):
            with self.subTest(pill=pill), tempfile.TemporaryDirectory() as tmp:
                src, pdf = Path(tmp) / 'crowded.md', Path(tmp) / 'crowded.pdf'
                src.write_text(CROWDED_TABLE, encoding='utf-8')
                cmd = [sys.executable, '-m', 'md2pdf', '--no-toc', '-o', str(pdf)]
                if pill:
                    cmd.append('--inline-pill')
                run = subprocess.run(cmd + [str(src)], cwd=ROOT,
                                     capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                bbox = subprocess.run(['pdftotext', '-bbox', str(pdf), '-'],
                                      capture_output=True, text=True, check=True)
                words = ET.fromstring(bbox.stdout).findall('.//{*}word')
                starts = [float(next(w for w in words if w.text == letter).get('xMin'))
                          for letter in 'ABCDEF']
                code_words = [w for w in words if '_' in (w.text or '')
                              or w.text in ('SYSTEM', 'PERDIR', 'USER', 'ALL')]
                self.assertGreater(len(code_words), len(CROWDED_CODES))
                for word in code_words:
                    x = float(word.get('xMin'))
                    column = max(i for i, start in enumerate(starts) if x >= start - 1)
                    right = starts[column + 1] if column < 5 else 533
                    self.assertLessEqual(float(word.get('xMax')), right - 1)

    def test_body_code_keeps_its_spaces(self):
        # O corte con estiramento dos espazos do código non os elimina.
        with tempfile.TemporaryDirectory() as tmp:
            src, pdf = Path(tmp) / 'espazos.md', Path(tmp) / 'espazos.pdf'
            src.write_text('Na condición: `if (cursor.next().isReturned())` e '
                           '`int digit = digitValue(id.charAt(i));`.\n',
                           encoding='utf-8')
            run = subprocess.run([sys.executable, '-m', 'md2pdf', '--no-toc',
                                  '-o', str(pdf), str(src)],
                                 cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            text = subprocess.run(['pdftotext', str(pdf), '-'],
                                  capture_output=True, text=True, check=True).stdout
            text = ' '.join(text.split())
            self.assertIn('if (cursor.next().isReturned())', text)
            self.assertIn('int digit = digitValue(id.charAt(i));', text)

    def test_example_table_has_no_hyphenated_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'taboa.md'
            pdf = Path(tmp) / 'taboa.pdf'
            src.write_text(TIPOS_PHP, encoding='utf-8')
            run = subprocess.run(
                [sys.executable, '-m', 'md2pdf', '--no-toc', '-o', str(pdf),
                 str(src)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            text = subprocess.run(['pdftotext', '-layout', str(pdf), '-'],
                                  capture_output=True, text=True).stdout
        for word in ('Enteiro', 'Decimal', 'Booleano'):
            self.assertIn(word, text)

    def test_long_body_token_moves_to_next_line_inside_margin(self):
        # Casos da U2T3 e da U2T5 de DWCS: a palabra enteira non cabía ao
        # final da liña, e TeX desbordaba a marxe antes que deixar o oco.
        text = (
            '4. Por que coa versión orixinal pasaban os casos '
            "`ean13CheckDigit('841234567890')` e "
            "`isValidEan13('8412345678905')`?\n\n"
            'A caixa do reembolso só se comproba coa presenza: '
            "`isset($post['chkRefund'])`.\n")
        with tempfile.TemporaryDirectory() as tmp:
            src, pdf = Path(tmp) / 'token.md', Path(tmp) / 'token.pdf'
            src.write_text(text, encoding='utf-8')
            run = subprocess.run(
                [sys.executable, '-m', 'md2pdf', '--no-toc', '-o', str(pdf),
                 str(src)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            bbox = subprocess.run(['pdftotext', '-bbox', str(pdf), '-'],
                                  capture_output=True, text=True, check=True)
        root = ET.fromstring(bbox.stdout)
        page = next(root.iter('{http://www.w3.org/1999/xhtml}page'))
        right = float(page.get('width')) - 62.36 + 0.5   # marxe de 22 mm
        words = {w.text: float(w.get('xMax'))
                 for w in root.iter('{http://www.w3.org/1999/xhtml}word')}
        for word in ("ean13CheckDigit('841234567890')",
                     "isset($post['chkRefund']).",
                     "isValidEan13('8412345678905')?"):
            with self.subTest(word=word):
                self.assertIn(word, words)
                self.assertLessEqual(words[word], right)

    def test_identifier_column_keeps_each_row_on_one_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'ambitos.md'
            pdf = Path(tmp) / 'ambitos.pdf'
            src.write_text(AMBITOS_INI, encoding='utf-8')
            run = subprocess.run(
                [sys.executable, '-m', 'md2pdf', '--no-toc', '-o', str(pdf),
                 str(src)],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            bbox = subprocess.run(['pdftotext', '-bbox', str(pdf), '-'],
                                  capture_output=True, text=True).stdout
        y = {word: float(ymin) for ymin, word in re.findall(
            r'yMin="([0-9.]+)"[^>]*>([^<]+)</word>', bbox)}
        # Cada identificador vai na mesma liña ca o texto da súa fila.
        self.assertAlmostEqual(y['PHP_INI_SYSTEM'], y['No'], delta=2)
        self.assertAlmostEqual(y['PHP_INI_PERDIR'], y['Tamén'], delta=2)


if __name__ == '__main__':
    unittest.main()
