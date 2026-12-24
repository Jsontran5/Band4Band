from contextlib import nullcontext
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.ui_workspace import screenshot_directory, ui_workspace


class UIWorkspaceTests(TestCase):
    @patch.dict(os.environ, FINANCE_QA_SCREENSHOTS='')
    def test_cleanup_on_success_failure_and_interrupt(self):
        for error in (None, AssertionError, KeyboardInterrupt):
            with self.subTest(error=error):
                with self.assertRaisesRegex(error, '^stop preview$') if error else nullcontext():
                    with ui_workspace('ui-test-') as folder:
                        self.assertFalse(folder.is_relative_to(Path(__file__).resolve().parents[1] / 'data'))
                        image = screenshot_directory(folder) / 'overview.png'
                        image.touch()
                        database = folder / 'data/finance.db'
                        database.parent.mkdir()
                        database.touch()
                        if error:
                            raise error('stop preview')
                self.assertFalse(folder.exists())
                self.assertFalse(image.exists())
                self.assertFalse(database.exists())

    def test_explicit_capture_retains_only_images_and_preserves_existing_files(self):
        with TemporaryDirectory() as destination, patch.dict(os.environ, FINANCE_QA_SCREENSHOTS=destination):
            existing = Path(destination) / 'overview.png'
            existing.write_bytes(b'previous')
            with ui_workspace('ui-test-') as folder:
                (folder / 'fixture.db').touch()
                image = screenshot_directory(folder) / 'overview.png'
                image.write_bytes(b'new')
            self.assertFalse(folder.exists())
            self.assertEqual(existing.read_bytes(), b'previous')
            self.assertEqual(image.read_bytes(), b'new')
            self.assertEqual(list(Path(destination).rglob('*.db')), [])
