"""As paletas --night e --print cambian todas as cores do preámbulo."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKGROUNDS = {'code-bg', 'terminal-bg', 'inline-bg', 'quote-bg', 'hl-line-bg'}


class PaletteTests(unittest.TestCase):
    def test_palettes_redefine_every_background(self):
        css = (ROOT / 'md2pdf.css').read_text(encoding='utf-8')
        for palette in ('night', 'print'):
            with self.subTest(palette=palette):
                tex = (ROOT / f'md2pdf-{palette}.tex').read_text(encoding='utf-8')
                colors = dict(re.findall(r'\\(?:definecolor|colorlet)\{([\w-]+)\}(?:\{\w+\})?\{([^}]+)\}', tex))
                self.assertLessEqual(BACKGROUNDS, set(colors))
                self.assertIn(r'\renewcommand{\tablestripecolor}', tex)
                # O PDF e o HTML levan as mesmas cores
                for tex_name, css_name in (('terminal-bg', 'terminal-bg'), ('hl-line-bg', 'hl-bg')):
                    self.assertIn(f'--{css_name}: #{colors[tex_name].lower()};', css)

    def test_preamble_has_no_other_background(self):
        preamble = (ROOT / 'md2pdf-preamble.tex').read_text(encoding='utf-8')
        defined = set(re.findall(r'\\(?:definecolor|colorlet)\{([\w-]+-bg)\}', preamble))
        self.assertLessEqual(defined, BACKGROUNDS)
        self.assertNotRegex(preamble, r'colback=(?!code-bg|quote-bg|inline-bg)')


if __name__ == '__main__':
    unittest.main()
