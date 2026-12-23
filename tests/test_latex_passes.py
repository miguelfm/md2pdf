"""latex-passes.lua: que pasadas de LaTeX se aforran e cales non."""
import os
import shutil
import sys
import unittest
from unittest import mock

from md2pdf.config import _pandoc_version
from md2pdf.engines import lualatex
from tests.test_pipeline import PipelineCase

# Fai as veces de lualatex, e apunta se a pasada foi completa: as que se saltan
# repiten o rexistro da anterior a continuación do seu
SPY = """#!{python}
import os, subprocess, sys
code = subprocess.run([{real!r}, *sys.argv[1:]]).returncode
directory = sys.argv[sys.argv.index('-output-directory') + 1]
with open(os.path.join(directory, 'input.log'), encoding='utf-8', errors='replace') as log:
    full = log.read().count('This is Lua') == 1
with open({log!r}, 'a') as log:
    print('completa' if full else 'saltada', file=log)
sys.exit(code)
"""


@unittest.skipIf(sys.platform == 'win32', 'lualatex substitúese por un script')
@unittest.skipUnless(shutil.which('pandoc') and shutil.which('lualatex'),
                     'faltan pandoc ou lualatex')
class PassesCase(PipelineCase):
    def setUp(self):
        super().setUp()
        self.log, spy = self.root / 'pasadas', self.root / 'bin/lualatex'
        spy.parent.mkdir()
        spy.write_text(SPY.format(python=sys.executable, real=shutil.which('lualatex'),
                                  log=str(self.log)), encoding='utf-8')
        spy.chmod(0o755)

    def passes(self, markdown, **options):
        """Se foi completa cada pasada que lanzou Pandoc, e os avisos."""
        self.log.unlink(missing_ok=True)
        path = os.pathsep.join([str(self.root / 'bin'), os.environ['PATH']])
        with mock.patch.dict(os.environ, PATH=path):
            _, messages = self.convert(markdown, '.pdf', **options)
        return self.runs(), messages

    def runs(self):
        return [run == 'completa' for run in self.log.read_text(encoding='utf-8').split()]


class LatexPassesTests(PassesCase):
    def test_the_third_one_is_skipped_and_keeps_the_warnings(self):
        passes, messages = self.passes(
            '# T\n\n## Un\n\n```{=latex}\n\\noindent\\hbox to 25cm{ancho\\hfill fin}\n```\n\n'
            '## Dous\n\nTexto.\n')
        self.assertEqual(passes, [True, True, False])
        if _pandoc_version() >= (3, 1, 11):     # antes non os reenvía
            self.assertIn('sae do papel', messages)

    def test_trying_widths_for_the_contents_does_not_rename_the_anchors(self):
        # O título do índice leva áncora desde KOMA-Script 3.49.3; aquí, sempre
        anchor = '\\AfterTOCHead{\\phantomsection}\n'
        with mock.patch.object(lualatex, 'TITLE_BLOCK', anchor + lualatex.TITLE_BLOCK):
            passes, _ = self.passes('# T\n\n## Un\n\nTexto.\n\n## Dous\n\nTexto.\n',
                                    section_numbering='')
        self.assertEqual(passes, [True, True, False])

    def test_it_is_not_skipped_when_the_references_still_move(self):
        # O que se escribe na segunda pasada depende do que se leu na primeira
        passes, _ = self.passes(
            '# T\n\n## Un\n\n```{=latex}\n\\makeatletter\n'
            '\\@ifundefined{r@fin}{}{\\newpage A\\newpage B}\n\\makeatother\n```\n\n'
            '## Dous {#fin}\n\nTexto.\n')
        self.assertEqual(passes[:3], [True, True, True])

    def test_an_error_is_not_repeated_but_is_still_an_error(self):
        # Pandoc só mira o resultado da última
        with self.assertRaisesRegex(AssertionError, 'ordequenonhai'):
            self.passes('# T\n\n## Un\n\n`\\ordequenonhai`{=latex}\n')
        self.assertEqual(self.runs(), [True, True, False])

    def test_an_exported_tex_always_runs_in_full(self):
        self.assertNotIn('dofile', self.convert('# T\n\nTexto.\n', '.tex', toc=False)[0]
                         .read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
