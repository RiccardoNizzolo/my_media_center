"""Check packaging interoperability, persistent identity and managed-policy wiring."""

import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from common import NAVIGATION_UPDATE, chrome_policy, navigation_config
from extension_package import package_extension


def fields(data):
    position = 0
    def integer():
        nonlocal position
        value, shift = 0, 0
        while True:
            byte = data[position]
            position += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value
            shift += 7
    result = {}
    while position < len(data):
        tag = integer()
        if tag & 7 != 2:
            raise AssertionError('Expected length-delimited protobuf field')
        length = integer()
        result[tag >> 3] = data[position:position + length]
        position += length
    return result


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'source'
        shutil.copytree(Path(__file__).resolve().parents[1] / 'extension', self.source)
        self.private = self.root / 'private'
        self.private.mkdir(mode=0o700)
        self.destination = self.root / 'package'
        self.metadata = self.root / 'navigation.json'
        self.openssl = shutil.which('openssl')
        if not self.openssl:
            self.skipTest('OpenSSL is required for extension package checks')

    def package(self):
        return package_extension(self.source, self.private, self.destination, self.metadata, self.openssl)

    def test_crx_signature_zip_manifest_and_update_xml_agree(self):
        meta = self.package()
        data = (self.destination / 'navigation.crx').read_bytes()
        self.assertEqual(data[:4], b'Cr24')
        version, length = struct.unpack('<II', data[4:12])
        self.assertEqual(version, 3)
        header = fields(data[12:12 + length])
        proof = fields(header[2])
        public = self.root / 'public.der'
        signature = self.root / 'signature'
        public.write_bytes(proof[1])
        signature.write_bytes(proof[2])
        content = data[12 + length:]
        message = b'CRX3 SignedData\x00' + struct.pack('<I', len(header[10000])) + header[10000] + content
        result = subprocess.run([self.openssl, 'dgst', '-sha256', '-verify', str(public), '-keyform', 'DER',
                                 '-signature', str(signature)], input=message, capture_output=True, check=True)
        self.assertIn(b'Verified OK', result.stdout)
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual(manifest['manifest_version'], 3)
            self.assertEqual(manifest['version'], meta['version'])
            for name in manifest['content_scripts'][0]['js'] + manifest['content_scripts'][0]['css']:
                self.assertIn(name, archive.namelist())
            self.assertNotIn('navigation-key.pem', archive.namelist())
        xml = ET.fromstring((self.destination / 'updates.xml').read_text())
        app = xml.find('{*}app')
        self.assertEqual(app.attrib['appid'], meta['id'])
        self.assertEqual(app.find('{*}updatecheck').attrib['version'], manifest['version'])
        self.assertEqual((self.private / 'navigation-key.pem').stat().st_mode & 0o777, 0o600)

    def test_reinstall_keeps_identity_and_only_changed_source_increases_version(self):
        first = self.package()
        self.assertEqual(self.package(), first)
        script = self.source / 'navigation.js'
        script.write_text(script.read_text() + '\n// Changed source\n')
        updated = self.package()
        self.assertEqual(updated['id'], first['id'])
        self.assertEqual(updated['version'], '1.0.2')

    def test_missing_existing_key_does_not_silently_change_extension_identity(self):
        self.package()
        (self.private / 'navigation-key.pem').unlink()
        with self.assertRaises(ValueError):
            self.package()

    def test_policy_forces_local_updates_without_allowing_file_navigation(self):
        meta = {'id': 'a' * 32, 'version': '1.0.1', 'update_url': NAVIGATION_UPDATE}
        self.metadata.write_text(json.dumps(meta))
        self.assertEqual(navigation_config(self.metadata), meta)
        with patch('common.navigation_config', return_value=meta):
            policy = chrome_policy()
        self.assertTrue(policy['ExtensionSettings'][meta['id']]['override_update_url'])
        self.assertEqual(policy['URLAllowlist'], [])
        meta['update_url'] = 'https://other.invalid/update.xml'
        self.metadata.write_text(json.dumps(meta))
        self.assertIsNone(navigation_config(self.metadata))


if __name__ == '__main__':
    unittest.main()
