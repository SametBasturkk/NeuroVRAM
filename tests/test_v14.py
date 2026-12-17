import base64
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from archive_key import ArchiveKey
from batch import run_game
from pak import Repak
from test_optimizer import fixture


class ManualKeyTests(unittest.TestCase):
    def test_key_format(self):
        raw = os.urandom(32)
        for text in (raw.hex(), '0X'+raw.hex().upper(), base64.b64encode(raw).decode()):
            key = ArchiveKey(text)
            self.assertTrue(key.pipe() == raw.hex().encode())
            self.assertNotIn(text, repr(key))
        for text in ('', '0x', 'g'*64, '1'*63, 'a'*65, 'a'*129, None):
            with self.assertRaisesRegex(ValueError, '^Invalid AES-256 key$'):
                ArchiveKey(text)

    @unittest.skipUnless(shutil.which('repak') and importlib.util.find_spec('cryptography'),
                         'needs bundled repak and cryptography')
    def test_encrypted_pak(self):
        from scripts.encrypted_fixture import pak_index
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root/'data'
            data.mkdir()
            (data/'texture.dds').write_bytes(fixture())
            game = root/'game'
            game.mkdir()
            plain = root/'plain.pak'
            Repak().pack(data, plain, '../../../', 'V8B')
            raw = os.urandom(32)
            original = pak_index(plain.read_bytes(), raw)
            pak = game/'test.pak'
            pak.write_bytes(original)
            for key in (None, ArchiveKey(os.urandom(32).hex())):
                with self.assertRaises((RuntimeError, ValueError)):
                    Repak(archive_key=key).info(pak)
            events = []
            report = run_game(game, root/'out', max_size=32, archive_key=ArchiveKey(raw.hex()),
                              notify=events.append)
            self.assertFalse(raw.hex() in json.dumps([report, events]))
            self.assertEqual(report['failed'], [])
            self.assertEqual(report['patches'], 1)
            self.assertTrue(report['packages'][0]['verified'])
            self.assertTrue(pak.read_bytes() == original)
            Repak().info(next((root/'out').rglob('*.pak')))
