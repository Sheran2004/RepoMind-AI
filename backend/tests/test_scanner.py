"""Original scanner smoke tests migrated to standard-library unittest."""
from io import BytesIO
from zipfile import ZipFile
import unittest
from app.services.scanner import scan_archive

def make_zip(files):
    buf=BytesIO()
    with ZipFile(buf,"w") as archive:
        for path,content in files.items():archive.writestr(path,content)
    return buf.getvalue()

class ScannerSmoke(unittest.TestCase):
    def test_scans_source_and_findings(self):
        result=scan_archive(make_zip({"src/main.py":"# TODO: improve\nprint('hello')\n","node_modules/x.js":"eval('x')"}))
        self.assertEqual(result["file_count"],1)
        self.assertEqual(result["language_counts"],{"Python":1})
        self.assertEqual(result["line_count"],2)
        self.assertEqual(result["findings"][0]["line"],1)
    def test_rejects_traversal(self):
        with self.assertRaisesRegex(ValueError,"unsafe"):
            scan_archive(make_zip({"../evil.py":"print('bad')"}))
    def test_rejects_nonzip(self):
        with self.assertRaisesRegex(ValueError,"valid ZIP"):
            scan_archive(b"not a zip")
