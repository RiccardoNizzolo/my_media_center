"""Exercise session actions without invoking the host login manager or reboot."""
from pathlib import Path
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
    @patch('client.request')
    @patch('client.Dialog')
    def test_parent_cancel_does_not_unlock(self, dialog, request):
        request.return_value = {'requires_parent': True, 'provider': 'youtube'}
        dialog.return_value.run.return_value = None
        self.assertIsNone(client.title_lease(1))
        request.assert_called_once_with({'op': 'open-title', 'id': 1})

    @patch('client.request')
    @patch('client.Dialog')
    def test_parent_opens_selected_title(self, dialog, request):
        request.side_effect = [{'requires_parent': True, 'provider': 'youtube'}, {'token': 'lease'}]
        dialog.return_value.run.return_value = '001234'
        self.assertEqual(client.title_lease(1), {'token': 'lease'})
        self.assertEqual(request.call_args.args[0],
                         {'op': 'unlock', 'provider': 'youtube', 'id': 1, 'pin': '001234'})

    @patch('client.request', return_value={'token': 'lease'})
    @patch('client.Dialog')
    def test_enabled_playback_needs_no_parent_prompt(self, dialog, request):
        self.assertEqual(client.title_lease(1), {'token': 'lease'})
        dialog.assert_not_called()
