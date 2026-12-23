"""O escáner que separa código, comentarios e cabeceiras, coas regras de Pandoc."""
import json
import shutil
import subprocess
import unittest

from md2pdf.markdown import (code_language, fences, find_heading, headings, regions,
                             split_front_matter)


class FrontMatterTests(unittest.TestCase):
    def test_metadata_block_is_separated(self):
        yaml, body = split_front_matter('---\ntitle: T\n---\n\n# H\n')
        self.assertEqual(yaml.strip(), 'title: T')
        self.assertEqual(body.strip(), '# H')

    def test_rule_at_the_start_is_not_metadata(self):
        # Perdíase o primeiro parágrafo de todo documento que empezase así
        text = '---\n\nTexto: importante.\n\n---\n\n# H\n'
        self.assertEqual(split_front_matter(text), (None, text))

    def test_unclosed_block_is_text(self):
        text = '---\ntitle: T\n\n# H\n'
        self.assertEqual(split_front_matter(text), (None, text))


class RegionTests(unittest.TestCase):
    def test_fence_inside_a_longer_fence_is_content(self):
        found = list(fences('````markdown\n```java\nx\n```\n````\n'))
        self.assertEqual([(f.info, f.body) for f in found], [('markdown', '```java\nx\n```')])

    def test_fence_inside_a_list_is_dedented(self):
        found = list(fences('1. Paso:\n\n    ```dot\n    a -> b\n    ```\n'))
        self.assertEqual([(f.info, f.body, f.indent) for f in found], [('dot', 'a -> b', '    ')])

    def test_fence_on_the_marker_line(self):
        text = '- ```bash\n  ls\n  ```\n- outro\n\n## H\n'
        self.assertEqual([f.body for f in fences(text)], ['ls'])
        self.assertEqual([h.title for h in headings(text)], ['H'])

    def test_comment_is_a_region(self):
        self.assertEqual([r.kind for r in regions('<!--\n# Non\n-->\n\nTexto\n')], ['comment'])


class HeadingTests(unittest.TestCase):
    def test_comments_in_code_are_not_headings(self):
        text = '```bash\n# comentario\n```\n\n# Título {#id}\n\n## Sección\n'
        self.assertEqual([(h.level, h.title) for h in headings(text)],
                         [(1, 'Título'), (2, 'Sección')])
        self.assertEqual(find_heading(text, 1).title, 'Título')

    @unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
    def test_same_headings_as_pandoc(self):
        text = ('# A\n\nTexto\n# Pegada\n\n## B `c`\n\n- x\n\n'
                'Texto\n\n    # sangrada\n\n<!-- # non -->\n\n~~~\n# non\n~~~\n\n#### C ####\n')
        ast = json.loads(subprocess.run(['pandoc', '-t', 'json'], input=text, text=True,
                                        capture_output=True, check=True).stdout)

        def levels(node):
            if isinstance(node, list):
                return [level for child in node for level in levels(child)]
            if isinstance(node, dict):
                if node.get('t') == 'Header':
                    return [node['c'][0]]
                return levels(node.get('c', []))
            return []

        self.assertEqual([h.level for h in headings(text) if h.detached], levels(ast['blocks']))


class LanguageTests(unittest.TestCase):
    def test_every_form(self):
        for info, language in [('java', 'java'), ('java {hl="1"}', 'java'),
                               ('{.java #id}', 'java'), ('{#id caption="x"}', ''),
                               ('{=latex}', '=latex'), ('', '')]:
            with self.subTest(info=info):
                self.assertEqual(code_language(info), language)


if __name__ == '__main__':
    unittest.main()
