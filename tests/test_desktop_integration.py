import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from desktop_integration import APP_ID, install_desktop


class DesktopIntegrationTests(unittest.TestCase):
    def test_install_creates_a_valid_menu_entry_and_icon_without_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project with spaces"
            interpreter = project / ".venv/bin/python"
            interpreter.parent.mkdir(parents=True)
            interpreter.symlink_to(sys.executable)
            (project / "main.py").touch()
            (project / f"{APP_ID}.png").write_bytes(Path(__file__).parents[1].joinpath(f"{APP_ID}.png").read_bytes())
            entry = install_desktop(project, root / "data")
            content = entry.read_text()
            self.assertIn(f'Exec="{interpreter}" "{project / "main.py"}"', content)
            self.assertIn("Terminal=false", content)
            self.assertTrue((root / "data/icons/hicolor/128x128/apps" / f"{APP_ID}.png").is_file())
            validator = shutil.which("desktop-file-validate")
            if validator:
                result = subprocess.run([validator, str(entry)], capture_output=True)
                self.assertEqual(result.returncode, 0, result.stdout.decode())
            self.assertTrue(os.access(entry, os.R_OK))
