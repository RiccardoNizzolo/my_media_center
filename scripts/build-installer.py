#!/usr/bin/env python3
"""Build a portable installer bundle without developer caches or machine secrets."""

import gzip
import hashlib
from pathlib import Path
import tarfile

root = Path(__file__).resolve().parents[1]
destination = root / 'dist'
destination.mkdir(exist_ok=True)
archive = destination / 'family-cinema-installer.tar.gz'
names = ('install-family-cinema.sh', 'README.md', 'family-cinema-specification.md',
         'package.json', 'package-lock.json', 'src', 'config', 'extension', 'docs', 'tests', 'scripts', '.github')
paths = []
for name in names:
    path = root / name
    paths.extend(p for p in path.rglob('*') if p.is_file()) if path.is_dir() else paths.append(path)
with archive.open('wb') as output:
    with gzip.GzipFile(filename='', mode='wb', fileobj=output, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w') as bundle:
            for path in sorted(paths):
                if '__pycache__' in path.parts or path.suffix in ('.pyc', '.pyo'):
                    continue
                info = bundle.gettarinfo(str(path), arcname='family-cinema/' + str(path.relative_to(root)))
                info.uid = info.gid = info.mtime = 0
                info.uname = info.gname = ''
                info.mode = 0o755 if path.suffix == '.sh' else 0o644
                with path.open('rb') as source:
                    bundle.addfile(info, source)
checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
(destination / 'SHA256SUMS').write_text(f'{checksum}  {archive.name}\n')
print(f'Created {archive} ({archive.stat().st_size} bytes)')
