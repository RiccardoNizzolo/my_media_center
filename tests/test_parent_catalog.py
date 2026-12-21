"""Parent catalog authorization and persistent edits through the controller."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from common import Store, PARENT_SECONDS, HEARTBEAT_SECONDS
from core import Controller
import native_host


class ParentCatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / 'catalog.sqlite3')
        self.store.initialize()
        self.store.set_pin('123456')
        self.now = 0
        self.controller = Controller(self.store, policy=lambda *args: None,
                                     stop_browser=lambda: None, clock=lambda: self.now)
        self.export = patch('core.export_catalog')
        self.exporter = self.export.start()
        self.addCleanup(self.export.stop)

    def unlock(self):
        return self.controller.dispatch({'op':'unlock', 'provider':'netflix', 'pin':'123456'})['token']

    def add(self, token):
        return self.controller.dispatch({'op':'catalog-add', 'token':token, 'provider':'netflix',
                                         'name':'A show', 'url':'https://www.netflix.com/watch/12345678'})

    def test_persistent_add_rename_remove_without_ending_parent_session(self):
        token = self.unlock()
        self.assertTrue(self.add(token)['ok'])
        row = self.controller.dispatch({'op':'catalog-list', 'token':token})['titles'][0]
        self.controller.dispatch({'op':'catalog-rename', 'token':token, 'id':row['id'], 'name':'New name'})
        self.assertEqual(Store(self.store.path).titles()[0]['name'], 'New name')
        self.controller.dispatch({'op':'catalog-remove', 'token':token, 'id':row['id']})
        self.assertEqual(self.store.titles(), [])
        self.assertEqual(self.controller.token, token)
        self.assertEqual(self.exporter.call_count, 3)

    def test_locked_wrong_stale_expired_and_playback_tokens_cannot_edit(self):
        self.assertFalse(self.add('')['ok'])
        token = self.unlock()
        self.assertFalse(self.add('wrong')['ok'])
        newer = self.unlock()
        self.assertFalse(self.add(token)['ok'])
        self.now += HEARTBEAT_SECONDS
        self.assertFalse(self.add(newer)['ok'])
        token = self.unlock()
        self.controller.heartbeat_deadline = PARENT_SECONDS * 2
        self.now += PARENT_SECONDS
        self.assertFalse(self.add(token)['ok'])
        title_id = self.store.add('netflix', 'Movie', 'https://www.netflix.com/watch/12345678')
        playback = self.controller.dispatch({'op':'play', 'id':title_id})
        self.assertFalse(self.add(playback['token'])['ok'])
        self.exporter.assert_not_called()

    def test_invalid_and_duplicate_entries_do_not_change_catalog(self):
        token = self.unlock()
        self.add(token)
        with self.assertRaises(ValueError):
            self.add(token)
        for field, value in [('url', 'https://evil.example/watch/12345678'), ('name', None)]:
            message = {'op':'catalog-add', 'token':token, 'provider':'netflix',
                       'name':'Invalid', 'url':'https://www.netflix.com/watch/12345679'}
            message[field] = value
            with self.assertRaises(ValueError):
                self.controller.dispatch(message)
        self.assertEqual(len(self.store.titles()), 1)

    def test_configuration_unlock_uses_extension_policy(self):
        with patch('core.navigation_config', return_value={'id':'a' * 32}):
            lease = self.controller.dispatch({'op':'unlock', 'provider':'configuration', 'pin':'123456'})
        self.assertTrue(lease['parent'])
        self.assertTrue(lease['url'].endswith('/configuration.html'))

    def test_native_host_uses_inherited_token_and_only_catalog_operations(self):
        with patch.dict(os.environ, {'FAMILY_CINEMA_TOKEN':'actual'}), patch('native_host.request') as request:
            native_host.handle({'op':'catalog-list', 'token':'forged'})
            request.assert_called_once_with({'op':'catalog-list', 'token':'actual'})
            with self.assertRaises(ValueError):
                native_host.handle({'op':'unlock'})

    def test_parent_edits_refresh_unified_home_and_keep_verified_playback(self):
        import client
        from common import export_catalog
        token = self.unlock()
        directory = self.store.path.parent
        self.exporter.side_effect = lambda store: export_catalog(store, directory)
        with patch('client.CONFIG', directory):
            for provider, name, url, key in (
                ('netflix', 'Daniel Tiger', 'https://www.netflix.com/browse?jbv=70278879', 'episodes'),
                ('youtube', 'Bluey', 'https://www.youtube.com/@BlueyOfficialChannel/videos', 'videos'),
            ):
                self.controller.dispatch({'op':'catalog-add', 'token':token, 'provider':provider,
                                          'name':name, 'url':url})
                row = next(row for row in client.home_rows() if row['name'] == name)
                self.assertIn(key, self.controller.dispatch({'op':'play', 'id':row['id']}))
                self.controller.dispatch({'op':'catalog-remove', 'token':token, 'id':row['id']})
                self.assertNotIn(row['id'], [row['id'] for row in client.home_rows()])

    def test_native_add_canonicalizes_tracking_before_bounded_socket_request(self):
        with patch.dict(os.environ, {'FAMILY_CINEMA_TOKEN':'actual'}), patch('native_host.request') as request:
            native_host.handle({'op':'catalog-add', 'provider':'netflix', 'name':'A show',
                                'url':'https://www.netflix.com/watch/12345678?tracking=' + 'x' * 1800})
            self.assertEqual(request.call_args.args[0]['url'], 'https://www.netflix.com/watch/12345678')
