"""Run with Xvfb on Ubuntu; skipped on hosts without DISPLAY."""

import os
import json
import tempfile
from unittest.mock import patch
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


@unittest.skipUnless(os.environ.get('DISPLAY'), 'Requires X11/Xvfb and python3-tk')
class TitleListTests(unittest.TestCase):
    def make_list(self, rows, provider='youtube', **options):
        from client import TitleList
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        (directory / 'catalog.json').write_text(json.dumps(rows))
        with patch('client.CONFIG', directory):
            dialog = TitleList(provider, **options)
        self.addCleanup(dialog.root.destroy)
        self.addCleanup(dialog.pad.close)
        return dialog

    def test_title_text_navigation_scroll_and_selection(self):
        rows = [{'id': i + 1, 'provider': 'youtube', 'name': 'A long readable title ' * 3}
                for i in range(30)]
        dialog = self.make_list(rows)
        self.assertEqual(dialog.buttons[0]['text'], rows[0]['name'])
        for _ in range(29):
            dialog.navigate('down')
        self.assertGreater(dialog.canvas.yview()[0], 0)
        dialog.key(SimpleNamespace(keysym='a', char='a'))
        dialog.select()
        self.assertEqual(dialog.result, 30)

    def test_empty_list_back_cancels(self):
        dialog = self.make_list([])
        dialog.navigate('down')
        dialog.select()
        self.assertIsNone(dialog.result)

    def test_unified_list_shows_and_selects_titles_across_providers(self):
        rows = [{'id': 1, 'provider': 'youtube', 'name': 'Bluey'},
                {'id': 2, 'provider': 'netflix', 'name': 'Daniel Tiger'},
                {'id': 3, 'provider': 'prime', 'name': 'Prime movie'}]
        dialog = self.make_list(rows, provider=None)
        self.assertEqual([button['text'] for button in dialog.buttons[:-1]],
                         ['Bluey', 'Daniel Tiger', 'Prime movie'])
        self.assertEqual(set(dialog.images), {'youtube', 'netflix', 'prime'})
        dialog.navigate('down')
        dialog.select()
        self.assertEqual(dialog.result, 2)


    def test_home_columns_keep_two_to_one_width_and_independent_navigation(self):
        rows = [{'id': i + 1, 'provider': 'youtube', 'name': 'Bluey video'} for i in range(20)]
        rows += [{'id': 'parent-menu', 'icon': 'parent', 'name': 'Parent mode'},
                 {'id': 'restart', 'icon': 'restart', 'name': 'Restart'}]
        dialog = self.make_list(rows, provider=None, back=False, split_at=20)
        dialog.root.update_idletasks()
        left, right = dialog.button_canvases[0], dialog.button_canvases[-1]
        self.assertLess(abs(left.master.winfo_width() - 2 * right.master.winfo_width()), 20)
        dialog.navigate('down')
        dialog.navigate('right')
        self.assertEqual(dialog.index, 20)
        dialog.navigate('down')
        dialog.navigate('left')
        self.assertEqual(dialog.index, 1)
        for _ in range(18):
            dialog.navigate('down')
        self.assertGreater(left.yview()[0], 0)
        self.assertEqual(right.yview()[0], 0)
        dialog.navigate('right')
        self.assertEqual(dialog.index, 21)
        dialog.select()
        self.assertEqual(dialog.result, 'restart')

    def test_empty_titles_leave_controls_usable(self):
        dialog = self.make_list([{'id': 'parent-menu', 'icon': 'parent', 'name': 'Parent mode'}],
                                provider=None, back=False, split_at=0)
        dialog.navigate('left')
        dialog.navigate('down')
        dialog.select()
        self.assertEqual(dialog.result, 'parent-menu')
