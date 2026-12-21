"""Exercise real installer file transitions in a temporary root with OS calls replaced.

These are orchestration tests, not evidence that apt/GDM/systemd run on Ubuntu.
"""

from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import install
from common import Store, export_catalog, write_policy


class InstallerLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.original = b'# Original administrator configuration\n[daemon]\nWaylandEnable=true\n'
        self.paths = {}
        for name in ('APP', 'CONFIG', 'DATABASE', 'POLICY', 'PRIVATE', 'STATE', 'GDM',
                     'ACCOUNTS', 'SERVICE', 'SESSION', 'WRAPPER', 'RESTART_POLICY', 'NATIVE_HOST'):
            target = self.root / str(getattr(install, name)).lstrip('/')
            self.paths[name] = target
            self.stack.enter_context(patch.object(install, name, target))
        self.paths['GDM'].parent.mkdir(parents=True)
        self.paths['GDM'].write_bytes(self.original)
        self.paths['WRAPPER'].parent.mkdir(parents=True)
        state_class = install.InstallationState
        self.stack.enter_context(patch.object(install, 'InstallationState',
                                             side_effect=lambda: state_class(self.paths['STATE'])))
        self.stack.enter_context(patch.object(install, 'Store', side_effect=lambda: Store(self.paths['DATABASE'])))
        self.stack.enter_context(patch.object(install, 'export_catalog',
                                             side_effect=lambda store: export_catalog(store, self.paths['CONFIG'])))
        self.stack.enter_context(patch.object(install, 'write_policy',
                                             side_effect=lambda: write_policy(path=self.paths['POLICY'])))
        self.stack.enter_context(patch.object(install, 'create_icons'))
        self.stack.enter_context(patch.object(install, 'package_extension', return_value={'id': 'a' * 32}))
        self.pin_prompt = self.stack.enter_context(patch.object(install, 'prompt_pin', return_value='001234'))
        self.stack.enter_context(patch.object(install, 'create_account', side_effect=self.account))
        self.stack.enter_context(patch.object(install, 'emergency_lock',
                                             side_effect=lambda: write_policy(path=self.paths['POLICY'])))
        self.stack.enter_context(patch.object(install, 'terminate_media_session'))
        self.packages = self.stack.enter_context(patch.object(install, 'install_packages'))
        self.commands = []
        self.stack.enter_context(patch.object(install, 'run', side_effect=self.fake_run))
        self.ready = self.stack.enter_context(patch.object(install, 'wait_for_controller'))
        self.stack.enter_context(patch('builtins.print'))
        self.args = SimpleNamespace(no_autologin=False, with_docker=False)

    def account(self, state):
        state.value['account_created'] = True
        state.save()

    def fake_run(self, argv, **_kwargs):
        self.commands.append(argv)
        if argv[-3:] == ['enable', '--now', 'family-cinema.service']:
            self.assertNotIn(b'AutomaticLogin=family-media', self.paths['GDM'].read_bytes())
        return SimpleNamespace(returncode=0)

    def test_install_reinstall_rollback_and_reinstall(self):
        install.install(self.args)
        store = Store(self.paths['DATABASE'])
        store.add('netflix', 'Movie', 'https://www.netflix.com/watch/12345678')
        store.set('experimental_netflix', True)
        self.assertIn(b'AutomaticLogin=family-media', self.paths['GDM'].read_bytes())
        self.assertTrue((self.paths['CONFIG'] / 'enabled').exists())
        self.assertTrue(self.paths['SERVICE'].exists())
        # A normal reinstall may already have autologin; disable the first-install assertion.
        self.stack.enter_context(patch.object(install, 'run', return_value=SimpleNamespace(returncode=0)))
        install.install(self.args)
        self.pin_prompt.assert_called_once()
        self.assertEqual(len(store.titles()), 7)
        self.assertTrue(store.get('experimental_netflix'))
        self.assertTrue(store.verify_pin('001234')[0])
        install.rollback()
        self.assertEqual(self.paths['GDM'].read_bytes(), self.original)
        self.assertFalse(self.paths['SERVICE'].exists())
        self.assertFalse(self.paths['SESSION'].exists())
        self.assertFalse(self.paths['RESTART_POLICY'].exists())
        self.assertFalse(self.paths['NATIVE_HOST'].exists())
        self.assertFalse(self.paths['POLICY'].exists())
        self.assertFalse((self.paths['CONFIG'] / 'enabled').exists())
        self.assertTrue(self.paths['DATABASE'].exists())
        install.install(self.args)
        self.assertEqual(len(store.titles()), 7)
        self.pin_prompt.assert_called_once()

    def test_starter_import_preserves_deleted_entries(self):
        install.install(self.args)
        self.assertEqual((self.paths['APP'] / 'netflix-catalog.json').read_bytes(),
                         (install.SOURCE / 'src/netflix-catalog.json').read_bytes())
        self.assertEqual((self.paths['APP'] / 'youtube-catalog.json').read_bytes(),
                         (install.SOURCE / 'src/youtube-catalog.json').read_bytes())
        self.assertIn('client.py home', (self.paths['APP'] / 'session.sh').read_text())
        store = Store(self.paths['DATABASE'])
        self.assertEqual(len(store.titles()), 6)
        self.assertFalse(store.get('experimental_netflix', False))
        first = store.titles()[0]
        store.remove(first['id'])
        install.import_starter_catalog(store)
        self.assertEqual(len(store.titles()), 5)

    def test_starter_import_preserves_preexisting_title(self):
        self.paths['DATABASE'].parent.mkdir(parents=True)
        store = Store(self.paths['DATABASE'])
        store.initialize()
        original_id = store.add('netflix', 'My saved title', 'https://www.netflix.com/watch/81457245')
        install.import_starter_catalog(store)
        install.import_starter_catalog(store)
        self.assertEqual(len(store.titles()), 6)
        first = store.titles()[0]
        self.assertEqual((first['id'], first['name']), (original_id, 'My saved title'))

    def test_upgrade_repairs_id_labels_preserving_custom_names_and_deletions(self):
        install.install(self.args)
        store = Store(self.paths['DATABASE'])
        rows = store.titles()
        with store.connect() as db:
            db.execute('UPDATE titles SET name=? WHERE id=?', ('Netflix title 70278879', rows[1]['id']))
            db.execute('UPDATE titles SET name=? WHERE id=?', ('Our Pimpa', rows[2]['id']))
            db.execute('UPDATE titles SET name=? WHERE id=?', ('Netflix video 81457245', rows[5]['id']))
        store.remove(rows[3]['id'])
        install.import_starter_catalog(store)
        install.import_starter_catalog(store)
        names = {row['id']: row['name'] for row in store.titles()}
        self.assertEqual(names[rows[1]['id']], 'Daniel Tiger')
        self.assertEqual(names[rows[2]['id']], 'Our Pimpa')
        self.assertEqual(names[rows[5]['id']], 'La mamma ghepardo')
        self.assertNotIn(rows[3]['id'], names)
        self.assertEqual(len(names), 5)

    def test_no_autologin_keeps_original_bytes(self):
        self.args.no_autologin = True
        install.install(self.args)
        self.assertEqual(self.paths['GDM'].read_bytes(), self.original)
        self.assertTrue((self.paths['CONFIG'] / 'enabled').exists())

    def test_accounts_service_metadata_survives_reinstall(self):
        install.install(self.args)
        accounts = self.paths['ACCOUNTS']
        accounts.write_text(accounts.read_text() + 'Language=it_IT.UTF-8\n')
        self.stack.enter_context(patch.object(install, 'run', return_value=SimpleNamespace(returncode=0)))
        install.install(self.args)
        self.assertIn('Language=it_IT.UTF-8', accounts.read_text())
        accounts.write_text(accounts.read_text().replace('Session=family-cinema', 'Session=ubuntu'))
        with self.assertRaises(ValueError):
            install.rollback()

    def test_package_failure_restores_login_and_retry_preserves_pin(self):
        self.packages.side_effect = RuntimeError('network unavailable')
        with self.assertRaises(RuntimeError):
            install.install(self.args)
        self.assertEqual(self.paths['GDM'].read_bytes(), self.original)
        self.assertFalse((self.paths['CONFIG'] / 'enabled').exists())
        self.packages.side_effect = None
        install.install(self.args)
        self.pin_prompt.assert_called_once()
        self.assertTrue((self.paths['CONFIG'] / 'enabled').exists())

    def test_controller_failure_never_enables_autologin(self):
        self.ready.side_effect = RuntimeError('controller unavailable')
        with self.assertRaises(RuntimeError):
            install.install(self.args)
        self.assertEqual(self.paths['GDM'].read_bytes(), self.original)
        self.assertFalse((self.paths['CONFIG'] / 'enabled').exists())
        self.assertEqual(__import__('json').loads(self.paths['POLICY'].read_text())['URLAllowlist'], [])

    def test_rollback_refuses_external_gdm_changes_before_effects(self):
        install.install(self.args)
        self.paths['GDM'].write_text('administrator edit')
        self.commands.clear()
        with self.assertRaises(ValueError):
            install.rollback()
        self.assertEqual(self.commands, [])
        self.assertEqual(self.paths['GDM'].read_text(), 'administrator edit')


if __name__ == '__main__':
    unittest.main()
