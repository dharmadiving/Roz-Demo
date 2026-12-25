import io
import unittest
import zipfile
from tools import release


class ReleaseTests(unittest.TestCase):
    def test_private_values_rejected(self):
        for text in ("someone@" + "example.org", "C:" + "/Users/example", "ghp_" + "Z"*30,
                     "-----BEGIN " + "PRIVATE KEY-----"):
            with self.assertRaises(ValueError):
                release.check("example.md", text)

    def test_only_reviewed_inputs(self):
        files = release.collect()
        self.assertEqual(set(files), set(release.FILES))
        self.assertFalse(any(".git" in path.split("/") for path in files))
        self.assertFalse(any(path.endswith((".docx", ".pdf", ".json", ".env")) for path in files))
        with zipfile.ZipFile(io.BytesIO(release.bundle(files))) as archive:
            self.assertEqual(set(archive.namelist()), set(files) | {"SHA256SUMS"})
            lines = archive.read("SHA256SUMS").decode().splitlines()
            self.assertEqual(len(lines), len(files))
            for line in lines:
                sha, path = line.split("  ", 1)
                self.assertEqual(sha, release.digest(archive.read(path)))

    def test_unexpected_imports_blocked(self):
        with self.assertRaises(ValueError):
            release.check("roz_runner/example.py", "import example_dependency")
        with self.assertRaises(ValueError):
            release.check("roz_runner/example.py", "import subprocess")

