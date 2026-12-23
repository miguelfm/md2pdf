"""Onde se buscan os programas externos e como se di que hai que instalalos."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from md2pdf import programs


def program(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('')
    path.chmod(0o755)


@unittest.skipIf(sys.platform == 'win32', 'os programas de proba non teñen extensión')
class WindowsPathTests(unittest.TestCase):
    """O de Windows, simulado: cartafoles, rexistro e PATH do terminal."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        patcher = patch.dict(os.environ, {
            'ProgramFiles': str(self.root / 'Program Files'),
            'APPDATA': str(self.root / 'Roaming'), 'PATH': str(self.root / 'terminal')})
        patcher.start()
        self.addCleanup(patcher.stop)

    def extended_path(self, registry=()):
        with patch.object(programs, 'WINDOWS', True), \
                patch.object(programs, 'registry_path', return_value=list(registry)):
            programs.extend_path()
        return os.environ['PATH'].split(os.pathsep)

    def test_graphviz_is_found_although_it_is_not_in_the_path(self):
        directories = [self.root / 'Program Files' / name / 'bin'
                       for name in ('Graphviz 13', 'Graphviz 14')]
        for directory in directories:
            program(directory / 'dot')
        self.assertEqual(self.extended_path(),
                         [str(self.root / 'terminal'), str(directories[-1])])

    def test_the_one_in_the_path_is_kept(self):
        program(self.root / 'terminal' / 'dot')
        program(self.root / 'Program Files' / 'Graphviz' / 'bin' / 'dot')
        self.assertEqual(self.extended_path(), [str(self.root / 'terminal')])

    def test_what_was_installed_after_opening_the_terminal(self):
        new = str(self.root / 'novo')
        self.assertEqual(self.extended_path([str(self.root / 'terminal') + os.sep, new]),
                         [str(self.root / 'terminal'), new])

    def test_programs_next_to_the_document_are_not_run(self):
        self.extended_path()
        self.assertEqual(os.environ['NoDefaultCurrentDirectoryInExePath'], '1')


class InstallCommandTests(unittest.TestCase):
    def commands(self, system, *names, npm=None):
        with patch.object(programs, '_system', return_value=system), \
                patch('shutil.which', return_value=npm):
            return programs.install_commands(*names)

    def test_one_command_with_all_the_packages(self):
        self.assertEqual(self.commands('arch', 'pandoc', 'dot', 'mmdc', 'd2'),
                         ['sudo pacman -S --needed pandoc-cli graphviz mermaid-cli d2'])

    def test_what_has_no_package(self):
        self.assertEqual(self.commands('debian', 'dot', 'mmdc', 'd2'), [
            'sudo apt install npm graphviz', programs._OTHER_WAYS['mmdc'],
            'https://d2lang.com/tour/install'])
        self.assertEqual(self.commands('debian', 'mmdc', npm='/usr/bin/npm'),
                         [programs._OTHER_WAYS['mmdc']])

    def test_unknown_distribution(self):
        with patch.object(programs, 'WINDOWS', False):
            self.assertEqual(self.commands('', 'dot'),
                             ['dot: co xestor de paquetes da túa distribución'])

    def test_derived_distributions(self):
        for info, system in (({'ID': 'ubuntu', 'ID_LIKE': 'debian'}, 'debian'),
                             ({'ID': 'manjaro', 'ID_LIKE': 'arch'}, 'arch'),
                             ({'ID': 'rocky', 'ID_LIKE': 'rhel centos fedora'}, 'fedora'),
                             ({'ID': 'nixos'}, '')):
            with self.subTest(info['ID']), patch.object(programs, 'WINDOWS', False), \
                    patch('platform.freedesktop_os_release', return_value=info):
                self.assertEqual(programs._system(), system)

    @unittest.skipUnless(Path('/bin/bash').exists(), 'bash non está instalado')
    def test_fedora_command_expands_to_the_latex_packages(self):
        command, = self.commands('fedora', 'lualatex')
        words = subprocess.run(['bash', '-c', 'echo ' + command], capture_output=True,
                               text=True).stdout.split()
        self.assertLessEqual({f'texlive-{name}' for name in programs.LATEX_PACKAGES},
                             set(words))


if __name__ == '__main__':
    unittest.main()
