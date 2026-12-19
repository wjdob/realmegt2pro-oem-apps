"""Offline guards for the optional Camera SDK. No vendor binaries required."""
import copy
import hashlib
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import prepare_front_night37 as night


def fixture():
    buf = bytearray(0x265000)
    for offset, context, _ in night.SITES:
        buf[offset-4:offset+8] = bytes.fromhex(context)
    buf[12:32] = hashlib.sha1(buf[32:]).digest()
    struct.pack_into("<I", buf, 8, zlib.adler32(buf[12:]))
    return bytes(buf)


class TestFrontNight(unittest.TestCase):
    def setUp(self):
        self.config = {
            "mode_type_list": {"front_main": ["night_mode"]},
            "mode_operation_mode": {"night_mode": "8019"},
            "usecase_info": {
                "front_night_case": [{"reprocess_input": "front_main"},
                                     {"preview": "front_main"}, {"raw_output": "front_main"},
                                     {"capture": "front_main"}],
                "front_mfnr_night_case": [{"reprocess_input": "front_main"},
                                          {"preview": "front_main"}, {"raw_output": "front_main"},
                                          {"capture_yuv": "front_main"},
                                          {"capture_yuv_mfnr": "front_main"}],
            },
        }

    def test_existing_profiles(self):
        cases = night.profiles(self.config)
        self.assertEqual([len(case) for case in cases.values()], [4, 5])

    def test_wrong_mode(self):
        self.config["mode_operation_mode"]["night_mode"] = "8001"
        with self.assertRaisesRegex(ValueError, "Night mode"):
            night.profiles(self.config)

    def test_changed_profile(self):
        for case in self.config["usecase_info"]:
            for replacement in ([], [{"reprocess_input": "rear_main"}], [{"preview": "front_main"}]):
                config = copy.deepcopy(self.config)
                config["usecase_info"][case][:1] = replacement
                with self.assertRaisesRegex(ValueError, "stream or camera"):
                    night.profiles(config)

    def test_only_main_decisions_change(self):
        original = fixture()
        trial = night.edit_sites(original, False)
        expected = bytearray(original)
        expected[0x263cc2:0x263cc6] = bytes.fromhex("13000000")
        expected[0x264c50:0x264c54] = bytes.fromhex("13050000")
        self.assertEqual(trial[32:], expected[32:])
        self.assertEqual(trial[12:32], hashlib.sha1(trial[32:]).digest())
        self.assertEqual(struct.unpack_from("<I", trial, 8)[0], zlib.adler32(trial[12:]))
        self.assertEqual(night.edit_sites(trial, True), original)

    def test_each_guard_and_reverse(self):
        for reverse in [False, True]:
            base = fixture()
            if reverse:
                base = night.edit_sites(base, False)
            for offset, _, _ in night.SITES:
                for delta in (-4, 0, 7):
                    broken = bytearray(base)
                    broken[offset+delta] ^= 1
                    with self.assertRaisesRegex(ValueError, "context"):
                        night.edit_sites(broken, reverse)

    def test_wrong_direction(self):
        original = fixture()
        for raw, reverse in ((original, True), (night.edit_sites(original, False), False)):
            with self.assertRaisesRegex(ValueError, "context"):
                night.edit_sites(raw, reverse)

    def test_similar_bytes_are_insufficient(self):
        for reverse in (False, True):
            with self.assertRaisesRegex(ValueError, "input DEX"):
                night.transform(fixture(), reverse)

    def test_output_digest_enforced(self):
        data = fixture()
        with patch.object(night, "DEX", night.sha(data)):
            with self.assertRaisesRegex(ValueError, "output DEX"):
                night.transform(data)

    def test_listing_rejects_wide_edit_or_drift(self):
        parts = []
        for method, role in (("getSurfaceUseCase", "front_main"),
                             ("getSurfaceUseCase", "front_wide"),
                             ("updateStageParameterBuilder", "front_main")):
            parts.append(f'.method public {method}()V\n    const-string p2, "{role}"\n'
                         f'    {night.FIELD}\n    return-void\n.end method\n')
        before = ("# header\n" * 14 + "".join(parts)).encode()
        expected = ("# header\n" * 14 + "".join(part.replace(night.FIELD, night.FALSE)
                    if i != 1 else part for i, part in enumerate(parts))).encode()
        with patch.object(night, "sha", return_value="0324b7a7c5515fd26dfd3a2949bf98f3e36e9f4a35f3d64da3848798daca69a0"):
            night.check_listing(before, expected)
            for after in (expected.replace(night.FIELD.encode(), night.FALSE.encode()),
                          before, expected + b"\n"):
                with self.assertRaisesRegex(ValueError, "unrelated"):
                    night.check_listing(before, after)

    def test_unreviewed_primary_dex_rejected(self):
        reviewed = dict(classes=3112, matching=False, mismatch_count=1,
                        default_initializers_normalized=0,
                        before_sha256="51aa2d8fbc37eaabb97219a72b426f3e3c1a46a145ad9bda7c6325c309ef35bd",
                        after_sha256="5d83fa7bba209f7497ab1c8e16269a735f8d4cfdff26f587dffef7bb93b77608")
        night.check_scope(reviewed)
        for key, wrong in (("classes", 3111), ("matching", True), ("mismatch_count", 2),
                           ("default_initializers_normalized", 1), ("after_sha256", "unknown")):
            with self.assertRaisesRegex(ValueError, "primary DEX"):
                night.check_scope({**reviewed, key: wrong})

    def test_existing_destination_refused_before_reading_inputs(self):
        with tempfile.TemporaryDirectory() as scratch:
            here = Path(scratch)
            with self.assertRaisesRegex(ValueError, "new empty output"):
                night.prepare(here, here, here, here, here)
            self.assertEqual(list(here.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
