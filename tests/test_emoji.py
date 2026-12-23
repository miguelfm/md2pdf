"""emoji.lua: iconas no texto do PDF e equivalentes no código."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILTER = ROOT / 'emoji.lua'


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class EmojiTests(unittest.TestCase):
    def render(self, markdown, target='latex'):
        return subprocess.run(
            ['pandoc', '-f', 'markdown', '-t', target, f'--lua-filter={FILTER}'],
            input=markdown, capture_output=True, text=True, check=True).stdout

    def test_icons_in_text_and_words_in_code(self):
        latex = self.render('## 🎯 Tarefa\n\nOllo ⚠️ e `✅ ben`.\n\n```\n🔒 pechado\n```\n')
        self.assertIn(r'\icontarget', latex)
        self.assertIn(r'\iconwarning', latex)
        self.assertIn(r'\texttt{{[}OK{]}\ ben}', latex)
        self.assertIn('[lock] pechado', latex)
        self.assertNotRegex(latex, '[🎯⚠✅🔒\ufe0f]')

    def test_only_the_text_changes(self):
        latex = self.render('[ver](https://a.gal/✅.html) e 🦊 €')
        self.assertIn('https://a.gal/✅.html', latex)
        self.assertIn('🦊 €', latex)

    def test_other_formats_keep_the_emoji(self):
        self.assertIn('⚠️ e <code>✅</code>', self.render('⚠️ e `✅`', 'html'))

    def test_every_icon_is_defined_in_the_preamble(self):
        used = set(re.findall(r"'(icon\w+)'", FILTER.read_text(encoding='utf-8')))
        preamble = (ROOT / 'md2pdf-preamble.tex').read_text(encoding='utf-8')
        defined = {f'icon{name}' for name in re.findall(r'\\mdpdfnewicon\{(\w+)\}', preamble)}
        self.assertTrue(used)
        self.assertEqual(used - defined, set())


if __name__ == '__main__':
    unittest.main()
