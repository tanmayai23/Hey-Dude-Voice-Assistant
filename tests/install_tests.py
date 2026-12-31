"""The installed app keeps its data outside the program folder.  Run: python -m unittest tests.install_tests"""
import glob
import importlib
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

from Backend import desktop, paths


class InstallTests(unittest.TestCase):
    def tearDown(self):
        importlib.reload(paths)

    def test_from_source_everything_is_in_the_project_folder(self):
        self.assertFalse(paths.INSTALLED)
        self.assertEqual(paths.DATA, paths.PROGRAM)
        self.assertTrue(os.path.exists(os.path.join(paths.PROGRAM, "run.py")))

    def test_installed_data_survives_an_update(self):
        local, before = tempfile.mkdtemp(), os.getcwd()
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.dict(os.environ, {"LOCALAPPDATA": local}):
            importlib.reload(paths)
            try:
                paths.prepare()
                self.assertEqual(os.path.realpath(os.getcwd()), os.path.realpath(os.path.join(local, "HeyDude")))
            finally:
                os.chdir(before)
        self.assertNotEqual(paths.DATA, paths.PROGRAM)

    def command(self):
        """What is saved for "Start with Windows"."""
        with mock.patch.object(desktop, "winreg") as registry:
            desktop.start_with_windows(True)
        return registry.SetValueEx.call_args[0][-1]

    def test_start_with_windows(self):
        self.assertIn('run.py" --background', self.command())
        with mock.patch.object(paths, "INSTALLED", True), mock.patch.object(sys, "executable", r"C:\Apps\Tarang\Tarang.exe"):
            self.assertEqual(self.command(), r'"C:\Apps\Tarang\Tarang.exe" --background')

    def test_every_function_the_window_calls_exists(self):
        import eel
        import main  # noqa: F401
        called = set()
        for file in glob.glob(os.path.join(paths.PROGRAM, "Frontend", "*.js")):
            with open(file, encoding="utf-8") as script:
                code = re.sub(r"^\s*//.*$", "", script.read(), flags=re.M)
            called |= set(re.findall(r"\beel\.(\w+)\(", code))
        with open(main.__file__, encoding="utf-8") as file:
            in_start = set(re.findall(r"@eel\.expose\n    def (\w+)", file.read()))  # registered when the app starts
        self.assertIn("get_contacts", called)
        self.assertEqual(called - set(eel._exposed_functions) - in_start - {"expose"}, set())


if __name__ == "__main__":
    unittest.main()
