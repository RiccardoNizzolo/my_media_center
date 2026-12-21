"""Validate system path permissions without changing host system directories."""

from pathlib import Path
import stat
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from install import safe_path


class InstallerPathTests(unittest.TestCase):
    def check_path(self, changed, *, uid=0, gid=0, mode=stat.S_IFDIR | 0o775,
                   symlink=False):
        target = Path('/var/lib/AccountsService/users/family-media')

        def metadata(path):
            if path == changed:
                return SimpleNamespace(st_uid=uid, st_gid=gid, st_mode=mode)
            return SimpleNamespace(st_uid=0, st_gid=0, st_mode=stat.S_IFDIR | 0o755)

        with patch.object(Path, 'exists', return_value=True), \
                patch.object(Path, 'is_symlink', lambda path: symlink and path == changed), \
                patch.object(Path, 'stat', metadata):
            safe_path(target)

    def test_root_accounts_service_parent_can_be_group_writable(self):
        self.check_path(Path('/var/lib/AccountsService'))

    def test_accounts_service_parent_rejects_unsafe_ownership_and_modes(self):
        cases = ({'uid': 1000}, {'gid': 1000}, {'mode': stat.S_IFDIR | 0o777},
                 {'mode': stat.S_IFREG | 0o775}, {'symlink': True})
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.check_path(Path('/var/lib/AccountsService'), **case)

    def test_exception_does_not_apply_to_other_ancestors_or_files(self):
        for path in ('/var/lib', '/var/lib/AccountsService/users',
                     '/var/lib/AccountsService/users/family-media'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.check_path(Path(path))
