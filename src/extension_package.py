"""Package the local navigation extension in Chrome's CRX3 container.

OpenSSL performs key generation and signing. The protobuf encoder only serializes
container fields. See Chromium components/crx_file/crx_creator.cc and crx3.proto.
"""

import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import zipfile
from xml.sax.saxutils import quoteattr

from common import atomic_write


def varint(number):
    result = bytearray()
    while number > 127:
        result.append((number & 127) | 128)
        number >>= 7
    result.append(number)
    return bytes(result)


def field(number, data):
    return varint((number << 3) | 2) + varint(len(data)) + data


def package_extension(source, private, destination, metadata, openssl='/usr/bin/openssl'):
    source, private, destination, metadata = map(Path, (source, private, destination, metadata))
    key = private / 'navigation-key.pem'
    build = private / 'navigation-build.json'
    previous = json.loads(build.read_text()) if build.exists() else {}
    if metadata.exists() and not previous:
        raise ValueError('Navigation build state is missing. Restore it from the private backup.')
    if not key.exists():
        if previous or metadata.exists():
            raise ValueError('Navigation signing key is missing. Restore it from the private backup.')
        generated = subprocess.run([openssl, 'genpkey', '-algorithm', 'RSA', '-pkeyopt',
                                    'rsa_keygen_bits:2048'], capture_output=True, check=True).stdout
        atomic_write(key, generated, 0o600)
    public = subprocess.run([openssl, 'pkey', '-in', str(key), '-pubout', '-outform', 'DER'],
                            capture_output=True, check=True).stdout
    identity = hashlib.sha256(public).digest()[:16]
    extension_id = ''.join(chr(ord('a') + int(n, 16)) for n in identity.hex())
    files = {path.name: path.read_bytes() for path in sorted(source.iterdir()) if path.is_file()}
    fingerprint = hashlib.sha256()
    fingerprint.update(Path(__file__).read_bytes())
    for name, content in files.items():
        fingerprint.update(name.encode() + b'\x00' + content + b'\x00')
    source_hash = fingerprint.hexdigest()
    revision = previous.get('revision', 0) + (previous.get('source_hash') != source_hash)
    if not 1 <= revision <= 65535:
        raise ValueError('Navigation package revision is outside Chrome version limits.')
    version = f'1.0.{revision}'
    manifest = json.loads(files['manifest.json'])
    manifest['version'] = version
    # Enterprise policy supplies/overrides the local file update URL.
    files['manifest.json'] = (json.dumps(manifest, indent=2) + '\n').encode()
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as output:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            output.writestr(info, content)
    zipped = archive.getvalue()
    signed_header = field(1, identity)
    message = b'CRX3 SignedData\x00' + struct.pack('<I', len(signed_header)) + signed_header + zipped
    signature = subprocess.run([openssl, 'dgst', '-sha256', '-sign', str(key)],
                               input=message, capture_output=True, check=True).stdout
    proof = field(1, public) + field(2, signature)
    header = field(2, proof) + field(10000, signed_header)
    crx = b'Cr24' + struct.pack('<II', 3, len(header)) + header + zipped
    destination.mkdir(parents=True, exist_ok=True)
    package = destination / 'navigation.crx'
    updates = destination / 'updates.xml'
    atomic_write(package, crx)
    atomic_write(updates, '<?xml version="1.0" encoding="UTF-8"?>\n'
                 '<gupdate xmlns="http://www.google.com/update2/response" protocol="2.0">'
                 f'<app appid={quoteattr(extension_id)}><updatecheck codebase={quoteattr(package.as_uri())} '
                 f'version={quoteattr(version)}/></app></gupdate>\n')
    atomic_write(build, json.dumps({'revision': revision, 'source_hash': source_hash}) + '\n', 0o600)
    result = {'id': extension_id, 'version': version, 'update_url': updates.as_uri()}
    atomic_write(metadata, json.dumps(result) + '\n')
    return result
