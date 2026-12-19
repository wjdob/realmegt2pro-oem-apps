# Front Night preview on Android 17

[Camera alpha9 for Native28](https://github.com/wjdob/lineageos-realmegt2pro/blob/lineage-24.0/INSTALL.md#optional-realme-apps) fixes the black preview
when switching from rear Night to the front camera. Camera and Photos
share the same SDK. If both alpha6 apps are installed, use the combined ZIP.

The [Camera SDK change](tools/prepare_front_night37.py) selects Realme's
four-stream Night profile for the main front camera. It also clears the
matching request flag for the extra noise-reduction stream. Android keeps
its normal buffer checks.

On Native28, Android rejected the five-stream setup with a zero buffer
count. With the change, all four streams had eight buffers each. The front
preview worked repeatedly after installation, including after reopening
Camera. A selfie saved and opened from the thumbnail with normal colours.
Low-light detail still needs comparison.

If setup fails, [Open Photo](tools/front_night37/PhotoReturn.java) offers
a return to rear Photo when Camera is visible and the phone is unlocked.
Only host tests cover this prompt so far. The white square seen with
retouching is a separate issue. Setting **Skin texture** to **0** helped.

## Reproduce the SDK

Use Linux, Python 3.12 and the [Native28 Android source tree](https://github.com/wjdob/lineageos-realmegt2pro/blob/lineage-24.0/source/native28/README.md).
Set `ANDROID` to its root and `ODM` to the extracted TW .1410 ODM directory.
Set `STOCK` to the full path of the original .1410 `com.oplus.camera.unit.sdk.jar`.
Download the [Camera alpha6 standalone ZIP](https://github.com/wjdob/lineageos-realmegt2pro/releases/download/lineage-24.0-rmx3301-native25-20261107/realme-camera-24.0-alpha6-api37-camera-only-install.zip)
into this repository's root. The tools check the input files and Android
build tools against known hashes.

```sh
set -eu
zip=realme-camera-24.0-alpha6-api37-camera-only-install.zip
echo "da94e4ba6b7e966b3ec7e29d8b83aa1f683fcdda69c67d0bf17b75f8935639c6  $zip" | sha256sum -c -
out=$(mktemp -d)
unzip -p "$zip" payload/product/framework/realme-camera-unit-sdk.jar > "$out/sdk.jar"
python3 tools/bootstrap_gallery_dex.py
python3 tools/prepare_front_night37.py --sdk "$out/sdk.jar" --stock "$STOCK" \
  --android "$ANDROID" --odm "$ODM" --output "$out/profile"
python3 tools/prepare_photo_return37.py "$out/sdk.jar" "$ANDROID" "$out/return"
python3 tools/prepare_night_pair37.py "$out/profile" "$out/return" "$ANDROID" "$out/result"
cmp "$out/sdk.jar" "$out/result/original.jar"
sha256sum "$out/result/night-pair.jar"
```

The tested JAR has SHA-256 `caefb897200be55015591bcc3c04f49a9a37cd73aee4dbac27b78346192e9ecd`.

To check the SDK in either standalone alpha9 installer, run
`unzip -p "$zip" payload/product/framework/realme-camera-unit-sdk.jar | sha256sum`
with `zip` set to the downloaded file. Install the whole ZIP so the shared
files and OTA backup scripts stay in sync.
