import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import toolchain

class ToolchainTests(unittest.TestCase):
    def test_bundled_tools_preferred(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);(path/'bin').mkdir()
            exe=path/'bin'/'repak';exe.write_text('#!/bin/sh\nexit 0\n');exe.chmod(0o755)
            with patch.object(toolchain,'ROOT',path),patch('toolchain.shutil.which',return_value='/usr/bin/repak'):
                self.assertEqual(toolchain.resolve_binary('repak'),str(exe))
                self.assertEqual(toolchain.resolve_binary('repak','/custom/repak'),'/custom/repak')
                self.assertEqual(toolchain.resolve_binary('retoc'),'/usr/bin/repak')
    def test_vendored_dds(self):
        self.assertTrue(Path(toolchain.bundled_cooked()).is_file())
    def test_no_runtime_oodle_download(self):
        source=toolchain.ROOT/'vendor/repak/oodle_loader/src/lib.rs'
        if not source.exists():self.skipTest('source tree not available')
        fn=source.read_text().split('fn fetch_oodle()',1)[1].split('pub struct Oodle',1)[0]
        self.assertNotIn('ureq::get',fn)
        self.assertIn('NEUROVRAM_OODLE_LIBRARY',fn)
    def test_local_repack_dependency(self):
        import tomllib
        root=toolchain.ROOT/'vendor/retoc'
        manifest=tomllib.loads((root/'Cargo.toml').read_text())
        for dep in ('repak','oodle_loader','jmap','ser-hex'):
            entry=manifest['workspace']['dependencies'][dep]
            self.assertIn('path',entry)
            self.assertTrue((root/entry['path']/'Cargo.toml').exists())
        lock=tomllib.loads((root/'Cargo.lock').read_text())
        for pkg in lock['package']:
            if pkg['name'] in ('repak','oodle_loader','jmap','ser-hex'):self.assertNotIn('source',pkg)
