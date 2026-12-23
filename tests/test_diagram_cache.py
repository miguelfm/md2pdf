"""Onde se gardan os diagramas, canto duran e como se interrompen."""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from md2pdf import process
from md2pdf.cache import MAX_AGE_DAYS, cache_dir, prune
from md2pdf.diagrams import processor


@unittest.skipUnless(sys.platform.startswith('linux'), 'rutas de Linux')
class CacheDirTests(unittest.TestCase):
    def test_personal_directory_with_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with patch.dict(os.environ, {'XDG_CACHE_HOME': directory}):
                self.assertEqual(cache_dir(), root / 'md2pdf' / 'diagrams')
            blocked = root / 'ficheiro'
            blocked.write_text('')
            with patch.dict(os.environ, {'XDG_CACHE_HOME': str(blocked)}):
                self.assertEqual(cache_dir(root), root)


class PruneTests(unittest.TestCase):
    def test_only_what_is_old_and_ours(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = time.time() - (MAX_AGE_DAYS + 1) * 86400
            for name in ('vello.pdf', 'vello.json', 'novo.pdf', 'vello.txt'):
                (root / name).write_text('')
            (root / 'render-x').mkdir()
            for name in ('vello.pdf', 'vello.json', 'vello.txt', 'render-x'):
                os.utime(root / name, (old, old))
            prune(root)
            self.assertEqual({path.name for path in root.iterdir()}, {'novo.pdf', 'vello.txt'})


class StoreTests(unittest.TestCase):
    def test_a_diagram_that_another_conversion_is_reading(self):
        # En Windows non se pode substituír ata que a outra o pecha
        with patch('os.replace', side_effect=[PermissionError, PermissionError, None]) as replace:
            processor._store(Path('novo.pdf'), Path('gardado.pdf'))
        self.assertEqual(replace.call_count, 3)
        with patch('os.replace', side_effect=PermissionError), patch('time.sleep'), \
                self.assertRaises(PermissionError):
            processor._store(Path('novo.pdf'), Path('gardado.pdf'))


@unittest.skipUnless(os.name == 'posix', 'grupos de procesos de POSIX')
class InterruptionTests(unittest.TestCase):
    def test_input_and_timeout(self):
        self.assertEqual(process.run(['cat'], input='ola').stdout, 'ola')
        self.assertEqual(process.run(['cat']).stdout, '')
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / 'pid'
            with self.assertRaises(subprocess.TimeoutExpired):
                process.run(['sh', '-c', f'sleep 60 & echo $! > {pid_file}; wait'], timeout=0.5)
            with self.assertRaises(ProcessLookupError):      # o neto tampouco queda
                os.kill(int(pid_file.read_text()), 0)

    def test_interrupted_batch_leaves_nothing_running(self):
        started = threading.Barrier(3)

        def work(job):
            if job < 3:
                started.wait(5)
            if job == 0:                        # coma Ctrl+C no medio do lote
                raise KeyboardInterrupt
            return process.run(['sleep', '60'])

        begin = time.monotonic()
        with self.assertRaises(KeyboardInterrupt):
            process.parallel(work, range(6), workers=3)
        self.assertLess(time.monotonic() - begin, 10)
        self.assertFalse(process._running)
        self.assertEqual(process.run(['echo', 'segue']).stdout, 'segue\n')


if __name__ == '__main__':
    unittest.main()
