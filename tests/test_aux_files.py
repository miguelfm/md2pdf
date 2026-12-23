"""Que auxiliares de LaTeX se gardan, cales se aproveitan e cando se borran."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from md2pdf import aux_files
from tests.test_latex_passes import PassesCase
from tests.test_pipeline import PipelineCase, pymupdf


class AuxFilesCase(PipelineCase):
    def setUp(self):
        super().setUp()
        (self.root / 'tmp').mkdir()
        # Os documentos temporais non gardan nada: que o de proba non o sexa
        self.patch('tempfile.tempdir', str(self.root / 'tmp'))
        self.patch('md2pdf.aux_files.user_cache', lambda: self.root / 'cache')

    def patch(self, target, value):
        patcher = mock.patch(target, value)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def entries(self):
        return list(self.root.glob('cache/latex/*'))


class StoreTests(AuxFilesCase):
    CONTENT = '\\relax á\n'.encode() + b'\xff'

    def folder(self, *names):
        directory = Path(tempfile.mkdtemp())
        for name in names:
            (directory / name).write_bytes(self.CONTENT)
        return directory

    def save(self, source, *names):
        aux_files.save(source, self.folder('input.aux', 'input.final', *names))

    def restored(self, source):
        directory = self.folder()
        found = aux_files.restore(source, directory)
        files = {path.name: path.read_bytes() for path in directory.iterdir()}
        self.assertEqual(found, bool(files))
        return files

    def test_only_the_auxiliaries_one_set_per_document(self):
        one, other = self.root / 'un.md', self.root / 'outro.md'
        self.save(one, 'input.toc', 'input.tex', 'input.log', 'input.pdf', 'foto.png')
        self.save(one, 'input.toc')
        self.assertEqual(self.restored(one),
                         {'input.aux': self.CONTENT, 'input.toc': self.CONTENT})
        self.assertEqual(self.restored(other), {})
        self.assertEqual(len(self.entries()), 1)
        aux_files.discard(one)
        aux_files.discard(one)
        self.assertEqual((self.entries(), self.restored(one)), ([], {}))

    @unittest.skipUnless(os.name == 'posix', 'permisos de POSIX')
    def test_other_accounts_cannot_read_them(self):
        self.save(self.root / 'doc.md')
        self.assertEqual((self.root / 'cache/latex').stat().st_mode & 0o777, 0o700)

    def test_nothing_is_saved_without_a_final_pdf_or_for_a_temporary_document(self):
        aux_files.save(self.root / 'doc.md', self.folder('input.aux'))
        self.save(self.root / 'tmp/doc.md')
        self.assertEqual(self.entries(), [])

    def test_damaged_or_from_another_version(self):
        source = self.root / 'doc.md'
        self.save(source)
        entry, = self.entries()
        good = entry.read_bytes()
        for damaged in (b'', good[:-9], b'\xff', b'7', b'["x"]', b'["x", 7]', b'{}'):
            entry.write_bytes(damaged)
            self.assertEqual(self.restored(source), {}, damaged)
        entry.write_bytes(good)
        self.assertIn('input.aux', self.restored(source))
        program = self.root / 'lualatex'
        program.write_text('outro LaTeX')
        self.patch('md2pdf.aux_files.shutil.which', lambda name: str(program))
        self.assertEqual(self.restored(source), {})

    def test_a_cache_that_cannot_be_used_is_not_an_error(self):
        source, locked = self.root / 'doc.md', PermissionError('en uso')
        with mock.patch.object(Path, 'read_bytes', side_effect=locked):
            self.save(source)
        self.assertEqual(self.entries(), [])
        self.save(source)
        with mock.patch.object(Path, 'unlink', side_effect=locked):
            aux_files.discard(source)
        shutil.rmtree(self.root / 'cache')
        (self.root / 'cache').write_text('un ficheiro')
        self.save(source)
        self.assertEqual(self.restored(source), {})
        aux_files.discard(source)


class ConversionTests(AuxFilesCase):
    """Cun Pandoc finxido, que deixa os auxiliares e di se o PDF é o definitivo."""

    def runs(self, *outcomes, fails=False):
        """Converte e devolve, por cada vez que se chama a Pandoc, se partiu de algo."""
        started = []

        def pandoc(command, **_):
            option = '--pdf-engine-opt=-output-directory='
            directory = Path(next(arg for arg in command if arg.startswith(option))
                             .removeprefix(option))
            started.append((directory / 'input.aux').exists())
            outcome = outcomes[len(started) - 1]
            if outcome == 'prazo':
                raise subprocess.TimeoutExpired(command, 1)
            (directory / 'input.aux').write_text('\\relax\n')
            if outcome == 'definitivo':
                (directory / 'input.final').write_text('rexistro')
            Path(command[command.index('-o') + 1]).write_bytes(b'%PDF-')
            return subprocess.CompletedProcess(command, outcome == 'erro', '', '')

        with mock.patch('md2pdf.converter.run_process', pandoc):
            try:
                self.convert('# T\n\nTexto.\n', '.pdf')
            except AssertionError:
                self.assertTrue(fails)
            else:
                self.assertFalse(fails)
        self.assertEqual(len(started), len(outcomes))
        return started

    def test_the_second_conversion_starts_from_the_first(self):
        self.assertEqual(self.runs('definitivo'), [False])
        self.assertEqual(self.runs('definitivo'), [True])
        self.assertEqual({path.name for path in self.root.iterdir()},
                         {'cache', 'tmp', 'doc.md', 'doc.pdf'})

    def test_if_they_do_not_work_it_starts_again_from_nothing(self):
        for outcome in ('erro', 'a medias'):
            with self.subTest(outcome):
                self.runs('definitivo')
                self.assertEqual(self.runs(outcome, 'definitivo'), [True, False])
                self.assertEqual(self.runs(outcome, 'a medias'), [True, False])
                self.assertEqual(self.entries(), [])

    def test_a_document_with_an_error_or_too_slow_leaves_nothing(self):
        self.runs('definitivo')
        self.assertEqual(self.runs('erro', 'erro', fails=True), [True, False])
        self.assertEqual(self.entries(), [])
        self.runs('definitivo')
        self.assertEqual(self.runs('prazo', fails=True), [True])    # non se agarda outra vez
        self.assertEqual(self.entries(), [])


@unittest.skipUnless(pymupdf, 'falta PyMuPDF')
class LatexTests(PassesCase, AuxFilesCase):
    DOCUMENT = '# T\n\n## Un\n\nTexto.\n\n## Dous\n\nVólvese a [Un](#un).\n'

    def full_runs(self, markdown, **options):
        return self.passes(markdown, **options)[0].count(True)

    def words(self):
        """As palabras de cada páxina, coa súa posición."""
        with pymupdf.open(self.root / 'doc.pdf') as pdf:
            return [page.get_text('words') for page in pdf]

    def test_one_run_is_enough_if_the_contents_do_not_change(self):
        self.assertEqual(self.full_runs(self.DOCUMENT), 2)
        before = self.words()
        self.assertEqual(self.full_runs(self.DOCUMENT), 1)
        self.assertEqual(self.words(), before)
        self.assertEqual(self.full_runs(self.DOCUMENT.replace('Texto', 'Cambio')), 1)
        self.assertIn('Cambio.', [word[4] for word in self.words()[1]])

    def test_a_new_title_gets_to_the_contents(self):
        self.passes(self.DOCUMENT)
        changed = self.DOCUMENT.replace('## Dous', '## Antes\n\nTexto.\n\n## Dous')
        self.assertEqual(self.full_runs(changed), 2)
        reused = self.words()
        self.assertIn('Antes', [word[4] for word in reused[0]])
        aux_files.discard(self.root / 'doc.md')
        self.passes(changed)
        self.assertEqual(self.words(), reused)

    def test_they_are_valid_for_other_options(self):
        self.passes(self.DOCUMENT)
        self.assertEqual(self.full_runs(self.DOCUMENT, print_mode=True), 1)
        self.assertEqual(self.full_runs(self.DOCUMENT, toc=False), 2)
        self.assertEqual(self.full_runs(self.DOCUMENT), 2)

    def test_files_that_break_latex_are_replaced(self):
        self.passes(self.DOCUMENT)
        before, (entry,) = self.words(), self.entries()
        version, files = json.loads(entry.read_text(encoding='utf-8'))
        files['input.aux'] += '\\ordequenonhai\n'
        entry.write_text(json.dumps([version, files]), encoding='utf-8')
        self.passes(self.DOCUMENT)
        self.assertEqual(self.words(), before)
        self.assertNotIn('ordequenonhai', entry.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
