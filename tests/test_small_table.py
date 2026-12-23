import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class SmallTablePaginationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.filter = cls.root / 'small-table.lua'

    def render_latex(self, markdown: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'test.md'
            src.write_text(markdown, encoding='utf-8')
            result = subprocess.run(
                ['pandoc', str(src), '-t', 'latex',
                 f'--lua-filter={self.filter}'],
                cwd=self.root,
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_header_plus_small_table_reserves_space_before_header(self):
        latex = self.render_latex('''\
### 2.2 Aritméticos

| Operador | Operación | Exemplo | Resultado |
|---|---|---|---|
| `+` | Suma | `7 + 2` | `9` |
| `-` | Resta | `7 - 2` | `5` |
| `*` | Produto | `7 * 2` | `14` |
| `/` | División | `7 / 2` | `3` |
| `%` | Resto | `7 % 2` | `1` |
''')
        reserve = r'\Needspace{10\baselineskip}'
        header = r'\subsubsection{2.2 Aritméticos}'
        table = r'\noindent\begin{tabular}'

        self.assertIn(reserve, latex)
        self.assertIn(header, latex)
        self.assertIn(table, latex)
        self.assertLess(latex.index(reserve), latex.index(header))
        self.assertLess(latex.index(header), latex.index(table))
        between = latex[latex.index(header):latex.index(table)]
        self.assertNotIn(r'\Needspace', between)

    def test_consecutive_headers_reserve_space_before_the_first(self):
        latex = self.render_latex('''\
## 5. Operadores

### 5.1 Aritméticos

| Operador | Operación | Exemplo | Resultado |
|---|---|---|---|
| `+` | Suma | `7 + 2` | `9` |
| `-` | Resta | `7 - 2` | `5` |
''')
        # 2 filas + 5, máis 3 pola cabeceira anterior.
        reserve = r'\Needspace{10\baselineskip}'
        section = r'\subsection{5. Operadores}'
        subsection = r'\subsubsection{5.1 Aritméticos}'
        self.assertIn(reserve, latex)
        self.assertLess(latex.index(reserve), latex.index(section))
        between = latex[latex.index(section):latex.index(r'\begin{tabular}')]
        self.assertNotIn(r'\Needspace', between)
        self.assertIn(subsection, between)

    def test_standalone_small_table_keeps_its_own_needspace(self):
        latex = self.render_latex('''\
Texto anterior.

| A | B |
|---|---|
| 1 | 2 |
| 3 | 4 |
''')
        reserve = r'\Needspace{7\baselineskip}'
        table = r'\noindent\begin{tabular}'
        self.assertIn(reserve, latex)
        self.assertLess(latex.index(reserve), latex.index(table))

    def test_standalone_wrapped_table_keeps_rows_plus_five(self):
        # Como na rúbrica de DWCS: sen cabeceira nin parágrafo de entrada,
        # o tabular salta enteiro se non cabe, e a reserva só pode adiantar
        # o salto. As filas que parten non a aumentan.
        long_text = 'texto longo que ocupa varias liñas na cela ' * 3
        rows = '\n'.join(f'| {i} | {long_text} |' for i in range(1, 5))
        latex = self.render_latex('Peso máximo: 4 puntos.\n\n| A | B |\n|---|---|\n'
                                  + rows + '\n')
        self.assertIn('\\Needspace{9\\baselineskip}\n\\noindent\\begin{tabular}', latex)

    def test_title_followed_by_table_keeps_the_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'test.md'
            src.write_text('# Título\n\n| A | B |\n|---|---|\n| 1 | 2 |\n',
                           encoding='utf-8')
            result = subprocess.run(
                ['pandoc', str(src), '-s', '-t', 'latex',
                 '--shift-heading-level-by=-1', f'--lua-filter={self.filter}'],
                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(r'\title{Título}', result.stdout)

    def test_wrapped_rows_increase_the_small_table_reservation(self):
        long_text = 'texto longo que ocupa varias liñas na cela ' * 2
        rows = '\n'.join(f'| {i} | {long_text} |' for i in range(1, 4))
        latex = self.render_latex(
            '### Táboa pequena\n\n| A | B |\n|---|---|\n' + rows + '\n'
        )
        match = re.search(r'\\Needspace\{(\d+)\\baselineskip\}', latex)
        self.assertIsNotNone(match)
        # Tres filas + 5 se non partisen; as celas parten, e reserva máis.
        self.assertGreater(int(match.group(1)), 3 + 5)
        self.assertIn(r'\noindent\begin{tabular}', latex)
        self.assertLess(latex.index(match.group(0)),
                        latex.index(r'\subsubsection{Táboa pequena}'))

    def test_large_table_remains_longtable(self):
        rows = '\n'.join(f'| {i} | {i} |' for i in range(1, 8))
        latex = self.render_latex(
            '### Táboa grande\n\n| A | B |\n|---|---|\n' + rows + '\n'
        )
        self.assertIn(r'\begin{longtable}', latex)
        self.assertNotIn(r'\noindent\begin{tabular}', latex)

    def test_header_plus_large_table_reserves_first_chunk_before_header(self):
        rows = '\n'.join(f'| {i} | {i} |' for i in range(1, 8))
        latex = self.render_latex(
            '### Táboa grande\n\n| A | B |\n|---|---|\n' + rows + '\n'
        )
        # Título 5 + cabeceira 1,4 + cinco filas dunha liña (as catro
        # protexidas e a seguinte) 7,0 = 13,4.
        reserve = r'\Needspace{14\baselineskip}'
        header = r'\subsubsection{Táboa grande}'
        table = r'\begin{longtable}'
        self.assertIn(reserve, latex)
        self.assertLess(latex.index(reserve), latex.index(header))
        between = latex[latex.index(header):latex.index(table)]
        self.assertNotIn(r'\Needspace', between)

    def test_wrapped_rows_increase_the_reservation(self):
        long_text = 'texto longo que ocupa varias liñas na cela ' * 2
        rows = '\n'.join(f'| {i} | {long_text} |' for i in range(1, 8))
        latex = self.render_latex(
            '### Táboa grande\n\n| A | B |\n|---|---|\n' + rows + '\n'
        )
        match = re.search(r'\\Needspace\{(\d+)\\baselineskip\}', latex)
        self.assertIsNotNone(match)
        self.assertGreater(int(match.group(1)), 14)
        self.assertLess(latex.index(match.group(0)),
                        latex.index(r'\subsubsection{Táboa grande}'))

    def test_standalone_large_table_has_no_needspace(self):
        rows = '\n'.join(f'| {i} | {i} |' for i in range(1, 8))
        latex = self.render_latex(
            'Texto anterior.\n\n| A | B |\n|---|---|\n' + rows + '\n'
        )
        self.assertIn(r'\begin{longtable}', latex)
        self.assertNotIn(r'\Needspace', latex)

    def test_large_table_has_subtle_repeated_header_without_foot(self):
        rows = '\n'.join(f'| {i} | {i} |' for i in range(1, 8))
        latex = self.render_latex(
            '| Col A | Col B |\n|---|---|\n' + rows + '\n'
        )
        self.assertIn(r'\endfirsthead', latex)
        self.assertIn(r'\endhead', latex)
        # Non inclúe fila de pé para optimizar a distribución vertical da páxina
        self.assertNotIn(r'\endfoot', latex)
        # A cabeceira repetida estílase de xeito sutil
        self.assertIn(r'\textsf{\mdseries\itshape\color{heading-section!65}{Col A}}', latex)

    def test_large_table_protects_first_rows_from_orphan_breaks(self):
        rows = '\n'.join(f'| {i} | {i} |' for i in range(1, 8))
        latex = self.render_latex(
            '| Col A | Col B |\n|---|---|\n' + rows + '\n'
        )
        # As primeiras filas e a penúltima deben rematar en \\*
        self.assertIn(r'1 & 1 \\*', latex)
        self.assertIn(r'2 & 2 \\*', latex)
        self.assertIn(r'3 & 3 \\*', latex)
        self.assertIn(r'4 & 4 \\*', latex)
        self.assertIn(r'6 & 6 \\*', latex)
        # A última fila remata normalmente en \\
        self.assertIn(r'7 & 7 \\' + '\n', latex)

    def test_nothing_taller_than_a_page_is_declared_unbreakable(self):
        def rubric(rows, words):
            row = '| ' + ' | '.join(['Criterio'] + ['palabra ' * words] * 4) + ' |\n'
            return '| A | B | C | D | E |\n|---|---|---|---|---|\n' + row * rows
        self.assertIn(r'\begin{tabular}', self.render_latex(rubric(5, 5)))
        # Cinco filas de parágrafos non caben nunha páxina: pode partir entre elas
        latex = self.render_latex(rubric(5, 40))
        self.assertNotIn(r'\begin{tabular}', latex)
        self.assertIn(r'\begin{longtable}', latex)
        self.assertNotIn(r'\\*', latex)
        # Nunha longa protéxense só as filas que caben
        protected = [self.render_latex(rubric(9, words)).count(r'\\*') for words in (5, 20, 60)]
        self.assertEqual(protected, sorted(protected, reverse=True))
        self.assertEqual((protected[0], protected[-1]), (5, 0))

    def test_line_breaks_inside_cells_do_not_count_as_rows(self):
        rule = '+-------+-------+\n'
        rows = rule.join(f'| {i} un\\ | {i}     |\n| dous  |       |\n' for i in range(1, 9))
        latex = self.render_latex(
            f'{rule}| Col A | Col B |\n{rule.replace("-", "=")}{rows}{rule}')
        ends = re.findall(r'^.*& (\d) \\\\(\*?)$', latex, re.MULTILINE)
        self.assertEqual([number for number, _ in ends], list('12345678'))
        self.assertEqual([number for number, star in ends if star], list('12347'))

    def test_captioned_table_has_subtle_repeated_header(self):
        rows = '\n'.join(f'| {i} | {i} |' for i in range(1, 8))
        latex = self.render_latex(
            '| Col A | Col B |\n|---|---|\n' + rows + '\n\n: Táboa con título {#tbl:proba}\n'
        )
        self.assertIn(r'\caption{Táboa con título}\label{tbl:proba}', latex)
        self.assertIn(r'\endfirsthead', latex)
        self.assertIn(r'\endhead', latex)
        self.assertNotIn(r'\endfoot', latex)
        # Non engade filas nin lendas adicionais de continuación
        self.assertNotIn(r'\caption[]', latex)
        self.assertNotIn(r'continua', latex.lower())
        self.assertNotIn(r'continúa', latex.lower())
        # A cabeceira repetida vai con estilo sutil
        self.assertIn(r'\textsf{\mdseries\itshape\color{heading-section!65}{Col A}}', latex)


if __name__ == '__main__':
    unittest.main()

