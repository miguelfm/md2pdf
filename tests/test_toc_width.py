import contextlib
import io
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from md2pdf.config import _pandoc_version
from md2pdf.converter import convert_one
from md2pdf.engines.lualatex import _build_toc_width_header
from md2pdf.metadata import _extract_md_metadata

ROOT = Path(__file__).resolve().parents[1]
TOOLS = all(shutil.which(tool) for tool in ('pandoc', 'lualatex'))


class TocHeaderTests(unittest.TestCase):
    def test_lua_path_is_hex_encoded(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / 'índice # con espazos'
            folder.mkdir()
            script = folder / 'toc-width.lua'
            script.write_text('return {}', encoding='utf-8')
            header = folder / 'toc-width.tex'
            header.write_text('@MD2PDF_TOC_LUA_HEX@', encoding='utf-8')
            with patch('md2pdf.engines.lualatex._find_asset',
                       side_effect=lambda name: folder / name):
                result = _build_toc_width_header()
            self.assertEqual(bytes.fromhex(result).decode(),
                             script.resolve().as_posix())

    def test_missing_asset_does_not_break_old_installations(self):
        with patch('md2pdf.engines.lualatex._find_asset', return_value=None):
            self.assertIsNone(_build_toc_width_header())

    def test_front_matter_can_disable_automatic_width(self):
        self.assertEqual(_extract_md_metadata('---\ntoc-auto-width: false\n---\n\n# Tema\n')['toc-auto-width'], 'false')


class TocRetryTests(unittest.TestCase):
    def run_results(self, results):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'test.md'
            source.write_text('# Tema\n\nTexto.\n', encoding='utf-8')
            output = source.with_suffix('.pdf')
            observed = []

            def execute(command, **kwargs):
                Path(build.call_args.kwargs['output_path']).write_bytes(b'%PDF-test')
                observed.append(list(command))
                return results[len(observed)-1]

            with patch('md2pdf.converter.build_lualatex_cmd',
                       return_value=['pandoc', str(source)]) as build, \
                 patch('md2pdf.converter.run_process', side_effect=execute), \
                 contextlib.redirect_stdout(io.StringIO()), \
                 contextlib.redirect_stderr(io.StringIO()):
                result = convert_one(source, output, ROOT / 'md2pdf.latex')
            for command in observed[1:]:
                self.assertIn('-H', command)
                self.assertFalse(Path(command[-1]).exists(), 'o temporal debe borrarse')
            return result, observed

    def test_unstable_references_retry_with_fixed_width(self):
        warning = SimpleNamespace(returncode=0, stdout='', stderr='[WARNING] MD2PDF_TOC_UNSTABLE')
        stable = SimpleNamespace(returncode=0, stdout='', stderr='')
        result, calls = self.run_results([warning, stable])
        self.assertTrue(result)
        self.assertEqual(len(calls), 2)

    def test_repeated_instability_is_a_failure(self):
        warning = SimpleNamespace(returncode=0, stdout='', stderr='[WARNING] MD2PDF_TOC_UNSTABLE')
        result, calls = self.run_results([warning, warning])
        self.assertFalse(result)
        self.assertEqual(len(calls), 2)

    def test_latex_error_is_not_retried(self):
        error = SimpleNamespace(returncode=1, stdout='', stderr='! LaTeX Error: test')
        result, calls = self.run_results([error])
        self.assertFalse(result)
        self.assertEqual(len(calls), 1)


@unittest.skipUnless(TOOLS, 'precisa Pandoc e LuaLaTeX')
class TocWidthPdfTests(unittest.TestCase):
    def convert(self, directory, name, text):
        source = Path(directory) / (name + '.md')
        source.write_text(text, encoding='utf-8')
        result = subprocess.run([sys.executable, '-m', 'md2pdf', str(source)],
                                cwd=ROOT, capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('MD2PDF_TOC_UNSTABLE', result.stderr)
        return source.with_suffix('.pdf'), result

    @staticmethod
    def entry_gap(page, title):
        groups = {}
        for block in page.get_text('dict')['blocks']:
            for line in block.get('lines', []):
                for span in line['spans']:
                    groups.setdefault(round(span['origin'][1], 1), []).append(span)
        for spans in groups.values():
            spans.sort(key=lambda s: s['bbox'][0])
            matches = [s for s in spans if title in s['text']]
            if matches:
                self_title = max(s['bbox'][2] for s in matches)
                page_number = spans[-1]
                if page_number['text'].strip().isdigit():
                    return (page_number['bbox'][0]-self_title)*25.4/72
        raise AssertionError('o título non aparece enteiro nunha liña do índice')

    def test_default_optimizes_and_optout_preserves_reference(self):
        import pymupdf
        title = 'Métodos que consultan e métodos que modifican'
        body = '# Proba\n\n## Introdución\n\nTexto.\n\n## Usar un obxecto\n\n### ' + title + '\n\nTexto.\n'
        with tempfile.TemporaryDirectory() as directory:
            with ThreadPoolExecutor() as pool:
                auto = pool.submit(self.convert, directory, 'automatico', body)
                fixed = pool.submit(self.convert, directory, 'fixo',
                                    '---\ntoc-auto-width: false\n---\n\n' + body)
            auto_path, result = auto.result()
            fixed_path, _ = fixed.result()
            self.assertNotIn('md2pdf TOC:', result.stderr)
            with pymupdf.open(auto_path) as auto, pymupdf.open(fixed_path) as fixed:
                auto_gap = self.entry_gap(auto[0], title)
                fixed_gap = self.entry_gap(fixed[0], title)
                self.assertGreaterEqual(auto_gap, 5.7)
                self.assertLess(auto_gap, fixed_gap-5)
                self.assertEqual(len(auto), len(fixed))
                for index in range(1, len(auto)):
                    self.assertEqual(auto[index].get_pixmap().samples, fixed[index].get_pixmap().samples)

    @staticmethod
    def toc_lines(page):
        groups = {}
        for block in page.get_text('dict')['blocks']:
            for line in block.get('lines', []):
                for span in line['spans']:
                    if span['text'].strip():
                        groups.setdefault(round(span['origin'][1], 1), []).append(span)
        lines = []
        for y in sorted(groups):
            spans = sorted(groups[y], key=lambda s: s['bbox'][0])
            lines.append((' '.join(s['text'].strip() for s in spans),
                          spans[0]['bbox'][0], max(s['bbox'][2] for s in spans)))
        return lines

    def test_entries_without_page_number_gap_wrap_at_phrase_boundaries(self):
        import pymupdf
        title = 'Fundamentos da programación orientada a obxectos'
        endings = ['', 'con', 'para', 'Java', 'sobre', 'simples']
        body = '# Proba\n\n' + ''.join('## Sección\n\nTexto.\n\n### ' + (title + ' ' + ending).strip() + '\n\nTexto.\n\n'
                                       for ending in endings)
        with tempfile.TemporaryDirectory() as directory:
            path, result = self.convert(directory, 'separacion', body)
            self.assertNotIn('md2pdf TOC:', result.stderr)
            with pymupdf.open(path) as pdf:
                lines = [line[0] for page in pdf if 'Índice' in page.get_text() for line in self.toc_lines(page)]
                for ending in endings:
                    full = (title + ' ' + ending).strip()
                    self.assertGreaterEqual(self.entry_gap(pdf[0], full.split()[-1]), 5.7, full)
            wrapped = 0
            for line in lines:
                words = line.split()
                if line.startswith(('Proba', 'Índice')) or len(words) < 2:
                    continue
                if not words[-1].isdigit():
                    # Primeira liña dunha entrada partida
                    wrapped += 1
                    self.assertNotIn(words[-1], {'a', 'da', 'con', 'para'}, line)
                elif not re.fullmatch(r'\d+(\.\d+)*', words[0]):
                    # Liña final dunha entrada partida
                    self.assertGreater(len(words), 2, line)
            self.assertGreater(wrapped, 0)

    def test_last_word_and_function_words_stay_with_their_phrase(self):
        import pymupdf
        title = 'Primeira e última ocorrencia: a mesma busca en dous sentidos'
        body = '# Proba\n\n## Buscar\n\nTexto.\n\n### ' + title + '\n\nTexto.\n\n### Contar: continuar despois de atopar\n\nTexto.\n'
        with tempfile.TemporaryDirectory() as directory:
            path, result = self.convert(directory, 'palabras', body)
            with pymupdf.open(path) as pdf:
                texts = [line[0] for line in self.toc_lines(pdf[0])]
            self.assertIn('1.1 Primeira e última ocorrencia:', texts)
            self.assertIn('a mesma busca en dous sentidos 1', texts)

    def test_actual_three_digit_page_numbers_are_reserved(self):
        import pymupdf
        text = '# Cifras\n\n\\setcounter{page}{999}\n\n## Introdución\n\nTexto.\n\n## Remate\n\nTexto.\n'
        with tempfile.TemporaryDirectory() as directory:
            path, result = self.convert(directory, 'cifras', text)
            self.assertNotIn('md2pdf TOC:', result.stderr)
            with pymupdf.open(path) as pdf:
                self.assertIn('999', pdf[0].get_text())
                self.assertGreaterEqual(self.entry_gap(pdf[0], 'Introdución'), 5.7)

    @unittest.skipIf(_pandoc_version() < (3, 1, 11), 'Pandoc non reenvía os avisos de LaTeX')
    def test_vertical_math_falls_back_explicitly(self):
        text = '# Fórmula\n\n## Fracción $\\frac{1}{2}$\n\nTexto.\n'
        with tempfile.TemporaryDirectory() as directory:
            path, result = self.convert(directory, 'formula', text)
            self.assertTrue(path.exists())
            self.assertIn('unsupported', result.stderr)

    def test_stable_pass_reuses_the_verified_width(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.md'
            source.write_text('# Caché\n\n## Introdución\n\nTexto.\n\n## Remate\n\nTexto.\n', encoding='utf-8')
            tex = source.with_name('cache.tex')
            prepared = subprocess.run([sys.executable, '-m', 'md2pdf', str(source), '-o', str(tex)],
                                      cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            reports = []
            for _ in range(3):
                result = subprocess.run(['lualatex', '-interaction=nonstopmode', '-halt-on-error', tex.name],
                                        cwd=directory, capture_output=True, text=True, timeout=45)
                self.assertEqual(result.returncode, 0, result.stdout[-2000:])
                log = tex.with_suffix('.log').read_text(encoding='utf-8')
                reports.append(re.sub(r'\s+', '', log))
            self.assertIn('cached=true', reports[-1])
            self.assertIn('fallback=0', reports[-1])
            second = int(re.search(r'trials=(\d+)', reports[1]).group(1))
            third = int(re.search(r'trials=(\d+)', reports[2]).group(1))
            self.assertLess(third, second)
            self.assertLessEqual(third, 4)


if __name__ == '__main__':
    unittest.main()
