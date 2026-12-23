"""O front matter e metadata.yaml lense coas mesmas regras."""
import tempfile
import unittest
from pathlib import Path

from md2pdf.converter import ConversionOptions
from md2pdf.metadata import filter_options, flag, load_metadata, parse_metadata


class ParserTests(unittest.TestCase):
    def test_scalars(self):
        for source, value in [
            ('Ana # comentario', 'Ana'),
            ('"A01: Bucles" # etiqueta', 'A01: Bucles'),
            ("'IES d''Oza'", "IES d'Oza"),
            ('Tema #3', 'Tema #3'),
            ('C# e Java', 'C# e Java'),
            ('Proxecto "Alfa"', 'Proxecto "Alfa"'),
            ('[Ana, "Brais, fillo"]', 'Ana, Brais, fillo'),
        ]:
            with self.subTest(source=source):
                self.assertEqual(parse_metadata(f'author: {source}\n'), {'author': value})

    def test_empty_key_does_not_take_the_next_line(self):
        self.assertEqual(parse_metadata('title:\nauthor: Ana\n'), {'author': 'Ana'})

    def test_lists_and_folded_blocks(self):
        meta = parse_metadata('author:\n  - Ana\n  - Brais\nkeywords:\n- php\n- web\n'
                              'module: >\n  Dúas\n  liñas\n')
        self.assertEqual(meta, {'author': 'Ana, Brais', 'keywords': 'php, web',
                                'module': 'Dúas liñas'})

    def test_nested_keys_do_not_become_top_level(self):
        self.assertEqual(parse_metadata('diagrams:\n  d2:\n    title: x\ntitle: T\n'),
                         {'title': 'T'})


class LoadTests(unittest.TestCase):
    def test_front_matter_wins_key_by_key(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'U3A1.md'
            (source.parent / 'metadata.yaml').write_text('author: Xeral\n')
            (source.parent / 'u3-metadata.yaml').write_text(
                'author: Unidade\nsubtitle: Do ficheiro\nschool: IES\n', encoding='utf-8-sig')
            meta, path = load_metadata(source, '---\nauthor: Documento\n---\n\n# T\n')
        self.assertEqual(path.name, 'u3-metadata.yaml')
        self.assertEqual(meta, {'author': 'Documento', 'activity': 'Do ficheiro', 'school': 'IES'})


class OptionTests(unittest.TestCase):
    def test_flags(self):
        self.assertIs(flag({'serif': 'Yes'}, 'serif'), True)
        self.assertIs(flag({'terminal-style': 'no'}, 'terminal-blocks', 'terminal-style'), False)
        self.assertIsNone(flag({}, 'serif'))

    def test_documented_filter_options_reach_pandoc(self):
        # code-compact-threshold estaba documentada pero non chegaba ao filtro
        self.assertEqual(
            filter_options(ConversionOptions(decimal_align=False), {
                'code-compact-threshold': '25', 'code-keep-lines': '0',
                'terminal-style': 'no', 'title': 'T'}),
            {'code-compact-threshold': '25', 'code-keep-lines': '0',
             'terminal-blocks': 'false', 'decimal-align': 'false'})


if __name__ == '__main__':
    unittest.main()
