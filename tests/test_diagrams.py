import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from md2pdf.diagrams.base import RenderContext
from md2pdf.diagrams.processor import process_diagrams
from md2pdf.diagrams.renderers import (D2Renderer, GraphvizRenderer,
                                        MermaidRenderer)
from md2pdf.mermaid import process_mermaid


class DiagramTests(unittest.TestCase):
    def test_layout_arguments_and_relative_d2_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            output = directory / 'out.svg'
            context = RenderContext('svg',
                                    options={'layout': 'elk', 'theme': '1',
                                             'sketch': 'true', 'pad': '20',
                                             'dark-theme': '200'},
                                    source_dir=directory)
            with patch('md2pdf.diagrams.renderers.run_tool', return_value='') as run:
                D2Renderer().render('d2', context, 'a -> b', output)
            command = run.call_args.args[0]
            self.assertIn('--layout=elk', command)
            self.assertIn('--theme=1', command)
            self.assertIn('--sketch', command)
            self.assertIn('--pad=20', command)
            self.assertIn('--dark-theme=200', command)
            # Pola entrada estándar: non se escribe nada no cartafol do documento
            self.assertEqual(command[-2], '-')
            self.assertEqual(run.call_args.kwargs['input'], 'a -> b')
            self.assertEqual(run.call_args.args[1].source_dir, directory)
            context_no_sketch = RenderContext('svg',
                                              options={'sketch': 'false'},
                                              source_dir=directory)
            with patch('md2pdf.diagrams.renderers.run_tool', return_value='') as run:
                D2Renderer().render('d2', context_no_sketch, 'a -> b', output)
            command_no = run.call_args.args[0]
            self.assertNotIn('--sketch', command_no)
            context = RenderContext('svg', options={'layout': 'neato'})
            with patch('md2pdf.diagrams.renderers.run_tool', return_value='') as run:
                GraphvizRenderer().render('dot', context, 'graph { a -- b }', output)
            self.assertIn('-Kneato', run.call_args.args[0])

    def test_compatibility_api_leaves_mermaid_when_mmdc_is_missing(self):
        source = 'Antes\n\n```mermaid\ngraph LR\nA-->B\n```\n\nDespois'
        with patch('shutil.which', return_value=None):
            result, new, cached, errors = process_mermaid(source, 'lualatex')
        self.assertEqual(result, source)
        self.assertEqual((new, cached), (0, 0))
        self.assertIn('non se atopa `mmdc`. Para instalalo: ', errors[0])

    def test_fenced_attributes_are_recognised(self):
        source = '```{.mermaid #diagrama}\ngraph LR\nA-->B\n```'
        with patch('shutil.which', return_value=None):
            _, _, _, errors = process_mermaid(source, 'docx')
        self.assertEqual(len(errors), 1)

    def test_only_installed_renderer_is_required(self):
        source = '```mermaid\ngraph LR\nA-->B\n```'
        with patch('shutil.which', return_value=None):
            _, stats = process_diagrams(source, 'lualatex')
        self.assertEqual(set(stats.errors), {'mermaid'})

    def test_mermaid_command_preserves_pdf_flags_and_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            output = directory / 'diagram.pdf'

            def fake_run(command, **kwargs):
                output.write_bytes(b'%PDF /MediaBox [0 0 100 50]')
                self.assertIn('--pdfFit', command)
                self.assertEqual(kwargs['env']['PUPPETEER_DISABLE_HEADLESS_WARNING'], '1')
                config = Path(command[command.index('--puppeteerConfigFile') + 1])
                self.assertIn('--no-sandbox', config.read_text())
                return subprocess.CompletedProcess(command, 0, '', '')

            context = RenderContext('pdf')
            # mmdc anterior á 12, que aínda ten --pdfFit
            with patch('md2pdf.diagrams.renderers._mmdc_supports_pdf_fit',
                       return_value=True), \
                 patch('md2pdf.diagrams.base.run_process', fake_run):
                error = MermaidRenderer().render('mmdc', context,
                                                  'graph LR\nA-->B', output)
            self.assertEqual(error, '')
            self.assertTrue(output.exists())

    def test_mermaid_12_retries_pdf_without_removed_option(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            output = directory / 'diagram.pdf'
            # A axuda di que a opción existe, pero mmdc 12 rexéitaa.
            with patch('md2pdf.diagrams.renderers._mmdc_supports_pdf_fit',
                       return_value=True), \
                 patch('md2pdf.diagrams.renderers.run_tool', side_effect=[
                    "devolveu 1: error: unknown option '--pdfFit'", '']) as run:
                error = MermaidRenderer().render('mmdc',
                    RenderContext('pdf'), 'graph LR\nA-->B', output)
            self.assertEqual(error, '')
            self.assertEqual(run.call_count, 2)
            first, second = run.call_args_list
            self.assertEqual(first.args[0][:-1], second.args[0])
            self.assertEqual(first.kwargs, second.kwargs)
            self.assertNotIn('--pdfFit', second.args[0])

    def test_mermaid_without_pdf_fit_does_not_retry_on_its_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with patch('md2pdf.diagrams.renderers._mmdc_supports_pdf_fit',
                       return_value=False), \
                 patch('md2pdf.diagrams.renderers.run_tool',
                       return_value="devolveu 1: error: unknown option '--pdfFit'") as run:
                error = MermaidRenderer().render('mmdc',
                    RenderContext('pdf'), 'graph LR\nA-->B',
                    directory / 'out.pdf')
            self.assertIn('--pdfFit', error)
            self.assertEqual(run.call_count, 1)

    def test_mermaid_does_not_retry_other_pdf_errors(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with patch('md2pdf.diagrams.renderers.run_tool',
                    return_value='devolveu 1: Parse error') as run:
                error = MermaidRenderer().render('mmdc',
                    RenderContext('pdf'), 'invalid', directory/'out.pdf')
            self.assertIn('Parse error', error)
            self.assertEqual(run.call_count, 1)

    def test_non_pdf_mermaid_does_not_use_pdf_fit(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            output = directory / 'diagram.svg'
            with patch('md2pdf.diagrams.renderers.run_tool', return_value='') as run:
                MermaidRenderer().render('mmdc', RenderContext('svg'),
                                          'graph LR\nA-->B', output)
            self.assertNotIn('--pdfFit', run.call_args.args[0])

    def test_mermaid_options_passed_to_config_and_command(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            output = directory / 'diagram.svg'
            captured_config = {}

            def fake_run(command, *args, **kwargs):
                cfg_idx = command.index('-c') + 1
                cfg_path = Path(command[cfg_idx])
                self.assertTrue(cfg_path.exists())
                captured_config.update(json.loads(cfg_path.read_text(encoding='utf-8')))
                return ''

            context = RenderContext('svg',
                                    options={'theme': 'forest', 'layout': 'elk', 'look': 'handDrawn'})
            with patch('md2pdf.diagrams.renderers.run_tool', side_effect=fake_run) as run:
                error = MermaidRenderer().render('mmdc', context, 'flowchart TD\nA-->B', output)
            self.assertEqual(error, '')
            command = run.call_args.args[0]
            # Abonda coa configuración: -t só admitía catro temas antes de mmdc 12
            self.assertNotIn('-t', command)
            self.assertEqual(captured_config.get('theme'), 'forest')
            self.assertEqual(captured_config.get('layout'), 'elk')
            self.assertEqual(captured_config.get('look'), 'handDrawn')
            self.assertIn('Source Sans 3', captured_config.get('fontFamily', ''))

    def test_d2_and_graphviz_commands_use_requested_format(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            cases = ((D2Renderer(), 'd2', 'svg', '--theme=0'),
                     (GraphvizRenderer(), 'dot', 'png', '-Tpng'))
            for renderer, executable, fmt, expected in cases:
                with self.subTest(renderer=renderer.name):
                    output = directory / f'{renderer.name}.{fmt}'
                    with patch('md2pdf.diagrams.renderers.run_tool', return_value='') as run:
                        renderer.render(executable, RenderContext(fmt),
                                        'a -> b', output)
                    self.assertIn(expected, run.call_args.args[0])


if __name__ == '__main__':
    unittest.main()
