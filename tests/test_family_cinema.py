import configparser
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from common import (HEARTBEAT_SECONDS, PARENT_SECONDS, PIN_ITERATIONS, REMAPAD_ID,
                    Store, atomic_write, canonical_url, chrome_policy, export_catalog,
                    render_flex, title_name, url_filter)
from core import Controller, read_request
from install import InstallationState, gdm_configuration, validate_package


class StoreFixture:
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.store = Store(self.directory / 'catalog.sqlite3')
        self.store.initialize()


class CatalogTests(StoreFixture, unittest.TestCase):
    def test_canonical_urls(self):
        cases = [
            ('netflix', 'https://www.netflix.com/browse/genre/2243108?bc=34399&jbv=81276049',
             'https://www.netflix.com/browse?jbv=81276049'),
            ('youtube', 'https://www.youtube.com/@BlueyOfficialChannel/videos',
             'https://www.youtube.com/@BlueyOfficialChannel/videos'),
            ('netflix', 'https://www.netflix.com/watch/12345678?tracking=foo#bar',
             'https://www.netflix.com/watch/12345678'),
            ('youtube', 'https://youtu.be/AbC_123-xyz?t=10',
             'https://www.youtube.com/watch?v=AbC_123-xyz'),
            ('prime', 'https://www.amazon.it/dp/B012345678?tag=foo',
             'https://www.amazon.it/gp/video/detail/B012345678'),
            ('prime', 'https://www.primevideo.com/detail/ABC1234567/',
             'https://www.primevideo.com/detail/ABC1234567'),
        ]
        for provider, value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(canonical_url(provider, value), expected)

    def test_reject_unsafe_and_ambiguous_urls(self):
        values = [
            ('netflix', 'https://www.netflix.com/browse?jbv=81276049&jbv=81577604'),
            ('netflix', 'https://www.netflix.com/browse'),
            ('youtube', 'https://www.youtube.com/@BlueyOfficialChannel/videos/other'),
            ('netflix', 'http://www.netflix.com/watch/12345678'),
            ('netflix', 'https://www.netflix.com.evil.example/watch/12345678'),
            ('netflix', 'https://user:pass@www.netflix.com/watch/12345678'),
            ('netflix', 'https://www.netflix.com:443/watch/12345678'),
            ('netflix', 'https://www.netflix.com/title/12345678'),
            ('netflix', 'https://www.netflix.com/watch/12345678\n'),
            ('netflix', 'https://www.netflix.com/watch/%31%32%33%34%35'),
            ('netflix', 'https://www.netflix.com\\@evil.example/watch/12345678'),
            ('youtube', 'https://www.youtube.com/watch?v=AbC_123-xyz&v=aaaaaaaaaaa'),
            ('youtube', 'https://www.youtube.com/playlist?list=aaaaaaaaaaa'),
            ('prime', 'https://www.primevideo.com/detail/ID;touch/tmp/x'),
        ]
        for provider, value in values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                canonical_url(provider, value)

    def test_add_duplicate_remove_and_reinitialize_preserves_data(self):
        title_id = self.store.add('youtube', 'Cartoon', 'https://youtu.be/AbC_123-xyz')
        with self.assertRaises(ValueError):
            self.store.add('youtube', 'Other name', 'https://www.youtube.com/watch?v=AbC_123-xyz')
        self.store.initialize()
        self.assertEqual(self.store.titles()[0]['id'], title_id)
        self.store.remove(title_id)
        self.assertEqual(self.store.titles(), [])
        with self.assertRaises(ValueError):
            self.store.remove(title_id)

    def test_invalid_names_cannot_inject_ini(self):
        for name in ('', 'x' * 81, 'name;command', 'name\n[Injected]', 'a\x00b'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                title_name(name)

    def test_menu_opens_title_list_without_names_in_commands(self):
        self.store.add('netflix', 'Movie $(touch /tmp/never) `echo no`',
                       'https://www.netflix.com/watch/12345678')
        export_catalog(self.store, self.directory)
        menu = (self.directory / 'flex.ini').read_text()
        entry = next(line for line in menu.splitlines() if line.startswith('Entry=All titles;'))
        self.assertEqual(entry.split(';')[2], '/usr/bin/python3 -I /opt/family-cinema/client.py home')
        self.assertNotIn('Movie $', menu)
        self.assertEqual(json.loads((self.directory / 'catalog.json').read_text())[0]['name'],
                         'Movie $(touch /tmp/never) `echo no`')
        config = configparser.ConfigParser(strict=False, interpolation=None)
        config.read_string(menu)
        self.assertEqual(config['Background']['Mode'], 'Color')
        self.assertEqual(config['Gamepad']['Enabled'], 'true')
        self.assertNotIn('pin', (self.directory / 'catalog.json').read_text())

    def test_url_filter_preserves_youtube_id_in_policy_syntax(self):
        self.assertEqual(url_filter('https://www.youtube.com/watch?v=AbC_123-xyz'),
                         'https://.www.youtube.com/watch?v=AbC_123-xyz')

    def test_missing_or_corrupt_database_fails(self):
        with self.assertRaises(sqlite3.OperationalError):
            Store(self.directory / 'missing').titles()
        self.store.path.write_bytes(b'not a sqlite database')
        with self.assertRaises(sqlite3.DatabaseError):
            self.store.titles()

    def test_private_database_permissions(self):
        self.assertEqual(self.store.path.stat().st_mode & 0o777, 0o600)


class PinTests(StoreFixture, unittest.TestCase):
    # Keep PIN tests with the actual production work factor.
    def test_leading_zeros_and_hash_storage(self):
        self.store.set_pin('001234')
        record = self.store.get('pin')
        self.assertNotIn('001234', json.dumps(record))
        self.assertEqual(record['iterations'], PIN_ITERATIONS)
        self.assertTrue(self.store.verify_pin('001234', now=100)[0])
        self.assertFalse(self.store.verify_pin('1234', now=101)[0])

    def test_lockout_survives_reopen_and_blocks_correct_pin(self):
        self.store.set_pin('001234')
        for _ in range(5):
            self.assertFalse(self.store.verify_pin('000000', now=100)[0])
        reopened = Store(self.store.path)
        self.assertFalse(reopened.verify_pin('001234', now=399)[0])
        self.assertTrue(reopened.verify_pin('001234', now=400)[0])
        self.assertEqual(reopened.get('pin')['failures'], 0)

    def test_non_ascii_or_wrong_length_pin_rejected(self):
        for value in ('12345', '123456789', '１２３４５６', '12345a'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.store.set_pin(value)


class FakeStore:
    def verify_pin(self, pin):
        return pin == '001234', 'denied'

    def titles(self):
        return [{'id': 1, 'provider': 'youtube', 'url': 'https://www.youtube.com/watch?v=AbC_123-xyz'}]

    def get(self, key, default=None):
        return self.experimental

    experimental = False


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.effects = []
        self.store = FakeStore()
        self.controller = Controller(self.store, policy=lambda allow=(): self.effects.append(('policy', list(allow))),
                                     stop_browser=lambda: self.effects.append(('kill',)), clock=lambda: self.now)

    def unlock(self, provider='netflix'):
        return self.controller.dispatch({'op': 'unlock', 'pin': '001234', 'provider': provider})

    def test_startup_is_locked_and_stops_existing_browser(self):
        self.assertEqual(self.effects, [('kill',), ('policy', [])])
        self.assertFalse(self.controller.dispatch({'op': 'status'})['active'])

    def test_parent_policy_is_scoped_to_selected_provider(self):
        self.unlock()
        self.assertEqual(self.effects[-1], ('policy', ['https://netflix.com']))
        self.assertTrue(self.controller.parent)

    def test_wrong_pin_does_not_change_policy(self):
        effects = self.effects.copy()
        self.assertFalse(self.controller.dispatch({'op': 'unlock', 'pin': '123456', 'provider': 'netflix'})['ok'])
        self.assertEqual(self.effects, effects)

    def test_parent_deadline_is_not_extended_by_heartbeats(self):
        lease = self.unlock()
        for tick in range(1, PARENT_SECONDS, 5):
            self.now = 100 + tick
            self.assertTrue(self.controller.dispatch({'op': 'heartbeat', 'token': lease['token']})['ok'])
        self.now = 100 + PARENT_SECONDS
        self.assertFalse(self.controller.dispatch({'op': 'heartbeat', 'token': lease['token']})['ok'])
        self.assertEqual(self.effects[-2:], [('kill',), ('policy', [])])

    def test_dead_client_is_relocked(self):
        self.unlock()
        self.now += HEARTBEAT_SECONDS
        self.controller.expire()
        self.assertFalse(self.controller.parent)
        self.assertIsNone(self.controller.token)

    def test_stale_cleanup_cannot_close_a_new_session(self):
        old = self.unlock()
        new = self.unlock('prime')
        self.controller.dispatch({'op': 'lock', 'token': old['token']})
        self.assertEqual(self.controller.token, new['token'])

    def test_wrong_token_does_not_renew_lease(self):
        self.unlock()
        deadline = self.controller.heartbeat_deadline
        self.now += 3
        self.assertFalse(self.controller.dispatch({'op': 'heartbeat', 'token': 'bad'})['ok'])
        self.assertEqual(deadline, self.controller.heartbeat_deadline)

    def test_approved_playback_opens_without_pin_even_with_legacy_disabled_setting(self):
        self.store.experimental = False
        self.store.verify_pin = lambda pin: self.fail('Approved playback must not check a PIN')
        for operation in ('play', 'open-title'):
            result = self.controller.dispatch({'op': operation, 'id': 1})
            self.assertFalse(result['parent'])
            self.assertEqual(result['url'], self.store.titles()[0]['url'])
            self.assertEqual(result['seconds'], 6 * 60 * 60)
            self.assertEqual(self.effects[-1][1], ['https://.www.youtube.com/watch?v=AbC_123-xyz',
                                                 'https://.consent.youtube.com/'])

    def test_parent_title_requires_pin_and_uses_catalog_url(self):
        request = {'op': 'unlock', 'id': 1, 'provider': 'youtube', 'pin': 'wrong'}
        self.assertFalse(self.controller.dispatch(request)['ok'])
        self.assertIsNone(self.controller.token)
        request.update(pin='001234', url='https://evil.example')
        result = self.controller.dispatch(request)
        self.assertEqual(result['url'], self.store.titles()[0]['url'])
        self.assertTrue(result['parent'])
        self.assertEqual(result['seconds'], PARENT_SECONDS)

    def test_parent_title_rejects_mismatched_provider_and_invalid_ids(self):
        for provider, title_id in [('netflix', 1), ('youtube', True), ('youtube', 99)]:
            with self.subTest(provider=provider, title_id=title_id), self.assertRaises(ValueError):
                self.controller.dispatch({'op': 'unlock', 'id': title_id,
                                          'provider': provider, 'pin': '001234'})
        self.assertIsNone(self.controller.token)

    def test_playback_uses_validated_database_url(self):
        self.store.experimental = True
        result = self.controller.dispatch({'op': 'play', 'id': 1, 'url': 'https://evil.example'})
        self.assertEqual(result['url'], self.store.titles()[0]['url'])
        self.assertFalse(result['parent'])
        self.assertEqual(self.effects[-1][1], ['https://.www.youtube.com/watch?v=AbC_123-xyz',
                                                 'https://.consent.youtube.com/'])

    def netflix_series(self):
        self.store.titles = lambda: [{'id': 42, 'name': 'Daniel Tiger', 'provider': 'netflix',
                                     'url': 'https://www.netflix.com/browse?jbv=70278879'}]
        self.store.verify_pin = lambda pin: self.fail('Series playback must not check a PIN')

    def bluey_channel(self):
        self.store.titles = lambda: [{'id': 42, 'name': 'Bluey Official Channel', 'provider': 'youtube',
                                     'url': 'https://www.youtube.com/@BlueyOfficialChannel/videos'}]
        self.store.verify_pin = lambda pin: self.fail('Bluey playback must not check a PIN')

    def test_bluey_selection_returns_verified_videos_without_opening_channel_page(self):
        self.bluey_channel()
        effects = self.effects.copy()
        result = self.controller.dispatch({'op': 'play', 'id': 42})
        self.assertEqual(len(result['videos']), 10)
        self.assertEqual(result['videos'][0]['id'], 'LD4AF_caU60')
        self.assertIn('Bluey', result['videos'][0]['name'])
        self.assertEqual(self.effects, effects)
        self.assertIsNone(self.controller.token)
        self.assertLess(len(json.dumps(result).encode()) + 1, 4096)

    def test_bluey_video_launches_directly_without_pin(self):
        self.bluey_channel()
        result = self.controller.dispatch({'op': 'play', 'id': 42, 'video_id': 'LD4AF_caU60',
                                           'url': 'https://www.youtube.com/watch?v=AbC_123-xyz'})
        self.assertFalse(result['parent'])
        self.assertEqual(result['url'], 'https://www.youtube.com/watch?v=LD4AF_caU60')
        self.assertEqual(self.effects[-1][1], ['https://.www.youtube.com/watch?v=LD4AF_caU60',
                                             'https://.consent.youtube.com/'])

    def test_bluey_rejects_unlisted_video_and_deleted_channel(self):
        self.bluey_channel()
        for value in ('AbC_123-xyz', True, 70276828):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.controller.dispatch({'op': 'play', 'id': 42, 'video_id': value})
        self.store.titles = lambda: []
        with self.assertRaises(ValueError):
            self.controller.dispatch({'op': 'play', 'id': 42, 'video_id': 'LD4AF_caU60'})
        self.assertIsNone(self.controller.token)

    def test_series_selection_returns_episode_list_without_browser_lease(self):
        self.netflix_series()
        effects = self.effects.copy()
        result = self.controller.dispatch({'op': 'play', 'id': 42})
        self.assertEqual(result['episodes'][0]['id'], 70276828)
        self.assertIn('Daniel', result['episodes'][0]['name'])
        self.assertIn('First 10', result['coverage'])
        self.assertEqual(self.effects, effects)
        self.assertIsNone(self.controller.token)
        self.assertLess(len(json.dumps(result).encode()) + 1, 4096)

    def test_series_episode_launches_directly_with_only_verified_episode_rules(self):
        self.netflix_series()
        result = self.controller.dispatch({'op': 'play', 'id': 42, 'episode_id': 70276828,
                                           'url': 'https://www.netflix.com/watch/99999999'})
        self.assertEqual(result['url'], 'https://www.netflix.com/watch/70276828')
        self.assertFalse(result['parent'])
        self.assertEqual(result['seconds'], 6 * 60 * 60)
        allow = self.effects[-1][1]
        self.assertEqual(len(allow), 10)
        self.assertIn('https://.www.netflix.com/watch/70276829', allow)
        self.assertNotIn('https://.www.netflix.com/watch/99999999', allow)
        self.assertTrue(all(rule.startswith('https://.www.netflix.com/watch/') for rule in allow))

    def test_pimpa_has_its_own_episode_list(self):
        self.store.titles = lambda: [{'id': 42, 'name': 'Pimpa', 'provider': 'netflix',
                                     'url': 'https://www.netflix.com/browse?jbv=81104308'}]
        result = self.controller.dispatch({'op': 'play', 'id': 42})
        self.assertEqual(result['episodes'][0]['id'], 81104310)
        self.assertEqual(len(result['episodes']), 10)
        self.assertLess(len(json.dumps(result).encode()) + 1, 4096)
        lease = self.controller.dispatch({'op': 'play', 'id': 42, 'episode_id': 81104310})
        self.assertEqual(lease['url'], 'https://www.netflix.com/watch/81104310')
        self.assertNotIn('https://.www.netflix.com/watch/70276828', self.effects[-1][1])

    def test_episode_must_belong_to_selected_approved_series(self):
        self.netflix_series()
        for episode_id in (81104310, 99999999, True, '70276828'):
            with self.subTest(episode_id=episode_id), self.assertRaises(ValueError):
                self.controller.dispatch({'op': 'play', 'id': 42, 'episode_id': episode_id})
        self.store.titles = lambda: []
        with self.assertRaises(ValueError):
            self.controller.dispatch({'op': 'play', 'id': 42, 'episode_id': 70276828})
        self.assertIsNone(self.controller.token)

    def test_movie_browse_links_launch_verified_movie_id(self):
        for identifier in ('81276049', '81577604'):
            with self.subTest(identifier=identifier):
                self.store.titles = lambda: [{'id': 1, 'provider': 'netflix',
                                             'url': f'https://www.netflix.com/browse?jbv={identifier}'}]
                result = self.controller.dispatch({'op': 'play', 'id': 1})
                self.assertEqual(result['url'], f'https://www.netflix.com/watch/{identifier}')
                self.assertEqual(self.effects[-1][1], [f'https://.www.netflix.com/watch/{identifier}'])
                self.assertFalse(result['parent'])

    def test_explicit_movie_watch_link_is_unchanged(self):
        self.store.titles = lambda: [{'id': 1, 'provider': 'netflix',
                                     'url': 'https://www.netflix.com/watch/81457245'}]
        result = self.controller.dispatch({'op': 'play', 'id': 1})
        self.assertEqual(result['url'], 'https://www.netflix.com/watch/81457245')
        self.assertEqual(self.effects[-1][1], ['https://.www.netflix.com/watch/81457245'])
        with self.assertRaises(ValueError):
            self.controller.dispatch({'op': 'play', 'id': 1, 'episode_id': 70276828})

    def test_unknown_title_and_operation_rejected(self):
        for request in ({'op': 'play', 'id': True}, {'op': 'play', 'id': 99}, {'op': 'shell'}, []):
            with self.subTest(request=request), self.assertRaises(ValueError):
                self.controller.dispatch(request)

    def test_policy_failure_does_not_grant_session(self):
        def fail_on_allow(allow=()):
            if allow:
                raise OSError('disk error')
            self.effects.append(('policy', []))
        self.controller.policy = fail_on_allow
        with self.assertRaises(OSError):
            self.unlock()
        self.assertIsNone(self.controller.token)
        self.assertEqual(self.effects[-1], ('policy', []))

    def test_relock_still_writes_deny_policy_when_kill_fails(self):
        self.unlock()
        def fail():
            raise OSError('kill failed')
        self.controller.stop_browser = fail
        with self.assertRaises(OSError):
            self.controller.lock()
        self.assertIsNone(self.controller.token)
        self.assertEqual(self.effects[-1], ('policy', []))


class ProtocolTests(unittest.TestCase):
    def send(self, value):
        first, second = socket.socketpair()
        self.addCleanup(first.close)
        self.addCleanup(second.close)
        first.sendall(value)
        first.shutdown(socket.SHUT_WR)
        return read_request(second)

    def test_one_request(self):
        self.assertEqual(self.send(b'{"op":"status"}\n'), {'op': 'status'})

    def test_oversize_incomplete_and_multiple_requests(self):
        for value in (b'a' * 1025, b'{"op":"status"}', b'{}\n{}\n', b'not JSON\n'):
            with self.subTest(value=value[:20]), self.assertRaises(ValueError):
                self.send(value)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.state = InstallationState(self.directory / 'state.json')
        self.target = self.directory / 'gdm.conf'

    def test_exact_restore_and_repeat_install_keep_first_backup(self):
        original = b'# Original comment\n[daemon]\nWaylandEnable=true\n'
        self.target.write_bytes(original)
        self.target.chmod(0o640)
        self.state.write(self.target, b'first version')
        self.state.write(self.target, b'second version')
        reopened = InstallationState(self.state.path)
        reopened.restore(self.target)
        self.assertEqual(self.target.read_bytes(), original)
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o640)
        reopened.write(self.target, b'reinstalled')
        self.assertEqual(reopened.original(self.target), original)

    def test_rollback_removes_only_new_integration_file(self):
        self.state.write(self.target, 'new')
        self.state.restore(self.target)
        self.assertFalse(self.target.exists())

    def test_modified_configuration_is_not_overwritten(self):
        self.target.write_bytes(b'original')
        self.state.write(self.target, 'installed')
        self.target.write_text('administrator edit')
        with self.assertRaises(ValueError):
            self.state.restore(self.target)
        with self.assertRaises(ValueError):
            self.state.write(self.target, 'upgrade')
        self.assertEqual(self.target.read_text(), 'administrator edit')

    def test_interruption_after_capture_before_write_is_recoverable(self):
        self.target.write_text('original')
        self.state.capture(self.target)
        self.state.value['files'][str(self.target)]['installed_hash'] = 'future write hash'
        self.state.save()
        reopened = InstallationState(self.state.path)
        reopened.verify(self.target)
        reopened.write(self.target, 'retry')
        reopened.restore(self.target)
        self.assertEqual(self.target.read_text(), 'original')

    def test_autologin_preserves_wayland_and_disables_timed_login(self):
        original = b'[daemon]\nWaylandEnable=true\nTimedLoginEnable=true\n[security]\nDisallowTCP=true\n'
        result = gdm_configuration(original, True)
        config = configparser.ConfigParser()
        config.read_string(result.decode())
        self.assertEqual(config['daemon']['AutomaticLogin'], 'family-media')
        self.assertEqual(config['daemon']['WaylandEnable'], 'true')
        self.assertEqual(config['daemon']['TimedLoginEnable'], 'false')
        self.assertEqual(config['security']['DisallowTCP'], 'true')
        self.assertEqual(gdm_configuration(original, False), original)

    def test_atomic_write_refuses_symlink(self):
        victim = self.directory / 'victim'
        victim.write_text('retain')
        self.target.symlink_to(victim)
        with self.assertRaises(ValueError):
            atomic_write(self.target, 'overwrite')
        self.assertEqual(victim.read_text(), 'retain')

    def test_package_identity_is_checked(self):
        class Output:
            stdout = 'other-package\n'
        with patch('install.run', return_value=Output()), self.assertRaises(ValueError):
            validate_package('/tmp/file.deb', 'flex-launcher', '2.2')

    def test_policy_preserves_sandbox_and_limits_extensions(self):
        policy = chrome_policy()
        self.assertEqual(policy['URLBlocklist'], ['*'])
        self.assertEqual(policy['URLAllowlist'], [])
        self.assertEqual(policy['ExtensionSettings']['*']['installation_mode'], 'blocked')
        self.assertEqual(policy['ExtensionSettings'][REMAPAD_ID]['installation_mode'], 'force_installed')
        self.assertEqual(policy['DeveloperToolsAvailability'], 2)


if __name__ == '__main__':
    unittest.main()
