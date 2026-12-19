"""Build the Open Photo action for a failed front Night session."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from bootstrap_gallery_dex import CACHE, verified_paths
from oem_sdk import definitions, select_definitions, sha, write_jar
from prepare_front_night37 import BAK, DEX, LIB, R8, SDK, check_file, require

ROOT = Path(__file__).parent
SMALI = "b8f790266a640a0de35391dc91fc12c7519ae4c5501f12496b138003fe4631ef"
MERGE = "0af4e1c05259b4d0120bfe63cb940d756170086feefdb5f5b6649e3971ea6b42"
CHECK = "cea77b2a44b3a90282f5f310c6a9c5b3622d3c90381f908d23754d05cf979ee0"
ADAPTER = "1ef1aba450a8068f4761ce59cffd71489a071e3ff91a496eaecf5c2b5cfd262e"
SOURCE = "8a2e45494d446bb4f17c90aad06276980db8bae44c3073b922f3204e12deb56a"
TRIAL = "6627d257555921f35bad2768df55c5ef5956b6f619689c77971f2233abaaf675"
RECEIPT = "4c90ae4a4bb95e5ced66bb83c9cca2f6fe8065ae6e52d1f5520c7685fb43860f"
CAM = "Lcom/oplus/ocs/camera/producer/device/Camera2Impl;"
WINDOW = "Lrealme/camera/compat/GalleryShortcut;"
RETURN = "Lrealme/camera/compat/PhotoReturn;"
DEVICE = "Landroid/hardware/camera2/CameraDevice;"
CALLBACK = "Landroid/hardware/camera2/CameraCaptureSession$StateCallback;"
INPUT = "Landroid/hardware/camera2/params/InputConfiguration;"


def inject(text, name):
    def insert(method, at, before):
        start = text.index(".method " + method + "\n")
        stop = text.index(".end method", start)
        require(text[start:stop].count(at) == 1, "unexpected insertion point")
        offset = text.index(at, start, stop)
        return text[:offset] + before + text[offset:]

    if name == CAM:
        # v5 is assigned anew by getTemplate on both paths. Store the wrapper
        # only in the constructor argument. Preserve the shared callback field.
        method = ("public createNewSession(Lcom/oplus/ocs/camera/producer/device/CameraSessionEntity;"
                  "Lcom/oplus/ocs/camera/metadata/parameter/Parameter;Landroid/os/Handler;)V")
        at = ("    invoke-direct {v3, v7, v9, v11, v12}, Landroid/hardware/camera2/params/"
              "SessionConfiguration;-><init>(ILjava/util/List;Ljava/util/concurrent/Executor;"
              + CALLBACK + ")V")
        return insert(method, at,
                      f"    iget-object v5, v0, {CAM}->mCameraDevice:{DEVICE}\n\n"
                      f"    invoke-static {{v12, v5, v7, v8}}, {RETURN}->forRequest("
                      f"{CALLBACK}{DEVICE}I{INPUT}){CALLBACK}\n\n"
                      "    move-result-object v12\n\n")
    require(name == WINDOW, "unexpected adapter")
    text = insert("public bind()V",
                  f"    invoke-direct {{p0, v0}}, {WINDOW}->bindLens(Landroid/app/Activity;)V",
                  f"    invoke-static {{p0, v0}}, {RETURN}->attach(Ljava/lang/Object;Landroid/app/Activity;)V\n\n")
    return insert("public close()V", "    return-void",
                  f"    invoke-static {{p0}}, {RETURN}->detach(Ljava/lang/Object;)V\n\n")


def run(*args, difference=False):
    process = subprocess.run(args, stdout=subprocess.PIPE, timeout=180)
    require(process.returncode == int(difference) and
            (not difference or process.stdout.startswith(b'{"classes":')),
            f"unexpected exit or output from {args[0]}")
    return process.stdout


def rewrite(data, name, directory, java, bak, smali, cp):
    directory.mkdir()
    original = directory / "original.dex"
    unit = directory / "unit.dex"
    replacement = directory / "replacement.dex"
    modified = directory / "modified.dex"
    diff = directory / "diff"
    original.write_bytes(data)
    unit.write_bytes(select_definitions(data, {name}))
    folder = directory / "smali"
    run(java, "-jar", bak, "disassemble", "--api", "31", "--output", folder, unit)
    listing = folder / (name[1:-1] + ".smali")
    listing.write_text(inject(listing.read_text(), name))
    run(java, "-jar", smali, "assemble", "--api", "31", "--output", replacement, folder)
    run(java, "-Xmx512m", "-cp", cp, "GalleryDexMerge", original, modified, name, replacement)
    result = json.loads(run(java, "-Xmx512m", "-cp", f"{directory.parent}:{bak}", "GalleryDexSemanticCheck",
                            original, modified, diff, "--normalize-defaults", difference=True))
    require(result["mismatch_count"] == 1 and result["classes"] == len(definitions(data)),
            f"unexpected differences {result}")
    # Re-disassemble with sequential labels to avoid counting relocated branch
    # addresses as edits while retaining the actual target of every branch.
    listings = []
    for path in [original, modified]:
        selected = directory / ("selected-" + path.name)
        selected.write_bytes(select_definitions(path.read_bytes(), {name}))
        target = directory / path.stem
        run(java, "-jar", bak, "disassemble", "--api", "31", "--sequential-labels",
            "--output", target, selected)
        listings.append((target / (name[1:-1] + ".smali")).read_text())
    require(inject(listings[0], name) == listings[1], "unexpected instruction changes")
    return modified.read_bytes(), result


def prepare(sdk, android, output, cache=CACHE):
    require(not output.exists(), "provide a fresh scratch destination")
    java = android / "prebuilts/jdk/jdk21/linux-x86/bin/java"
    bak = android / "prebuilts/extract-tools/common/smali/baksmali.jar"
    smali = bak.with_name("smali.jar")
    r8 = android / "prebuilts/r8/r8.jar"
    lib = android / "prebuilts/sdk/36/public/android.jar"
    merge = ROOT / "oem_gallery_compat/GalleryDexMerge.java"
    check = merge.with_name("GalleryDexSemanticCheck.java")
    source = ROOT / "front_night37/PhotoReturn.java"
    for path, digest in [(bak, BAK), (smali, SMALI), (r8, R8), (lib, LIB),
                         (merge, MERGE), (check, CHECK), (sdk, SDK), (source, SOURCE)]:
        check_file(path, digest)
    with zipfile.ZipFile(sdk) as z:
        original = {k: z.read(k) for k in z.namelist()}
    require(sha(original["classes.dex"]) == DEX and sha(original["classes4.dex"]) == ADAPTER
            and "classes8.dex" not in original, "unexpected Camera SDK")
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        return build(Path(scratch), output, original, source, merge, check, java, bak, smali, r8, lib, cache)


def build(work, output, original, source, merge, check, java, bak, smali, r8, lib, cache):
    javac = java.with_name("javac")
    cp = ":".join(map(str, [work, *verified_paths(cache), bak]))
    run(javac, "--release", "17", "-cp", cp, "-d", work, merge, check)
    compiled = work / "compiled"
    compiled.mkdir()
    run(javac, "--release", "17", "-cp", lib, "-d", compiled, source)
    data = dict(original)
    scope = {}
    for file, name in (("classes.dex", CAM), ("classes4.dex", WINDOW)):
        data[file], scope[file] = rewrite(data[file], name, work / (file + "-edit"), java, bak, smali, cp)
    d8 = (java, "-Xmx512m", "-cp", r8, "com.android.tools.r8.D8",
          "--lib", lib, "--min-api", "36")
    helper = work / "dex"
    helper.mkdir()
    run(*d8, "--output", helper, *sorted(compiled.rglob("*.class")))
    data["classes8.dex"] = (helper / "classes.dex").read_bytes()
    names = {n for n, _ in definitions(data["classes8.dex"])}
    require({RETURN, RETURN[:-1] + "$Owner;"} <= names and
            all(n == RETURN or n.startswith(RETURN[:-1] + "$") for n in names),
            "unexpected helper definitions")
    seen = set()
    parsed = work / "parsed"
    parsed.mkdir()
    files = []
    for member, dex in data.items():
        if not member.endswith(".dex"):
            continue
        for name, _ in definitions(dex):
            require(name not in seen, "duplicate class")
            seen.add(name)
        files.append(work / member)
        files[-1].write_bytes(dex)
    run(*d8, "--output", parsed, *sorted(files))
    require((parsed / "classes.dex").stat().st_size > 112, "DEX parse failed")
    trial = work / "manual-return.jar"
    rollback = work / "original.jar"
    write_jar(trial, data)
    check_file(trial, TRIAL)
    with zipfile.ZipFile(trial) as z:
        restored = {k: z.read(k) for k in z.namelist() if k != "classes8.dex"}
    for file in scope:
        restored[file] = original[file]
    write_jar(rollback, restored)
    check_file(rollback, SDK)
    receipt = dict(original=SDK, helper_source=sha(source.read_bytes()), scope=scope,
                   added=sorted(names), trial=sha(trial.read_bytes()),
                   changed={f: sha(data[f]) for f in sorted(data) if data[f] != original.get(f)})
    summary = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    require(sha(summary.encode()) == RECEIPT, "unexpected helper or comparison report")
    output.mkdir()
    trial.rename(output / trial.name)
    rollback.rename(output / rollback.name)
    (output / "receipt.json").write_bytes(summary.encode())
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sdk", "android", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--cache", type=Path, default=CACHE)
    prepare(**vars(parser.parse_args()))
