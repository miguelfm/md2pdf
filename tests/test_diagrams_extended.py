import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from md2pdf.diagrams.processor import process_diagrams
from md2pdf.diagrams.renderers import D2Renderer, GraphvizRenderer
from md2pdf.diagrams.base import RenderContext
from md2pdf.diagrams.settings import load_diagram_defaults
from md2pdf.preprocess import preprocess_md

class ExtendedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.calls = []
        self.addCleanup(patch.stopall)
        patch('md2pdf.diagrams.processor.cache_dir', return_value=self.root).start()
        patch('shutil.which', return_value='/fake/cli').start()
        def render(renderer, executable, context, content, output):
            self.calls.append((context, content))
            if context.output_format == 'svg':
                output.write_text('<svg viewBox="0 0 160 80"><rect width="100" height="60"/></svg>')
            elif context.output_format == 'pdf':
                import pymupdf
                with pymupdf.open() as document:
                    document.new_page(width=120, height=60).insert_text((10, 30), 'Diagram')
                    document.save(output)
            else:
                from PIL import Image
                Image.new('RGB', (160, 80), 'black').save(output)
            return ''
        for cls in ('MermaidRenderer', 'D2Renderer', 'GraphvizRenderer'):
            patch('md2pdf.diagrams.renderers.'+cls+'.render', render).start()

    def test_outer_example_untouched(self):
        text = '````markdown\n```mermaid\nA-->B\n```\n````\n'
        self.assertEqual(process_diagrams(text, 'lualatex')[0], text)
        self.assertEqual(self.calls, [])

    def test_preprocessing_preserves_attributes_and_examples(self):
        text = '````markdown\n```mermaid\nA-->B\n```\n````\n\n~~~{.d2 layout=elk}\na -> b\n~~~'
        processed = preprocess_md(text, 'lualatex')
        out, stats = process_diagrams(processed, 'lualatex')
        self.assertIn('```mermaid', out)
        self.assertEqual(stats.new, {'d2': 1})

    def test_cache_and_formats(self):
        for engine in ('lualatex', 'docx'):
            text = '```mermaid\ngraph LR\nA-->B\n```'
            first, stats = process_diagrams(text, engine)
            self.assertEqual(stats.new['mermaid'], 1)
            second, stats = process_diagrams(text, engine)
            self.assertEqual(stats.cached['mermaid'], 1)
            self.assertEqual(first, second)
        self.assertEqual(len(self.calls), 2)

    def test_layout_invalidates_but_width_does_not(self):
        for attrs in ('layout=elk', 'layout=elk width=80%', 'layout=dagre', 'layout=dagre sketch=true', 'layout=dagre sketch=true pad=20'):
            process_diagrams('```{.d2 '+attrs+'}\na -> b\n```', 'lualatex')
        self.assertEqual(len(self.calls), 4)

    def test_defaults_overridden_and_caption(self):
        out, stats = process_diagrams(
            '```{.d2 layout=elk #fig:demo width=90% caption="Un exemplo"}\na -> b\n```',
            'lualatex', defaults={'d2': {'layout': 'dagre', 'theme': 1}})
        self.assertEqual(self.calls[0][0].options, {'layout': 'elk', 'theme': '1'})
        self.assertIn('![Un exemplo]', out)
        self.assertIn('#fig:demo width=90%', out)

    def test_invalid_option_preserves_source(self):
        for attributes in ('layout=bad', 'width=-5%', 'args=--evil', 'sketch=invalid', 'pad=-5', 'dark-theme=bad'):
            text = '```{.d2 '+attributes+'}\na -> b\n```'
            out, stats = process_diagrams(text, 'lualatex')
            self.assertEqual(out, text)
            self.assertTrue(stats.errors['d2'])
        self.assertFalse(self.calls)

    def test_empty_cache_is_not_reused(self):
        text = '```dot\ngraph { a }\n```'
        process_diagrams(text, 'lualatex')
        for path in self.root.glob('*.pdf'):
            path.write_bytes(b'')
        _, stats = process_diagrams(text, 'lualatex')
        self.assertEqual(stats.new['graphviz'], 1)

    def test_failure_does_not_publish_partial_output(self):
        def fail(renderer, executable, context, content, output):
            output.write_text('partial')
            return 'erro simulado'
        with patch.object(D2Renderer, 'render', fail):
            text = '```d2\na -> b\n```'
            out, stats = process_diagrams(text, 'lualatex')
        self.assertEqual(out, text)
        self.assertTrue(stats.errors['d2'])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_external_resources_disable_cache(self):
        for text in ('```d2\n...@shared\n```', '```d2\na: {icon: ./i.png}\n```',
                     '```dot\ngraph { a [image="i.png"] }\n```',
                     '```mermaid\nflowchart LR\nA["<img src=\'i.png\'>"]\n```'):
            with self.subTest(text=text):
                self.calls.clear()
                for _ in range(2):
                    process_diagrams(text, 'lualatex')
                self.assertEqual(len(self.calls), 2)

    def test_self_contained_diagrams_are_cached(self):
        # A sintaxe @{…} de Mermaid ou un correo non citan ningún ficheiro
        for text in ('```mermaid\nflowchart LR\nA@{ shape: cyl, label: "BD" }\n```',
                     '```d2\na: ana@exemplo.gal\n```'):
            with self.subTest(text=text):
                self.calls.clear()
                for _ in range(2):
                    process_diagrams(text, 'lualatex')
                self.assertEqual(len(self.calls), 1)

    def test_diagrams_inside_lists_stay_in_their_item(self):
        text = ('1. Paso:\n\n   ```dot\n   graph { a }\n   ```\n\n   Segue.\n\n'
                '- ```{.dot caption="Pé"}\n  graph { b }\n  ```\n')
        out, stats = process_diagrams(text, 'html')
        self.assertEqual(stats.new, {'graphviz': 2})
        self.assertCountEqual([content for _, content in self.calls],
                              ['graph { a }', 'graph { b }'])
        self.assertRegex(out, r'\n   !\[\]\(<[^>]+>\)\{[^}]+\}\n\n+   Segue\.')
        self.assertRegex(out, r'\n- !\[Pé\]\(<')

    def test_equal_diagrams_are_drawn_once(self):
        block = '```dot\ngraph { a }\n```\n\n'
        out, stats = process_diagrams(block * 3, 'lualatex')
        self.assertEqual((len(self.calls), stats.new, stats.cached),
                         (1, {'graphviz': 1}, {'graphviz': 2}))
        self.assertEqual(out.count('!['), 3)

    def test_attributes_outside_the_braces_language(self):
        process_diagrams('```dot {layout=neato width=50%}\ngraph { a }\n```', 'lualatex')
        self.assertEqual(self.calls[0][0].options, {'layout': 'neato'})

    def test_missing_program_is_reported_once(self):
        with patch('shutil.which', return_value=None):
            _, stats = process_diagrams('```d2\na\n```\n\n' * 3, 'lualatex')
        self.assertEqual(len(stats.errors['d2']), 1)
        self.assertIn('3 diagramas sen debuxar: non se atopa `d2`', stats.errors['d2'][0])

    def test_errors_name_the_diagram(self):
        _, stats = process_diagrams(
            '```d2\na\n```\n\n```{.d2 raro}\na\n```\n\n```{.d2 theme=x}\na\n```', 'lualatex')
        self.assertEqual(stats.errors['d2'], [
            'diagrama #2: atributo non recoñecido: raro',
            'diagrama #3: theme=x: ten que ser un número enteiro'])

    def test_d2_uses_png_in_latex(self):
        # O PDF de D2 é unha lámina de 8×8 polgadas cunha raia de cabeceira
        out, _ = process_diagrams('```d2\na -> b\n```', 'lualatex')
        self.assertIn('.png>', out)

    def test_settings_merge(self):
        metadata = self.root/'metadata.yaml'
        metadata.write_text('diagrams:\n  d2:\n    layout: dagre\n    theme: 1\n')
        defaults = load_diagram_defaults(
            '---\ndiagrams:\n  d2:\n    layout: elk\n---\n', metadata)
        self.assertEqual(defaults, {'d2': {'layout': 'elk', 'theme': 1}})

    def test_d2_modern_options_and_defaults(self):
        text = '```{.d2 sketch pad=15 dark-theme=201}\na -> b\n```'
        out, stats = process_diagrams(
            text, 'lualatex', defaults={'d2': {'sketch': False, 'pad': 50, 'theme': 3}})
        self.assertEqual(stats.new['d2'], 1)
        self.assertEqual(self.calls[0][0].options, {
            'sketch': 'true', 'pad': '15', 'dark-theme': '201', 'theme': '3'
        })

    def test_mermaid_options_and_defaults(self):
        out, stats = process_diagrams(
            '```{.mermaid layout=elk theme=dark look=handDrawn #fig:fluxo caption="Fluxo"}\nflowchart TD\nA-->B\n```',
            'lualatex', defaults={'mermaid': {'layout': 'dagre', 'theme': 'forest', 'look': 'classic'}})
        self.assertEqual(self.calls[0][0].options, {'layout': 'elk', 'theme': 'dark', 'look': 'handDrawn'})
        self.assertIn('![Fluxo]', out)
        self.assertIn('#fig:fluxo', out)

    def test_mermaid_invalid_options_preserve_source(self):
        for attributes in ('layout=invalido', 'theme=invalido', 'look=invalido'):
            text = f'```{{.mermaid {attributes}}}\nflowchart TD\nA-->B\n```'
            out, stats = process_diagrams(text, 'lualatex')
            self.assertEqual(out, text)
            self.assertTrue(stats.errors['mermaid'])

    def test_mermaid_options_invalidate_cache(self):
        for attrs in ('theme=forest', 'theme=forest width=80%', 'theme=dark', 'layout=elk'):
            process_diagrams(f'```{{.mermaid {attrs}}}\nflowchart TD\nA-->B\n```', 'lualatex')
        self.assertEqual(len(self.calls), 3)

    def test_unclosed_and_non_diagram_fences_untouched(self):
        for text in ('```d2\na -> b', '```python\n```d2\na -> b\n```'):
            self.assertEqual(process_diagrams(text, 'lualatex')[0], text)

if __name__ == '__main__':
    unittest.main()

