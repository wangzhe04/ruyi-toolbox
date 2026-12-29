"""The folder of the graphics card queue can be opened by the person whose program made it."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ruyi_asr_shim import ruyi_compute as compute


class QueueFolder(unittest.TestCase):
    """A folder that only its maker may open shuts the same person out when the maker was a run as administrator."""

    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.area = Path(area.name)/"plain"
        os.mkdir(self.area)

    @unittest.skipUnless(os.name == "nt", "access lists of Windows")
    def test_it_has_the_rights_of_the_folder_around_it(self):
        def rights(folder):
            # The name alone, because the output has the code page of the console and the whole path may not fit into it.
            return subprocess.run(["icacls", folder.name], cwd=folder.parent, capture_output=True, check=True).stdout.replace(folder.name.encode(), b"").split()
        os.mkdir(self.area/"plain")
        with compute._gate(self.area/"queue"):
            pass
        self.assertEqual(rights(self.area/"queue"), rights(self.area/"plain"))

    @unittest.skipUnless(os.name == "nt", "a run as administrator on Windows")
    def test_a_refusal_says_what_to_do(self):
        with patch.object(compute.os, "open", side_effect=PermissionError(13, "Permission denied")), self.assertRaisesRegex(PermissionError, "ran as administrator.*delete that folder") as caught:
            with compute._gate(self.area/"queue"):
                self.fail()
        self.assertIn(str(self.area/"queue"), str(caught.exception))

    def test_a_link_is_still_refused_as_one(self):
        with patch.object(compute, "_check", side_effect=PermissionError("GPU queue must be private and not a link")), self.assertRaisesRegex(PermissionError, "not a link"):
            with compute._gate(self.area/"queue"):
                self.fail()
