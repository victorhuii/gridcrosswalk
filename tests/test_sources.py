import io
import tempfile
import unittest
from pathlib import Path

from gridcrosswalk.sources import cache_source, check_url, digest, load_sources, read_bounded


class SourceTests(unittest.TestCase):
    def test_lock_and_allowed_urls(self):
        self.assertEqual(set(load_sources()), {"mapping", "taxonomy"})
        for url in ("http://raw.githubusercontent.com/catalyst-cooperative/pudl/x",
                    "https://s3.us-west-2.amazonaws.com/other-bucket/x",
                    "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/../x"):
            with self.assertRaises(ValueError):
                check_url(url)

    def test_cache_verifies_bytes_and_reuses_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            local = root / "fixture"
            local.write_bytes(b"abc")
            source = {"sha256": digest(b"abc"), "bytes": 3, "url": "fixture"}
            first = cache_source(root, source, local)
            self.assertEqual(cache_source(root, source), first)
            local.write_bytes(b"xyz")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                cache_source(root, source, local)
            self.assertEqual(cache_source(root, source), first)

    def test_size_cap(self):
        with self.assertRaisesRegex(ValueError, "byte count"):
            read_bounded(io.BytesIO(b"abcd"), 3)
