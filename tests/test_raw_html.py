"""raw-html.lua: saltos de liña con <br> e avisos do texto que se perde."""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('pandoc'), 'pandoc non está instalado')
class RawHtmlTests(unittest.TestCase):
    def run_filter(self, markdown, target='latex'):
        result = subprocess.run(
            ['pandoc', '-f', 'markdown', '-t', target,
             f'--lua-filter={ROOT / "raw-html.lua"}'],
            input=markdown, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout, result.stderr

    def test_br_becomes_a_line_break_without_the_spaces_around_it(self):
        for source in ('un <br> dous', 'un<br/>dous', 'un <BR>\ndous'):
            native, _ = self.run_filter(source, 'native')
            self.assertIn('[ Str "un" , LineBreak , Str "dous" ]', native, source)
        native, _ = self.run_filter('**un <br> dous**', 'native')
        self.assertIn('Strong [ Str "un" , LineBreak , Str "dous" ]', native)

    def test_br_is_untouched_in_html(self):
        self.assertIn('un <br> dous', self.run_filter('un <br> dous', 'html')[0])

    def test_text_taken_for_a_tag_is_reported(self):
        for source, lost in (('Unha List<String> aquí.', '<String>'),
                             ('Empeza por <?php echo\n\n1; e remata > así.', '<?php'),
                             ('A etiqueta <table> ábrese.', '<table>')):
            for target in ('latex', 'html', 'docx'):
                with self.subTest(source=source, target=target):
                    # docx é binario: chega coas mensaxes
                    result = subprocess.run(
                        ['pandoc', '-t', target, '-o', '-',
                         f'--lua-filter={ROOT / "raw-html.lua"}'],
                        input=source.encode(), capture_output=True)
                    self.assertIn(lost, result.stderr.decode())

    def test_elements_without_output_are_reported_only_where_they_are_lost(self):
        source = 'Un vídeo: <iframe src="x"></iframe>'
        self.assertIn('<iframe', self.run_filter(source)[1])
        self.assertEqual(self.run_filter(source, 'html')[1], '')

    def test_ordinary_html_is_silent(self):
        source = ('<!-- nota -->\n\nPreme <kbd>Ctrl</kbd> e <span class="x">isto</span>.\n\n'
                  '<div align="center">\n\nTexto\n\n</div>\n\n`List<String>`\n')
        self.assertEqual(self.run_filter(source)[1], '')

    def test_each_loss_is_reported_once(self):
        _, stderr = self.run_filter('List<String>, Set<String>, Map<String>')
        self.assertEqual(stderr.count('<String>'), 1)


if __name__ == '__main__':
    unittest.main()
