import base64
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
import zipfile
from houanxin_bootstrap import unpack_source


class BootstrapTests(unittest.TestCase):
    def package(self, name="ai/houanxin/__init__.py", value=b"VERSION='test'"):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as z:
            entry = zipfile.ZipInfo("placeholder")
            entry.filename = name  # Preserve hostile separators on Windows too.
            z.writestr(entry, value)
        raw = buffer.getvalue()
        return base64.b64encode(raw), hashlib.sha256(raw).hexdigest()

    def test_valid_source(self):
        encoded, digest = self.package()
        with tempfile.TemporaryDirectory() as temp:
            unpack_source(encoded, digest, Path(temp))
            self.assertEqual((Path(temp)/"ai/houanxin/__init__.py").read_bytes(), b"VERSION='test'")

    def test_wrong_digest(self):
        encoded, _ = self.package()
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
            unpack_source(encoded, "0" * 64, Path(temp))

    def test_paths_and_private_payloads_rejected(self):
        for name in ("../escape", "/absolute", "ai/houanxin/../../evil.py", "models/lightgbm.joblib", "data/patients.json", "ai\\houanxin\\bad.py"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
                unpack_source(*self.package(name), Path(temp))

    def test_invalid_encoding(self):
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
            unpack_source(b"not-base64!", "", Path(temp))


if __name__ == "__main__":
    unittest.main()
