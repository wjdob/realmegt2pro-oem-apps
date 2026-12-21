"""Prepare unsigned Native28 alpha9 revision 2 ZIPs from verified release downloads.

Only the recovery helper and its integrity bindings change. No device or signing
key access. Pass a directory containing SHA256SUMS-alpha9 and the seven ZIPs,
the output directory of build_recovery_mapper.py for Native28, and a new path.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_STORED, ZIP_DEFLATED

from verify_signapk_ota import OTACERT, sha, signer_cert

ROOT = Path(__file__).resolve().parents[1]
SUMS = '4513bf5f9eb45ccd767f72ec0dcbefc5199db69c2abdae3b35cbb83f36665047'
CERT = '2f528df43e6efc314a4106cc7c81209e9ee10314795cf84774741934d1e183ec'
TARGET = 'ce04742c099108b9b0578471e32ff985caa60f8c4cdaab7d0affa4920d06247b'
PREVIOUS = '976db5e3b2c480dd96b8fa896d22021d55b6e61a5e25f122c08c860fd17a45c4'
REVISED = 'af10e7e485b75ddaa3e2de7730cf7b1ef2aad9b06d17d1b309f3493744c3bf77'
BINARY = 'META-INF/com/google/android/update-binary'
HELPER = 'recovery/prepare-logical'
PAIR = 'realme-camera-photos-24.0-alpha6-to-alpha9-api37.zip'
APPS = ('camera', 'photos')
SINGLE = {f'realme-{app}-24.0-alpha9-api37-{op}.zip' for app in APPS
          for op in ('install', 'check', 'remove')}
NESTED = {f'packages/{side}-{app}-{op}.zip' for side in ('old', 'new')
          for app in APPS for op in ('check', 'install', 'remove')
          if (app, op) != ('camera', 'remove')}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def replace_once(data, old, new):
    if data.count(old) != 1:
        raise ValueError('missing or ambiguous release binding')
    return data.replace(old, new)


def read_zip(z):
    if len(set(z.namelist())) != len(z.namelist()):
        raise ValueError('duplicate members')
    return {i: z.read(i) for i in z.namelist()}


def emit(files, dest, pair=False):
    subprocess.run(['sh', '-n'], input=files[BINARY], check=True, capture_output=True)
    with ZipFile(dest, 'w') as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, (2009, 1, 1, 0, 0, 0))
            info.external_attr = (0o100755 if name == BINARY else 0o100644) << 16
            info.compress_type = ZIP_STORED if pair else ZIP_DEFLATED
            archive.writestr(info, data)


def revise_single(files, helper, libraries):
    if digest(files[HELPER]) != PREVIOUS or digest(helper) != REVISED:
        raise ValueError('unexpected helper')
    pins = ''.join(v+'  /system/lib64/'+k+'\n' for k,v in sorted(libraries.items())).encode()
    if len(libraries) != 6 or files['recovery/libraries.sha256'] != pins:
        raise ValueError('different recovery ABI')
    if files[BINARY].count(b'RMX3301.1797682510.c4d4caf22d17') != 2:
        raise ValueError('expected both Native28 guards')
    script = replace_once(files[BINARY], ("HELPER_SHA='"+PREVIOUS+"'").encode(),
                          ("HELPER_SHA='"+REVISED+"'").encode())
    return {**files, HELPER: helper, BINARY: script}


def index(files):
    return ''.join(digest(files[k])+'  '+k+'\n' for k in sorted(NESTED)).encode()


def revise_pair(files, helper, libraries):
    if {k for k in files if k.startswith('packages/')} != NESTED:
        raise ValueError('unexpected pair members')
    if files['children.sha256'] != index(files):
        raise ValueError('unexpected child index')
    result = dict(files)
    for k in sorted(NESTED):
        with ZipFile(io.BytesIO(files[k])) as z:
            child = read_zip(z)
        buf = io.BytesIO()
        emit(revise_single(child, helper, libraries), buf)
        result[k] = buf.getvalue()
    result['children.sha256'] = index(result)
    script = replace_once(files[BINARY], digest(files['children.sha256']).encode(),
                          digest(result['children.sha256']).encode())
    # The outer archive reserves one largest child, two payloads and a margin.
    def largest(group):
        return (max(len(group[k]) for k in NESTED)+1023)//1024
    extra = max(0, largest(result)-largest(files))
    result[BINARY] = replace_once(script, b'-ge 1161051 ]', f'-ge {1161051+extra} ]'.encode())
    return result


def build(archives, compiled, output):
    report = json.loads((compiled/'build-report.json').read_bytes())
    helper = (compiled/'realme-prepare-logical').read_bytes()
    if (report['sdk'] != 37 or report['target_files_sha256'] != TARGET
            or report['source_sha256'] != sha(ROOT/'tools/oem_addons/map_logical.cpp')
            or report['binary_sha256'] != REVISED or digest(helper) != REVISED):
        raise ValueError('wrong API37 recovery build')
    sums = (archives/'SHA256SUMS-alpha9').read_bytes()
    if digest(sums) != SUMS:
        raise ValueError('different release checksum list')
    inputs = {n:h for h,n in (s.split('  ') for s in sums.decode().splitlines())}
    if set(inputs) != SINGLE | {PAIR}:
        raise ValueError('unexpected inputs')
    output.mkdir(exist_ok=False)
    results = {}
    for name in sorted(inputs):
        path = archives/name
        if sha(path) != inputs[name]:
            raise ValueError('incorrect release ZIP '+name)
        with ZipFile(path) as z, tempfile.TemporaryDirectory() as work:
            identity = signer_cert(path,z,Path(work),'openssl')
            if identity['cms_signer_sha256'] != CERT or not identity['signer_matches_otacert']:
                raise ValueError('unexpected release signer')
            files = read_zip(z)
        del files[OTACERT]
        update = revise_pair if name == PAIR else revise_single
        revised = update(files,helper,report['libraries'])
        new = name[:-4]+'-r2.zip'
        emit(revised,output/new,pair=name == PAIR)
        results[new] = dict(input=inputs[name],unsigned=sha(output/new))
        del files,revised
        print('prepared',new,flush=True)
    receipt = dict(helper=REVISED,original=PREVIOUS,target=TARGET,archives=results)
    (output/'revision.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('archives','compiled','output'):
        parser.add_argument(key,type=Path)
    build(**vars(parser.parse_args()))
