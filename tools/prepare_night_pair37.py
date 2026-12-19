"""Combine the Night profile and the Open Photo action and verify both changes."""
import argparse
import io
import json
from pathlib import Path
import tempfile
import zipfile

import prepare_front_night37 as night
import prepare_photo_return37 as recovery
from bootstrap_gallery_dex import CACHE, verified_paths
from oem_sdk import definitions, sha, write_jar
from prepare_front_night37 import require, check_file

PROFILE_RECEIPT = "8c3f83a474cad3fd3027d14ca62c15495fc8c2a599056eb62b0ffac2f87dce71"
PAIR = "caefb897200be55015591bcc3c04f49a9a37cd73aee4dbac27b78346192e9ecd"
PRIMARY = "cce2dc0b66119c9511cfb0245b82c8c8fd04c8d000daba941ec4a17395a56ab4"
DEX = "classes.dex"
ADAPTER = "classes4.dex"
HELPER = "classes8.dex"
MEMBERS = {DEX, *(f"classes{i}.dex" for i in range(2, 8))}


def read_sdk(path, expected):
    data = path.read_bytes()
    require(sha(data) == expected, "unexpected " + path.name)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        require(len(archive.namelist()) == len(set(archive.namelist())), "duplicate SDK member")
        return {name: archive.read(name) for name in archive.namelist()}


def changed(left, right):
    return {key for key in left.keys() | right.keys() if left.get(key) != right.get(key)}


def check_shapes(base, profile, manual, pair):
    require(set(base) == set(profile) == MEMBERS and
            set(manual) == set(pair) == MEMBERS | {HELPER}, "wrong SDK member list")
    require(changed(base, profile) == {DEX} and changed(manual, pair) == {DEX},
            "profile changed more than the primary DEX or is missing")
    for control, modified in ((base, manual), (profile, pair)):
        require(changed(control, modified) == {DEX, ADAPTER, HELPER},
                "manual exit changes outside expected DEX set or missing")


def check_delta(manual, pair):
    # DEX header checksum and signature occupy bytes 8 through 31.
    # The two instruction sites moved during assembly of the callback wrapper.
    require(len(manual) == len(pair), "unexpected DEX resize")
    expected = bytearray(manual)
    for site, (_, context, register) in zip((0x40cf5e, 0x40cf7e, 0x40d47c), night.SITES, strict=True):
        require(manual[site-4:site+8] == bytes.fromhex(context), "unexpected decision site")
        if register is not None:
            expected[site:site+4] = bytes([0x13, register, 0, 0])
    require(expected[:8] == pair[:8] and expected[32:] == pair[32:],
            "unexpected changes outside the two main front decisions")
    require(sha(pair) == PRIMARY, "unexpected paired DEX digest")


def restore(pair, original):
    require(set(pair) == MEMBERS | {HELPER} and set(original) == MEMBERS, "wrong return members")
    restored = dict(pair)
    del restored[HELPER]
    for name in (DEX, ADAPTER):
        restored[name] = original[name]
    require(restored == original, "extra changes in restored SDK")
    return restored


def prepare(profile_dir, manual_dir, android, output, cache=CACHE):
    require(not output.exists(), "use a fresh scratch path")
    java = android / "prebuilts/jdk/jdk21/linux-x86/bin/java"
    bak = android / "prebuilts/extract-tools/common/smali/baksmali.jar"
    smali = bak.with_name("smali.jar")
    r8 = android / "prebuilts/r8/r8.jar"
    lib = android / "prebuilts/sdk/36/public/android.jar"
    merge = recovery.ROOT / "oem_gallery_compat/GalleryDexMerge.java"
    check = merge.with_name("GalleryDexSemanticCheck.java")
    for path, pin in ((bak, night.BAK), (smali, recovery.SMALI), (merge, recovery.MERGE),
                      (check, recovery.CHECK), (r8, night.R8), (lib, night.LIB),
                      (profile_dir / "receipt.json", PROFILE_RECEIPT),
                      (manual_dir / "receipt.json", recovery.RECEIPT),
                      (manual_dir / "original.jar", night.SDK)):
        check_file(path, pin)
    base = read_sdk(profile_dir / "original.jar", night.SDK)
    manual = read_sdk(manual_dir / "manual-return.jar", recovery.TRIAL)
    profile = read_sdk(profile_dir / "trial.jar", night.TRIAL)
    require(night.transform(profile[DEX], reverse=True) == base[DEX], "profile rollback mismatch")
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        work = Path(folder)
        cp = ":".join(map(str, [work, *verified_paths(cache), bak]))
        recovery.run(java.with_name("javac"), "--release", "17", "-cp", cp, "-d", work, merge, check)
        # Apply the callback to the profile trial. Reuse exactly the previously
        # checked lifecycle adapter and helper from the independent return trial.
        combined, callback = recovery.rewrite(profile[DEX], recovery.CAM, work / "edit",
                                               java, bak, smali, cp)
        pair = {**manual, DEX: combined}
        check_shapes(base, profile, manual, pair)
        check_delta(manual[DEX], combined)
        before = work / "manual.dex"
        before.write_bytes(manual[DEX])
        seen = set()
        for key, data in pair.items():
            for name, _ in definitions(data):
                require(name not in seen, "duplicate SDK class")
                seen.add(name)
            (work / key).write_bytes(data)
        diff = work / "delta"
        scope = json.loads(recovery.run(java, "-Xmx512m", "-cp", f"{work}:{bak}",
                           "GalleryDexSemanticCheck", before, work / DEX, diff, difference=True))
        require(scope["mismatch_count"] == 1 and scope["classes"] == 3112 and
                scope["default_initializers_normalized"] == 0, "unexpected profile changes")
        night.check_listing((diff / "first-before.smali").read_bytes(),
                            (diff / "first-after.smali").read_bytes())
        parsed = work / "parsed"
        parsed.mkdir()
        recovery.run(java, "-Xmx512m", "-cp", r8, "com.android.tools.r8.D8", "--min-api", "36",
                     "--lib", lib, "--output", parsed, *[work / name for name in sorted(pair)])
        require((parsed / DEX).stat().st_size > 112, "no D8 output")
        trial = work / "night-pair.jar"
        previous = work / "original.jar"
        write_jar(trial, pair)
        write_jar(previous, restore(read_sdk(trial, PAIR), base))
        check_file(previous, night.SDK)
        receipt = dict(original=night.SDK, pair=PAIR, primary=PRIMARY, definitions=len(seen),
                       profile_only=night.TRIAL, return_only=recovery.TRIAL,
                       relative_to_profile_primary=callback, relative_to_return_primary=scope,
                       paired_members={key: sha(data) for key, data in pair.items()},
                       restored=night.SDK, selected_profile=None, live_preview=None,
                       successful_exit=None, saved_image=None)
        output.mkdir()
        for path in (trial, previous):
            path.rename(output / path.name)
        (output / "receipt.json").write_bytes((json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode())
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("profile_dir", "manual_dir", "android", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--cache", type=Path, default=CACHE)
    prepare(**vars(parser.parse_args()))
