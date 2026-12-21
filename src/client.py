#!/usr/bin/python3
"""Unprivileged TV client. Browser lifetime is tied to a controller lease."""

import argparse
import ctypes
import fcntl
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import APP, CONFIG, MEDIA_USER, PROVIDERS, SOCKET


def request(value):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(4)
        connection.connect(str(SOCKET))
        connection.sendall(json.dumps(value, ensure_ascii=False).encode() + b'\n')
        data = b''
        while b'\n' not in data:
            part = connection.recv(524288 - len(data))
            if not part or len(data) + len(part) >= 524288:
                raise RuntimeError('Invalid controller response.')
            data += part
    result = json.loads(data.split(b'\n', 1)[0])
    if not result.get('ok'):
        raise ValueError(result.get('message', 'Operation denied.'))
    return result


class Gamepad:
    """Use SDL's standardized controller mapping only while a Tk dialog is open."""
    def __init__(self, window, navigate, select, back):
        self.window, self.navigate, self.select, self.back = window, navigate, select, back
        self.controller = None
        self.previous = set()
        self.repeat_at = 0
        self.closed = False
        try:
            self.sdl = ctypes.CDLL('libSDL2-2.0.so.0')
            self.sdl.SDL_SetHint.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
            self.sdl.SDL_SetHint(b'SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS', b'1')
            self.sdl.SDL_GameControllerOpen.restype = ctypes.c_void_p
            self.sdl.SDL_GameControllerOpen.argtypes = [ctypes.c_int]
            for name in ('SDL_GameControllerClose', 'SDL_GameControllerGetAttached'):
                getattr(self.sdl, name).argtypes = [ctypes.c_void_p]
            self.sdl.SDL_GameControllerGetButton.argtypes = [ctypes.c_void_p, ctypes.c_int]
            self.sdl.SDL_GameControllerGetAxis.argtypes = [ctypes.c_void_p, ctypes.c_int]
            self.sdl.SDL_GameControllerGetAxis.restype = ctypes.c_int16
            if self.sdl.SDL_InitSubSystem(0x2000) != 0:
                return
            self.window.after(40, self.poll)
        except OSError:
            self.sdl = None

    def poll(self):
        if self.closed:
            return
        self.sdl.SDL_PumpEvents()
        if self.controller and not self.sdl.SDL_GameControllerGetAttached(self.controller):
            self.sdl.SDL_GameControllerClose(self.controller)
            self.controller = None
        if not self.controller:
            for index in range(self.sdl.SDL_NumJoysticks()):
                if self.sdl.SDL_IsGameController(index):
                    self.controller = self.sdl.SDL_GameControllerOpen(index)
                    break
        pressed = set()
        if self.controller:
            for number, name in ((0, 'select'), (1, 'back'), (11, 'up'), (12, 'down'),
                                 (13, 'left'), (14, 'right')):
                if self.sdl.SDL_GameControllerGetButton(self.controller, number):
                    pressed.add(name)
            x = self.sdl.SDL_GameControllerGetAxis(self.controller, 0)
            y = self.sdl.SDL_GameControllerGetAxis(self.controller, 1)
            if abs(x) > 16000:
                pressed.add('left' if x < 0 else 'right')
            if abs(y) > 16000:
                pressed.add('up' if y < 0 else 'down')
        for action in ('select', 'back'):
            if action in pressed - self.previous:
                (self.select if action == 'select' else self.back)()
                if self.closed:
                    return
        for action in ('up', 'down', 'left', 'right'):
            if action in pressed and (action not in self.previous or time.monotonic() >= self.repeat_at):
                self.navigate(action)
                self.repeat_at = time.monotonic() + 0.25
                break
        self.previous = pressed
        self.window.after(40, self.poll)

    def close(self):
        self.closed = True
        if self.controller:
            self.sdl.SDL_GameControllerClose(self.controller)
            self.controller = None
        if self.sdl:
            self.sdl.SDL_QuitSubSystem(0x2000)


class Dialog:
    def __init__(self, message, pin=False, confirm=False):
        import tkinter as tk
        self.tk = tk
        self.root = tk.Tk()
        self.root.title('Family Cinema')
        self.root.configure(bg='#101827')
        self.root.attributes('-fullscreen', True)
        self.pin = pin
        self.value = ''
        self.result = None
        self.index = 0
        self.buttons = []
        frame = tk.Frame(self.root, bg='#101827')
        frame.place(relx=0.5, rely=0.5, anchor='center')
        tk.Label(frame, text=message, wraplength=900, fg='white', bg='#101827',
                 font=('DejaVu Sans', 23), justify='center').pack(pady=18)
        self.display = tk.Label(frame, text='', fg='#93C5FD', bg='#101827', font=('DejaVu Sans', 30))
        self.display.pack(pady=8)
        grid = tk.Frame(frame, bg='#101827')
        grid.pack()
        keys = ['1', '2', '3', '4', '5', '6', '7', '8', '9', 'Clear', '0', 'OK'] if pin else (['Cancel', 'Restart'] if confirm else ['Continue'])
        for index, key in enumerate(keys):
            button = tk.Button(grid, text=key, font=('DejaVu Sans', 24), width=7, height=2,
                               command=lambda k=key: self.activate(k), takefocus=False,
                               relief='flat', borderwidth=4)
            button.grid(row=index // 3, column=index % 3, padx=8, pady=8)
            self.buttons.append(button)
        tk.Label(frame, text='Arrows / D-pad: move   •   Enter / A: select   •   Esc / B: back',
                 fg='#CBD5E1', bg='#101827', font=('DejaVu Sans', 15)).pack(pady=20)
        self.root.bind('<Key>', self.key)
        self.root.protocol('WM_DELETE_WINDOW', self.cancel)
        self.pad = Gamepad(self.root, self.navigate, self.select, self.cancel)
        self.highlight()
        self.root.after(100, self.root.focus_force)

    def highlight(self):
        for index, button in enumerate(self.buttons):
            button.configure(bg='#60A5FA' if index == self.index else '#273449',
                             fg='#101827' if index == self.index else 'white')
        self.display.configure(text='●' * len(self.value))

    def navigate(self, direction):
        delta = {'left': -1, 'right': 1, 'up': -3, 'down': 3}[direction]
        self.index = (self.index + delta) % len(self.buttons)
        self.highlight()

    def select(self):
        self.activate(self.buttons[self.index]['text'])

    def activate(self, key):
        if key == 'Cancel':
            self.cancel()
        elif key in ('OK', 'Continue', 'Restart'):
            self.result = self.value if self.pin else True
            self.finish()
        elif key == 'Clear':
            self.value = self.value[:-1]
        elif len(self.value) < 8:
            self.value += key
        if self.root.winfo_exists():
            self.highlight()

    def key(self, event):
        if event.keysym in ('Left', 'Right', 'Up', 'Down'):
            self.navigate(event.keysym.lower())
        elif event.keysym in ('Return', 'KP_Enter'):
            self.select()
        elif event.keysym == 'Escape':
            self.cancel()
        elif self.pin and event.char in '0123456789' and len(event.char) == 1:
            self.activate(event.char)
        elif self.pin and event.keysym in ('BackSpace', 'Delete'):
            self.activate('Clear')
        return 'break'

    def cancel(self):
        self.result = None
        self.finish()

    def finish(self):
        self.pad.close()
        self.root.quit()
        self.root.withdraw()

    def run(self):
        self.root.mainloop()
        self.root.destroy()
        return self.result


class TitleList(Dialog):
    """Scrollable catalogue with an image and a permanently visible title per row."""
    def __init__(self, provider=None, rows=None, heading=None,
                 message='Select an approved title to watch', back=True, split_at=None):
        import tkinter as tk
        self.tk = tk
        self.root = tk.Tk()
        self.root.title('Family Cinema')
        self.root.configure(bg='#101827')
        self.root.geometry(f'{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}+0+0')
        self.root.attributes('-fullscreen', True)
        self.result = None
        self.pin = False
        self.index = 0
        self.buttons = []
        self.rows = rows if rows is not None else [
            row for row in json.loads((CONFIG / 'catalog.json').read_text())
            if provider is None or row['provider'] == provider]
        tk.Label(self.root, text=heading or (PROVIDERS[provider][0] if provider else 'Family Cinema'), fg='white', bg='#101827',
                 font=('DejaVu Sans', 30)).pack(pady=16)
        tk.Label(self.root, text=message,
                 fg='#CBD5E1', bg='#101827', font=('DejaVu Sans', 18)).pack()
        tk.Label(self.root, text='↑ / ↓ or D-pad: move   •   Enter / A: select   •   Esc / B: back',
                 fg='#CBD5E1', bg='#101827', font=('DejaVu Sans', 16)).pack(side='bottom', pady=16)
        container = tk.Frame(self.root, bg='#101827')
        container.pack(fill='both', expand=True, padx=40, pady=16)
        self.columns = [[], []] if split_at is not None else [[]]
        self.column_positions = [0] * len(self.columns)
        self.button_canvases = []
        frames, canvases = [], []
        container.rowconfigure(0, weight=1)
        for column in range(len(self.columns)):
            container.columnconfigure(column, weight=2 if column == 0 else 1, uniform='lists')
            panel = tk.Frame(container, bg='#101827')
            panel.pack_propagate(False)
            panel.grid(row=0, column=column, sticky='nsew', padx=(0, 16) if column == 0 and split_at is not None else 0)
            if split_at is not None:
                tk.Label(panel, text='Titles' if column == 0 else 'Controls', anchor='w',
                         fg='#CBD5E1', bg='#101827', font=('DejaVu Sans', 20)).pack(fill='x', pady=(0, 8))
            canvas = tk.Canvas(panel, bg='#101827', highlightthickness=0, width=1)
            scrollbar = tk.Scrollbar(panel, command=canvas.yview)
            scrollbar.pack(side='right', fill='y')
            canvas.pack(side='left', fill='both', expand=True)
            canvas.configure(yscrollcommand=scrollbar.set)
            frame = tk.Frame(canvas, bg='#101827')
            window = canvas.create_window((0, 0), window=frame, anchor='nw')
            frame.bind('<Configure>', lambda event, c=canvas: c.configure(scrollregion=c.bbox('all')))
            canvas.bind('<Configure>', lambda event, c=canvas, w=window: c.itemconfigure(w, width=event.width))
            frames.append(frame)
            canvases.append(canvas)
        self.canvas = canvases[0]
        self.images = {}
        for index, row in enumerate(self.rows):
            column = 1 if split_at is not None and index >= split_at else 0
            frame = frames[column]
            self.columns[column].append(index)
            self.button_canvases.append(canvases[column])
            icon = row.get('icon', row.get('provider', provider)) or 'back'
            if icon not in self.images:
                try:
                    self.images[icon] = tk.PhotoImage(file=str(APP / 'icons' / (icon + '.png'))).subsample(4)
                except tk.TclError:
                    self.images[icon] = None
            button = tk.Button(frame, text=row['name'], image=self.images[icon], compound='left',
                               anchor='w', justify='left', padx=16, pady=12,
                               font=('DejaVu Sans', 24), relief='flat', takefocus=False,
                               command=lambda i=index: self.choose(i))
            button.pack(fill='x', pady=6)
            button.bind('<Configure>', lambda event, b=button: b.configure(wraplength=max(100, event.width - 140)))
            self.buttons.append(button)
        if not self.rows or split_at == 0:
            tk.Label(frames[0], text='No approved titles yet', fg='white', bg='#101827',
                     font=('DejaVu Sans', 24)).pack(pady=30)
        if back:
            self.columns[-1].append(len(self.buttons))
            self.button_canvases.append(canvases[-1])
            button = tk.Button(frames[-1], text='Back', font=('DejaVu Sans', 24),
                               command=self.cancel, takefocus=False, relief='flat', pady=12)
            button.pack(fill='x', pady=6)
            self.buttons.append(button)
        self.root.bind('<Key>', self.key)
        self.root.protocol('WM_DELETE_WINDOW', self.cancel)
        self.pad = Gamepad(self.root, self.navigate, self.select, self.cancel)
        self.highlight()
        self.root.after(100, self.root.focus_force)

    def highlight(self):
        for index, button in enumerate(self.buttons):
            button.configure(bg='#60A5FA' if index == self.index else '#273449',
                             fg='#101827' if index == self.index else 'white')
        self.root.update_idletasks()
        button = self.buttons[self.index]
        top, bottom = button.winfo_y(), button.winfo_y() + button.winfo_height()
        canvas = self.button_canvases[self.index]
        visible_top = canvas.canvasy(0)
        height = canvas.winfo_height()
        total = max(1, canvas.bbox('all')[3])
        if top < visible_top:
            canvas.yview_moveto(top / total)
        elif bottom > visible_top + height:
            canvas.yview_moveto(max(0, bottom - height) / total)

    def navigate(self, direction):
        column = next(i for i, indices in enumerate(self.columns) if self.index in indices)
        indices = self.columns[column]
        position = indices.index(self.index)
        self.column_positions[column] = position
        if len(self.columns) > 1 and direction in ('left', 'right'):
            target = 0 if direction == 'left' else 1
            if self.columns[target]:
                self.index = self.columns[target][min(self.column_positions[target], len(self.columns[target]) - 1)]
        else:
            self.index = indices[(position + (-1 if direction in ('up', 'left') else 1)) % len(indices)]
        self.highlight()

    def choose(self, index):
        self.result = self.rows[index]['id']
        self.finish()

    def select(self):
        if self.index == len(self.rows):
            self.cancel()
        else:
            self.choose(self.index)


def title_lease(title_id):
    result = request({'op': 'play', 'id': title_id})
    if 'videos' in result:
        video_id = TitleList('youtube', rows=result['videos'], heading=result['name'],
                             message=result['coverage']).run()
        if video_id is None:
            return None
        return request({'op': 'play', 'id': title_id, 'video_id': video_id})
    if 'episodes' in result:
        episode_id = TitleList('netflix', rows=result['episodes'], heading=result['name'],
                               message=result['coverage']).run()
        if episode_id is None:
            return None
        return request({'op': 'play', 'id': title_id, 'episode_id': episode_id})
    return result


def home_rows():
    titles = json.loads((CONFIG / 'catalog.json').read_text())
    return titles + [
        {'id': 'parent-menu', 'name': 'Parent mode', 'icon': 'parent'},
        {'id': 'switch-user', 'name': 'Main account (F9)', 'icon': 'user'},
        {'id': 'refresh', 'name': 'Refresh titles', 'icon': 'refresh'},
        {'id': 'restart', 'name': 'Restart (F12)', 'icon': 'restart'},
    ]


def parent_menu():
    rows = [{'id': key, 'name': label, 'provider': key} for key, (label, _) in PROVIDERS.items()]
    rows += [
        {'id': 'configuration', 'name': 'Configuration', 'icon': 'parent'},
        {'id': 'setup', 'name': 'G10S remote help', 'icon': 'parent'},
        {'id': 'gamepad', 'name': 'Gamepad setup', 'icon': 'parent'},
    ]
    target = TitleList(rows=rows, heading='Parent mode', message='Enter your PIN to continue').run()
    if target is not None:
        main(['parent', target])


def home():
    while True:
        rows = home_rows()
        selected = TitleList(rows=rows, heading='Family Cinema', back=False,
                             split_at=sum(type(row['id']) is int for row in rows),
                             message='↑ / ↓: move   •   ← / →: switch between titles and controls').run()
        try:
            if type(selected) is int:
                main(['play', str(selected)])
            elif selected == 'parent-menu':
                parent_menu()
            elif selected in ('switch-user', 'refresh', 'restart'):
                main([selected])
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            Dialog(str(error)).run()


def browser(lease, setup=False):
    profile = Path.home() / '.config/family-cinema/chrome'
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    process = None
    try:
        request({'op': 'heartbeat', 'token': lease['token']})
        command = ['/usr/bin/google-chrome-stable', f'--user-data-dir={profile}',
                   '--no-first-run', '--no-default-browser-check', '--disable-session-crashed-bubble',
                   '--password-store=basic', '--ozone-platform=x11']
        command += ['--start-maximized'] if setup else ['--kiosk']
        process = subprocess.Popen(command + [lease['url']], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL,
                                   env={**os.environ, 'FAMILY_CINEMA_TOKEN': lease['token']})
        while process.poll() is None:
            time.sleep(0.5)
            request({'op': 'heartbeat', 'token': lease['token']})
    finally:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        try:
            request({'op': 'lock', 'token': lease['token']})
        except (OSError, ValueError, RuntimeError):
            # Service's stop hook and heartbeat expiry also terminate this account's browser.
            pass


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('home', 'play', 'browse', 'parent', 'lock', 'refresh', 'switch-user', 'restart', 'empty'))
    parser.add_argument('target', nargs='?')
    args = parser.parse_args(argv)
    import pwd
    if pwd.getpwuid(os.getuid()).pw_name != MEDIA_USER:
        parser.error('Run the TV client inside the family-media graphical session.')
    if args.action == 'home':
        home()
        return
    if args.action == 'lock':
        request({'op': 'lock'})
        return
    if args.action == 'switch-user':
        request({'op': 'lock'})
        try:
            subprocess.run(['/usr/bin/gdmflexiserver'], check=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('Could not open the Ubuntu login screen. Press Ctrl+Alt+F3 and sign in with your Ubuntu account.') from exc
        return
    if args.action == 'restart':
        if Dialog('Restart this PC? Save work in other accounts first.', confirm=True).run() is not True:
            return
        request({'op': 'lock'})
        try:
            subprocess.run(['/usr/bin/busctl', '--system', 'call',
                            'org.freedesktop.login1', '/org/freedesktop/login1',
                            'org.freedesktop.login1.Manager', 'Reboot', 'b', 'false'],
                           check=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('Restart was refused or is blocked by another application. Use Main account to restart from Ubuntu.') from exc
        return
    if args.action == 'refresh':
        request({'op': 'lock'})
        subprocess.run(['/usr/bin/pkill', '-TERM', '-u', str(os.getuid()), '-x', 'flex-launcher'], check=False)
        return
    if args.action == 'empty':
        Dialog('No approved titles yet. An administrator can add them with the family-cinema command.').run()
        return
    if args.action == 'browse':
        if args.target not in PROVIDERS:
            raise ValueError('Unknown provider.')
        title_id = TitleList(args.target).run()
        if title_id is None:
            return
    else:
        title_id = int(args.target) if args.action == 'play' else None
    runtime = Path('/run/user') / str(os.getuid())
    with (runtime / 'family-cinema-playback.lock').open('w') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if args.action == 'parent':
            pin = Dialog('Enter the parent PIN', pin=True).run()
            if pin is None:
                return
            lease = request({'op': 'unlock', 'provider': args.target, 'pin': pin})
            pin = None
        else:
            lease = title_lease(title_id)
            if lease is None:
                return
        browser(lease, setup=args.target in ('setup', 'gamepad'))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error)
        if isinstance(error, (OSError, subprocess.SubprocessError)):
            message = 'The media controller or session is unavailable. Use Ctrl+Alt+F3 to sign in as an administrator.'
        try:
            Dialog(message).run()
        except Exception:
            print(message, file=sys.stderr)
        sys.exit(1)
