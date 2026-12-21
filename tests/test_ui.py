"""Run with Xvfb on Ubuntu; skipped on hosts without DISPLAY."""

import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))


@unittest.skipUnless(os.environ.get('DISPLAY'), 'Requires X11/Xvfb and python3-tk')
class DialogTests(unittest.TestCase):
    def test_pin_keyboard_navigation_and_masking(self):
        from client import Dialog
        dialog = Dialog('Test PIN', pin=True)
        self.addCleanup(dialog.root.destroy)
        self.addCleanup(dialog.pad.close)
        for char in '001234':
            dialog.key(SimpleNamespace(keysym=char, char=char))
        self.assertEqual(dialog.value, '001234')
        self.assertEqual(dialog.display['text'], '●' * 6)
        dialog.navigate('left')  # wrap from 1 to OK
        dialog.select()
        self.assertEqual(dialog.result, '001234')

    def test_back_cancels(self):
        from client import Dialog
        dialog = Dialog('Test PIN', pin=True)
        self.addCleanup(dialog.root.destroy)
        self.addCleanup(dialog.pad.close)
        dialog.activate('1')
        dialog.key(SimpleNamespace(keysym='Escape', char=''))
        self.assertIsNone(dialog.result)

    def test_restart_confirmation_defaults_to_cancel(self):
        from client import Dialog
        dialog = Dialog('Restart?', confirm=True)
        self.addCleanup(dialog.root.destroy)
        self.addCleanup(dialog.pad.close)
        self.assertEqual(dialog.buttons[dialog.index]['text'], 'Cancel')
        dialog.select()
        self.assertIsNone(dialog.result)

    def test_restart_confirmation_accepts_explicit_selection(self):
        from client import Dialog
        dialog = Dialog('Restart?', confirm=True)
        self.addCleanup(dialog.root.destroy)
        self.addCleanup(dialog.pad.close)
        dialog.navigate('right')
        dialog.select()
        self.assertIs(dialog.result, True)
