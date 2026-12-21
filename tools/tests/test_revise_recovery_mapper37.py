"""Negative controls for release-specific recovery repackaging."""
from unittest import TestCase
from unittest.mock import patch

import revise_recovery_mapper37 as rev


class RevisionTests(TestCase):
    def setUp(self):
        self.libs = {'lib'+str(i)+'.so':'b'*64 for i in range(6)}
        self.files = {
            rev.BINARY: b"HELPER_SHA='"+rev.digest(b'original').encode()+b"'\n"+
                        b'# RMX3301.1797682510.c4d4caf22d17\n'*2,
            rev.HELPER: b'original',
            'recovery/libraries.sha256': ''.join(
                h+'  /system/lib64/'+k+'\n' for k,h in self.libs.items()).encode(),
            'manifest.sha256': b'ownership',
            'payload/system/addon.d/example.sh': b'OTA hook'
        }

    def revise(self, files):
        with patch.object(rev, 'PREVIOUS', rev.digest(b'original')), \
             patch.object(rev, 'REVISED', rev.digest(b'new')):
            return rev.revise_single(files,b'new',self.libs)

    def test_only_helper_and_binding_change(self):
        updated=self.revise(self.files)
        self.assertEqual(updated.keys(),self.files.keys())
        self.assertEqual({k for k in updated if updated[k]!=self.files[k]}, {rev.BINARY,rev.HELPER})
        self.assertIn(rev.digest(b'new').encode(),updated[rev.BINARY])

    def test_unrecognized_inputs_refuse(self):
        for key in (rev.HELPER, rev.BINARY, 'recovery/libraries.sha256'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.revise({**self.files,key:b'foreign'})
        with self.assertRaises(ValueError):
            self.revise({**self.files,rev.BINARY:self.files[rev.BINARY]+self.files[rev.BINARY].splitlines()[0]})

    def test_pair_requires_complete_matching_index(self):
        pair={k:b'abc' for k in rev.NESTED}
        with self.assertRaisesRegex(ValueError,'child index'):
            rev.revise_pair({**pair,'children.sha256':b'wrong'},b'new',self.libs)
        with self.assertRaisesRegex(ValueError,'pair members'):
            rev.revise_pair({**pair,'packages/extra.zip':b''},b'new',self.libs)
        with self.assertRaisesRegex(ValueError,'pair members'):
            rev.revise_pair({},b'new',self.libs)
