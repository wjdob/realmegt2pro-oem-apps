"""Select the four-stream profile for the main front camera in Night mode."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile
import zlib

from bootstrap_gallery_dex import CACHE, verified_paths
from oem_sdk import SDK_SHA, select_definitions, sha, write_jar

SDK = "e5e24a1820457eb13ca94273bc537988ff5f94e4b27e901634297470c59596ce"
TRIAL = "a42ca6ad5d5aa48bbba6f97e099a50b349f9ca32f66a9f7fe3b3c09fb9caf591"
DEX = "22325ae9e00a4a402363e40bb6ae91019f0b508d96ccb613170084419ac0d016"
RESULT = "cfd48cc79181b11b4a2216f94575e1bf47f1854c3017ffefdfcad2a2e89dece3"
CONFIG = "c95e661711ec0c7ee3c09f9fb89ac08f7fa98219914cccfbebd8a9f640afea80"
BAK = "9b821ea330526f97231888402664b50617b81561e8b2d6bc21c55c358bc8440f"
R8 = "49a6139b96a272482570cb8f32685cc89c27f2457e5d0ec9f447689e52ec9779"
LIB = "d9eb9da824d9e247a352f570f01e1169e725b2954bca9e283a71786c59b59f9a"
NIGHT = "Lcom/oplus/ocs/camera/producer/mode/NightMode;"
FIELD = "iget-boolean p0, p0, " + NIGHT + "->mbIsFrontMFNRSizeSupported:Z"
FALSE = "const/16 p0, 0x0"
# Exact primary DEX byte offsets. p0 is v0 in the selector and v5 in the tag builder.
# Keep the second selector read for front_wide, which has the same short context.
SITES = (
    (0x263cc2, "38020a005500506d38000300", 0),
    (0x263ce2, "38020a005500506d38000300", None),
    (0x264c50, "380615005555506d38051100", 5),
)
COMMON = ["reprocess_input", "preview", "raw_output"]
PROFILES = {
    "front_night_case": COMMON + ["capture"],
    "front_mfnr_night_case": COMMON + ["capture_yuv", "capture_yuv_mfnr"],
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_file(path, expected):
    with path.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == expected,
                f"unexpected {path.name}")


def profiles(config):
    require("night_mode" in config["mode_type_list"]["front_main"]
            and config["mode_operation_mode"]["night_mode"] == "8019",
            "unexpected Night mode")
    for name, roles in PROFILES.items():
        require(config["usecase_info"][name] == [{role: "front_main"} for role in roles],
                f"unexpected {name} stream or camera")
    return PROFILES


def edit_sites(data, reverse):
    # Read and validate every site before touching the working copy.
    edits = {}
    for offset, context, reg in SITES:
        window = bytes.fromhex(context)
        original = window[4:8]
        value = original if reg is None else bytes([0x13, reg, 0, 0])
        expected = value if reverse else original
        require(data[offset-4:offset+8] == window[:4] + expected + window[8:],
                f"changed NightMode context at {offset:#x}")
        if reg is not None:
            edits[offset] = original if reverse else value
    result = bytearray(data)
    for offset, new in edits.items():
        result[offset:offset+4] = new
    result[12:32] = hashlib.sha1(result[32:]).digest()
    struct.pack_into("<I", result, 8, zlib.adler32(result[12:]))
    return bytes(result)


def transform(data, reverse=False):
    before, after = (RESULT, DEX) if reverse else (DEX, RESULT)
    require(sha(data) == before, "unexpected input DEX")
    result = edit_sites(data, reverse)
    require(sha(result) == after, "unexpected output DEX")
    return result


def disassemble(data, root, java, bak):
    root.mkdir()
    unit = root / "class.dex"
    unit.write_bytes(select_definitions(data, {NIGHT}))
    subprocess.run([java, "-jar", bak, "disassemble", "--api", "31",
                    "--output", root / "smali", unit], check=True, timeout=60)
    return (root / "smali" / (NIGHT[1:-1] + ".smali")).read_bytes()


def check_listing(before, after):
    # Pin complete listings, including every branch target and register declaration.
    require(sha(before) == "0324b7a7c5515fd26dfd3a2949bf98f3e36e9f4a35f3d64da3848798daca69a0",
            "unexpected NightMode listing")
    lines = before.decode().splitlines(keepends=True)
    reads = [i for i, line in enumerate(lines) if line.strip() == FIELD]
    require(len(reads) == 3, "unexpected MFNR field use")
    for i, method, camera in zip(reads, ("getSurfaceUseCase", "getSurfaceUseCase",
                                        "updateStageParameterBuilder"),
                                 ("front_main", "front_wide", "front_main")):
        signature = next(line for line in reversed(lines[:i]) if line.startswith(".method "))
        require(" " + method + "(" in signature
                and '"' + camera + '"' in "".join(lines[i-14:i]), "unexpected guard")
        if camera == "front_main":
            lines[i] = lines[i].replace(FIELD, FALSE)
    require("".join(lines).encode() == after, "unrelated instruction or missing decision")


def check_scope(result):
    require(result == {
        "classes": 3112, "matching": False, "mismatch_count": 1,
        "default_initializers_normalized": 0,
        "before_sha256": "51aa2d8fbc37eaabb97219a72b426f3e3c1a46a145ad9bda7c6325c309ef35bd",
        "after_sha256": "5d83fa7bba209f7497ab1c8e16269a735f8d4cfdff26f587dffef7bb93b77608",
    }, "unexpected change across primary DEX classes")


def compare_all(original, dex, work, java, bak, cache):
    # Comparing every definition also catches methods sharing the modified code.
    source = Path(__file__).parent / "oem_gallery_compat/GalleryDexSemanticCheck.java"
    check_file(source, "cea77b2a44b3a90282f5f310c6a9c5b3622d3c90381f908d23754d05cf979ee0")
    classpath = ":".join(map(str, [*verified_paths(cache), bak]))
    subprocess.run([java.with_name("javac"), "--release", "17", "-cp", classpath,
                    "-d", work, source], check=True, timeout=60)
    before = work / "original.dex"
    before.write_bytes(original)
    diff = work / "comparison"
    command = [java, "-Xmx768m", "-cp", f"{work}:{bak}",
               "GalleryDexSemanticCheck", before, dex, diff]
    proc = subprocess.run(command, stdout=subprocess.PIPE, timeout=120)
    # The existing checker exits 1 for any nonempty diff. Require the one reviewed diff.
    require(proc.returncode == 1 and proc.stdout.startswith(b'{"classes":'),
            "expected one class difference")
    result = json.loads(proc.stdout)
    check_scope(result)
    check_listing((diff / "first-before.smali").read_bytes(),
                  (diff / "first-after.smali").read_bytes())
    return result


def prepare(sdk, stock, android, odm, output, cache=CACHE):
    java = android / "prebuilts/jdk/jdk21/linux-x86/bin/java"
    bak = android / "prebuilts/extract-tools/common/smali/baksmali.jar"
    r8 = android / "prebuilts/r8/r8.jar"
    lib = android / "prebuilts/sdk/36/public/android.jar"
    require(not output.exists(), "use a new empty output path")
    for path, digest in ((bak, BAK), (r8, R8), (lib, LIB)):
        check_file(path, digest)
    relative = "etc/camera/config/camera_unit_config"
    config = (odm / relative).read_bytes()
    require(sha(config) == CONFIG, "expected the .1410 camera configuration")
    cases = profiles(json.loads(config))
    original = sdk.read_bytes()
    require(sha(original) == SDK, "unexpected Camera SDK")
    with zipfile.ZipFile(io.BytesIO(original)) as z:
        members = {name: z.read(name) for name in z.namelist()}
    modified = transform(members["classes.dex"])
    stock_bytes = stock.read_bytes()
    require(sha(stock_bytes) == SDK_SHA, "expected .1410 SDK")
    with zipfile.ZipFile(io.BytesIO(stock_bytes)) as z:
        source = z.read("classes.dex")
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        work = Path(folder)
        ref = disassemble(source, work / "stock", java, bak)
        require(sha(ref) == "4bd55359dc9650d408177196fc2e5847af6b69943cd50a18d548caad4d9feeb2",
                "unexpected .1410 NightMode listing")
        # Run D8 only as an independent parser. Never ship its regenerated output.
        dex = work / "changed.dex"
        dex.write_bytes(modified)
        comparison = compare_all(members["classes.dex"], dex, work, java, bak, cache)
        parsed = work / "d8"
        parsed.mkdir()
        subprocess.run([java, "-cp", r8, "com.android.tools.r8.D8", "--min-api", "36",
                        "--lib", lib, "--output", parsed, dex], check=True, timeout=120)
        require((parsed / "classes.dex").stat().st_size > 112, "D8 returned no DEX")
        trial, rollback = work / "trial.jar", work / "original.jar"
        write_jar(trial, {**members, "classes.dex": modified})
        check_file(trial, TRIAL)
        with zipfile.ZipFile(trial) as z:
            restored = {name: z.read(name) for name in z.namelist()}
        restored["classes.dex"] = transform(restored["classes.dex"], reverse=True)
        write_jar(rollback, restored)
        require(rollback.read_bytes() == original, "original SDK restoration mismatch")
        receipt = {
            "scope": "Front main camera in Night mode", "profiles": cases,
            "inputs": {"stock_sdk": SDK_SHA, "sdk": SDK, "config": CONFIG,
                       "dex": DEX},
            "outputs": {"trial": TRIAL, "trial_dex": RESULT, "return": SDK},
            "stock_night_listing": sha(ref), "primary_dex_comparison": comparison,
            "tools": {"baksmali": BAK, "r8": R8, "parser_library": LIB},
            "other_dex_unchanged": len(restored) - 1,
            "runtime_profile": None, "hal_acceptance": None, "failure_recovery": None,
        }
        output.mkdir()
        for path in (trial, rollback):
            path.rename(output / path.name)
        (output / "receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    for arg in ("sdk", "stock", "android", "odm", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    prepare(**vars(parser.parse_args()))
