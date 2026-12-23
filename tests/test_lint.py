"""Avisos previos: os que hai que dar e, sobre todo, os que non."""
import unittest

from md2pdf.lint import lint_md


class LintTests(unittest.TestCase):
    def assertIssue(self, text, fragment):
        issues = lint_md(text)
        self.assertEqual(len(issues), 1, issues)
        self.assertIn(fragment, issues[0])

    def test_problems(self):
        for text, fragment in [
            ('# T\n\n```java\nx\n', 'liña 3: bloque de código aberto'),
            ('# T\n\n```\nx\n```\n', 'liña 3: bloque de código sen linguaxe'),
            ('# T\n\n::: tip\nx\n:::\n', 'liña 3: callout `:::tip` sen liña baleira'),
            ('# T\n\n::: tip\n\nx\n', 'liña 3: callout aberto'),
            ('# T\n\n:::\n', 'liña 3: `:::` de peche sen callout'),
            ('---\ntitle: x\n\n# T\n', 'liña 1: front matter YAML sen pechar'),
            ('# A\n\n# B\n', 'múltiples cabeceiras de nivel 1'),
            ('# T\n\nTexto\n## Pegada\n', 'liña 4: cabeceira sen liña baleira diante'),
            ('---\na: 1\n---\n\n# T\n\n```\nx\n```\n', 'liña 7: bloque de código sen linguaxe'),
        ]:
            with self.subTest(text=text):
                self.assertIssue(text, fragment)

    def test_correct_documents(self):
        for text in [
            '---\ntitle: x\n---\n\n# T\n\nTexto\n',
            '---\n\nTexto\n\n---\n\n# T\n',
            '# T\n\n````markdown\n```java\n# A\n:::\n```\n````\n',
            '# T\n\n:::: columns\n\n::: column\n\na\n\n:::\n\n::::\n',
            '# T\n\n- ```bash\n  # comentario\n  ```\n\n1. Paso\n\n    ```sql\n    # x\n    ```\n',
            '# T\n\n```{=latex}\n\\clearpage\n```\n',
        ]:
            with self.subTest(text=text):
                self.assertEqual(lint_md(text), [])


if __name__ == '__main__':
    unittest.main()
