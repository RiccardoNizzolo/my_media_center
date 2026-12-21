"""Exercise session actions without invoking the host login manager or reboot."""
from pathlib import Path
import json
import tempfile
from types import SimpleNamespace
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import client


class SessionActionTests(unittest.TestCase):
    def setUp(self):
        self.account = patch('pwd.getpwuid', return_value=SimpleNamespace(pw_name='family-media'))
        self.account.start()
        self.addCleanup(self.account.stop)

    @patch('client.subprocess.run')
    @patch('client.request')
    @patch('client.Dialog')
    def test_restart_cancel_has_no_effect(self, dialog, request, run):
        dialog.return_value.run.return_value = None
        client.main(['restart'])
        request.assert_not_called()
        run.assert_not_called()

    @patch('client.subprocess.run')
    @patch('client.request')
    @patch('client.Dialog')
    def test_restart_relocks_before_requesting_reboot(self, dialog, request, run):
        dialog.return_value.run.return_value = True
        effects = []
        request.side_effect = lambda value: effects.append(value['op'])
        run.side_effect = lambda *a, **k: effects.append('reboot')
        client.main(['restart'])
        self.assertEqual(effects, ['lock', 'reboot'])
        self.assertEqual(run.call_args.args[0][-3:], ['Reboot', 'b', 'false'])

    @patch('client.subprocess.run')
    @patch('client.request', side_effect=ValueError('controller unavailable'))
    @patch('client.Dialog')
    def test_failed_lock_prevents_restart(self, dialog, request, run):
        dialog.return_value.run.return_value = True
        with self.assertRaises(ValueError):
            client.main(['restart'])
        run.assert_not_called()

    @patch('client.subprocess.run', side_effect=subprocess.TimeoutExpired('gdmflexiserver', 15))
    @patch('client.request')
    def test_switch_failure_has_recovery_instructions(self, request, run):
        with self.assertRaisesRegex(ValueError, r'Ctrl\+Alt\+F3'):
            client.main(['switch-user'])
        request.assert_called_once_with({'op': 'lock'})


class TitlePlaybackTests(unittest.TestCase):
    @patch('client.TitleList')
    @patch('client.Dialog')
    @patch('client.request')
    def test_channel_video_selection_without_pin(self, request, dialog, titles):
        videos = [{'id': 'LD4AF_caU60', 'name': 'Bluey'}]
        request.side_effect = [{'videos': videos, 'name': 'Bluey', 'coverage': '10 verified videos'},
                               {'token': 'lease', 'parent': False}]
        titles.return_value.run.return_value = 'LD4AF_caU60'
        self.assertEqual(client.title_lease(42), {'token': 'lease', 'parent': False})
        titles.assert_called_once_with('youtube', rows=videos, heading='Bluey', message='10 verified videos')
        self.assertEqual(request.call_args.args[0], {'op': 'play', 'id': 42, 'video_id': 'LD4AF_caU60'})
        dialog.assert_not_called()

    @patch('client.TitleList')
    @patch('client.request')
    def test_channel_picker_cancel_does_not_launch(self, request, titles):
        request.return_value = {'videos': [], 'name': 'Bluey', 'coverage': '10 verified videos'}
        titles.return_value.run.return_value = None
        self.assertIsNone(client.title_lease(42))
        request.assert_called_once_with({'op': 'play', 'id': 42})

    @patch('client.TitleList')
    @patch('client.Dialog')
    @patch('client.request')
    def test_series_selection_uses_episode_id_without_pin(self, request, dialog, titles):
        episodes = [{'id': 70276828, 'name': '1. Daniel scopre la scuola'}]
        request.side_effect = [{'episodes': episodes, 'name': 'Daniel Tiger', 'coverage': 'First 10 episodes'},
                               {'token': 'lease', 'parent': False}]
        titles.return_value.run.return_value = 70276828
        self.assertEqual(client.title_lease(42), {'token': 'lease', 'parent': False})
        titles.assert_called_once_with('netflix', rows=episodes, heading='Daniel Tiger',
                                       message='First 10 episodes')
        self.assertEqual(request.call_args.args[0], {'op': 'play', 'id': 42, 'episode_id': 70276828})
        dialog.assert_not_called()

    @patch('client.TitleList')
    @patch('client.request')
    def test_leaving_episode_list_does_not_start_playback(self, request, titles):
        request.return_value = {'episodes': [], 'name': 'Daniel Tiger', 'coverage': 'First 10 episodes'}
        titles.return_value.run.return_value = None
        self.assertIsNone(client.title_lease(42))
        request.assert_called_once_with({'op': 'play', 'id': 42})

    @patch('client.request', return_value={'token': 'lease', 'parent': False})
    @patch('client.Dialog')
    def test_approved_playback_needs_no_parent_prompt(self, dialog, request):
        self.assertEqual(client.title_lease(1), {'token': 'lease', 'parent': False})
        request.assert_called_once_with({'op': 'play', 'id': 1})
        dialog.assert_not_called()


class UnifiedHomeTests(unittest.TestCase):
    def test_home_combines_all_providers_and_keeps_system_actions(self):
        titles = [{'id': 1, 'name': 'Bluey', 'provider': 'youtube'},
                  {'id': 2, 'name': 'Daniel Tiger', 'provider': 'netflix'},
                  {'id': 3, 'name': 'A Prime title', 'provider': 'prime'}]
        with tempfile.TemporaryDirectory() as directory, patch('client.CONFIG', Path(directory)):
            catalog = Path(directory) / 'catalog.json'
            catalog.write_text(json.dumps(titles))
            rows = client.home_rows()
            self.assertEqual(rows[:3], titles)
            self.assertEqual([row['id'] for row in rows[3:]],
                             ['parent-menu', 'switch-user', 'refresh', 'restart'])
            catalog.write_text('[]')
            self.assertEqual(len(client.home_rows()), 4)

    @patch('client.main')
    @patch('client.home_rows', return_value=[{'id': 42, 'name': 'Bluey', 'provider': 'youtube'}])
    @patch('client.TitleList')
    def test_home_launches_selected_title_and_returns_to_list(self, titles, rows, main):
        titles.return_value.run.side_effect = [42, StopIteration]
        with self.assertRaises(StopIteration):
            client.home()
        main.assert_called_once_with(['play', '42'])
        self.assertEqual(rows.call_count, 2)
        self.assertFalse(titles.call_args.kwargs['back'])

    @patch('client.main')
    @patch('client.TitleList')
    def test_parent_configuration_is_reachable_from_unified_home_menu(self, titles, main):
        titles.return_value.run.return_value = 'configuration'
        client.parent_menu()
        rows = titles.call_args.kwargs['rows']
        self.assertIn('configuration', [row['id'] for row in rows])
        main.assert_called_once_with(['parent', 'configuration'])
