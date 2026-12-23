"""A limpeza do Markdown actúa só sobre a prosa."""
import contextlib
import io
import unittest

from md2pdf.preprocess import preprocess_md


def clean(text, **options):
    with contextlib.redirect_stderr(io.StringIO()):
        return preprocess_md(text, 'lualatex', **options)


class CodeIsUntouchedTests(unittest.TestCase):
    def test_code_and_comments_are_returned_verbatim(self):
        code = ('```markdown\n> [!NOTE]\n> Exemplo ✅\n::: tip\nx\n---\n## 3. Tarefa\n[TOC]\n```')
        indented = '    > [!TIP]\n    ---\n    ## 2. Exemplo'
        comment = '<!--\n---\n## 1. Tarefa\n-->'
        text = clean(f'# T\n\n{code}\n\nTexto\n\n{indented}\n\n{comment}\n')
        for block in (code, indented, comment):
            self.assertIn(block, text)

    def test_only_the_language_is_added_to_a_bare_fence(self):
        self.assertIn('```text\n  x\n```', clean('```\n  x\n```\n'))
        self.assertIn('```{.text #a}\nx\n```', clean('```{#a}\nx\n```\n'))

    def test_raw_blocks_are_not_code(self):
        raw = '```{=latex}\n\\clearpage\n```'
        self.assertIn(raw, clean(f'# T\n\n{raw}\n'))


class CalloutTests(unittest.TestCase):
    def test_nested_content_keeps_its_indentation(self):
        text = clean('> [!NOTE]\n> - un\n>   - dentro\n>\n> ```python\n> def f():\n'
                     '>     return 1\n> ```\n')
        self.assertIn('- un\n  - dentro\n', text)
        self.assertIn('def f():\n    return 1\n', text)

    def test_callout_inside_a_list_stays_in_its_item(self):
        text = clean('1. Paso:\n\n   > [!TIP]\n   > Consello\n\n2. Outro\n')
        self.assertIn('   ::: tip\n\n   Consello\n\n   :::\n', text)

    def test_foldable_callouts_and_titles(self):
        self.assertIn('::: warning\n\n**Ollo**\n\nTexto', clean('> [!WARNING]- Ollo\n> Texto\n'))

    def test_can_be_disabled(self):
        self.assertIn('> [!NOTE]', clean('> [!NOTE]\n> x\n', callouts=False))

    def test_blank_line_after_every_opening(self):
        self.assertIn(':::: columns\n\n::: {.column width="40%"}\n\nA\n',
                      clean(':::: columns\n::: {.column width="40%"}\nA\n:::\n::::\n'))


class HeadingTests(unittest.TestCase):
    def test_numbering_and_icons(self):
        self.assertEqual(clean('## 2.1. Tarefas\n'), '## 🎯 Tarefas\n')
        for title in ('Retorno', 'Retomar o traballo', 'Os valores que retorna'):
            with self.subTest(title=title):
                self.assertEqual(clean(f'## {title}\n'), f'## {title}\n')

    def test_underlined_headings_survive(self):
        self.assertEqual(clean('Título\n======\n\nSección\n---\n\nTexto\n'),
                         '# Título\n\n## Sección\n\nTexto\n')

    def test_rules_between_sections_are_removed(self):
        self.assertNotIn('---', clean('# T\n\nTexto\n\n---\n\n## S\n'))

    def test_title_goes_first(self):
        # Pandoc só toma por título a cabeceira que abre o documento
        self.assertTrue(clean('<!-- nota -->\n\n# Título\n\nTexto\n').startswith('# Título\n'))

    def test_manual_index_is_removed(self):
        text = clean('# T\n\n## Índice\n\n1. [A](#a)\n2. [B](#b)\n\n## A\n\nTexto\n')
        self.assertNotIn('[A](#a)', text)
        self.assertIn('## A\n', text)


if __name__ == '__main__':
    unittest.main()
