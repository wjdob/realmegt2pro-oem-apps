"""Offline controls for the paired SDK. Fixtures contain no OEM code."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import prepare_night_pair37 as pair


class TestNightPair(unittest.TestCase):
    def setUp(self):
        self.base = {name: name.encode() for name in pair.MEMBERS}
        self.profile = {**self.base, pair.DEX: b"profile"}
        self.manual = {**self.base, pair.DEX: b"manual", pair.ADAPTER: b"adapter",
                       pair.HELPER: b"exit"}
        self.both = {**self.manual, pair.DEX: b"combined"}

    def test_controls_and_inverse(self):
        pair.check_shapes(self.base, self.profile, self.manual, self.both)
        self.assertEqual(pair.restore(self.both, self.base), self.base)
        self.assertEqual(self.both[pair.DEX], b"combined")
        self.assertIn(pair.HELPER, self.both)

    def test_reject_lost_or_changed_controls(self):
        for candidate in (self.manual, self.profile, {**self.both, "extra": b""},
                          {**self.both, pair.ADAPTER: b"other"},
                          {**self.both, pair.HELPER: b"other"}):
            with self.assertRaises(ValueError):
                pair.check_shapes(self.base, self.profile, self.manual, candidate)
        with self.assertRaises(ValueError):
            pair.check_shapes(self.base, self.base, self.manual, self.both)

    def test_return_rejects_unrelated_changes(self):
        for candidate in (self.profile, {**self.both, "classes3.dex": b"changed"}):
            with self.assertRaises(ValueError):
                pair.restore(candidate, self.base)

    def test_instruction_site_guards(self):
        manual = bytearray(0x40d490)
        sites = (0x40cf5e, 0x40cf7e, 0x40d47c)
        for site, (_, context, _) in zip(sites, pair.night.SITES, strict=True):
            manual[site-4:site+8] = bytes.fromhex(context)
        candidate = manual.copy()
        candidate[8:32] = b"x"*24
        candidate[sites[0]:sites[0]+4] = bytes.fromhex("13000000")
        candidate[sites[2]:sites[2]+4] = bytes.fromhex("13050000")
        with self.assertRaisesRegex(ValueError, "digest"):
            pair.check_delta(manual, candidate)
        with patch.object(pair, "PRIMARY", pair.sha(candidate)):
            pair.check_delta(manual, candidate)
        for byte in (0, 32, sites[0], sites[1], sites[2]+1, len(candidate)-1):
            changed = candidate.copy()
            changed[byte] ^= 1
            with self.subTest(offset=byte), self.assertRaisesRegex(ValueError, "outside"):
                pair.check_delta(manual, changed)
        with self.assertRaisesRegex(ValueError, "resize"):
            pair.check_delta(manual, candidate[:-1])
        manual[sites[1]] ^= 1
        with self.assertRaisesRegex(ValueError, "decision site"):
            pair.check_delta(manual, candidate)

    def test_duplicate_zip_member_and_bad_pin(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/"sdk.jar"
            with zipfile.ZipFile(path, "w") as out, warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Duplicate name")
                out.writestr(pair.DEX, b"first")
                out.writestr(pair.DEX, b"second")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                pair.read_sdk(path, pair.PAIR)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                pair.read_sdk(path, pair.sha(path.read_bytes()))

    def test_refuse_existing_output_before_assembly(self):
        with tempfile.TemporaryDirectory() as root:
            d = Path(root)
            with self.assertRaisesRegex(ValueError, "fresh"):
                pair.prepare(d, d, d, d)
            self.assertEqual(list(d.iterdir()), [])
