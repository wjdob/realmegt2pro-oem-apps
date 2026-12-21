# Optional Realme apps

Camera and Photos/editor compatibility tools and recovery-package builders for
**RMX3301 on LineageOS 24.0 / Android 17**.
Clock alpha5 installs as a normal APK and has basic Android 17 test coverage.

[Downloads and installation](https://github.com/wjdob/lineageos-realmegt2pro/tree/lineage-24.0) |
[Known issues](https://github.com/wjdob/lineageos-realmegt2pro/blob/lineage-24.0/RELEASE_NOTES.md) |
[Report a problem](https://github.com/wjdob/lineageos-realmegt2pro/issues/new/choose)

These apps are optional. The base ROM and Google apps are installed separately.

[Camera and Photos alpha9 R2](https://github.com/wjdob/lineageos-realmegt2pro/blob/lineage-24.0/INSTALL.md#optional-realme-apps) for Native28 fix the
[front Night freeze](FRONT_NIGHT.md). Use the combined upgrade if both
alpha6 apps are installed. R2 updates the installer. Existing alpha9 users
can keep their apps.

[Formats candidate](FORMATS.md): HEVC settings and compatible sharing of 10-bit
HEIC photos. Camera/Photos alpha6 also fixes the Lens button. Format tests and
the integrated Lens-button checks pass on the Android 17 development phone.

## Developer setup

Use Linux and Python 3.12:

```sh
python -m pip install -r requirements-dev.txt
python tools/validate_source.py
python -m unittest discover -s tools/tests -v
```

Some tests require additional Android/JDK tools and report a skip when those are
missing. Phone-test results are listed in the release notes.

## Native28 recovery compatibility

[Issue 26](https://github.com/wjdob/lineageos-realmegt2pro/issues/26)
affects recovery builds that omit `ro.boot.vbmeta.device_state`. The
[revised helper](tools/oem_addons/map_logical.cpp) accepts Android's
[orange boot state](https://source.android.com/docs/security/features/verifiedboot/boot-flow)
as evidence of an unlocked bootloader on API 37 with RMX3301 and RED8ACL1
software. It stops if the reports conflict or if both sources are missing.
Leave the boot properties unchanged.

To rebuild the unsigned alpha9 R2 packages, use the Native28
target files and the seven original alpha9 ZIPs with `SHA256SUMS-alpha9`.

```sh
python3 tools/build_recovery_mapper.py --sdk 37 --android-tree "$ANDROID" \
  --target-files "$TARGET_FILES" --out "$OUT/helper"
python3 tools/revise_recovery_mapper37.py "$DOWNLOADS" "$OUT/helper" "$OUT/unsigned"
```

[Signed R2 checksums](https://github.com/wjdob/lineageos-realmegt2pro/releases/download/lineage-24.0-rmx3301-native28-20261219/SHA256SUMS-alpha9-r2). Installed apps and OTA backup scripts stay the same. The revised installer passed offline tests. Confirmation on an affected phone is pending.

## Package inputs and tools

Builds need matching OEM APKs, native libraries, model files, Android build tools
and signing keys. Keep these files and generated packages outside Git.
The configurations list expected input paths and SHA-256 hashes.

| Tool | Purpose |
| --- | --- |
| `tools/oem_addons.py` | Build signed Camera/Photos install, check and remove ZIPs |
| `tools/prepare_oem37_sources.py` | Prepare the Android 17 Camera/Photos input files |
| `tools/port_stock_clock.py` | Create the unsigned Clock compatibility APK |
| `tools/validate_source.py` | Check source-file hashes and excluded private/generated files |

For the recovery-package builder, supply `--source-root`, `--android-tree`,
`--signing-dir`, `--out`, `--scratch` and the matching `--config`.
Choose `--profile camera` or `--profile photos` to build one app.
Run `python tools/oem_addons.py --help` for the full argument list.

Use `configs/oem-addons-lens20-24.0.json` and the [Lens builder](LENS.md) for
Camera/Photos alpha6. The original `oem-addons-alpha1-24.0.json` recipe remains
available for reproducing the first Android 17 packages.
The Android 17 preparation tool has additional required inputs listed by its
`--help` output.
Input preparation and signing require manual setup with the files listed in the
selected configuration.

`SOURCE_BASELINE.json` records imported source versions and hashes.
See the release notes for phone-test results and remaining OTA/removal limits.

## Credits and contributions

The original apps and algorithms belong to Realme/Oplus and their suppliers.
Device/platform work builds on pjgowtham, LineageOS/AOSP and upstream contributors.
Project changes provide Android compatibility and optional recovery packaging.
Original licenses and notices remain in place; OEM files retain their owners' rights.

Submit source changes here and report phone problems through the release repository.

## Lens button follow-up

Camera alpha6 opens the installed Google Lens app through its standard
launcher. This preserves Google's own initialization and Camera's native click
checks. Both APKs and signing identities remain unchanged from alpha5.

[Diagnosis, build recipe and test coverage](LENS.md). The paired alpha5-to-alpha6
upgrade passed installation, readback and retained-settings checks. Both Lens
attempts and the brief capture/editor regression checks passed. Earlier source
recipes remain available. API36 packages have not been updated by this revision.
