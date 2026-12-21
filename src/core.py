#!/usr/bin/python3
"""Root controller and administrative CLI. No network listener."""

import argparse
import fcntl
import getpass
import json
import os
from pathlib import Path
import pwd
import secrets
import signal
import socket
import struct
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (CONFIG, HEARTBEAT_SECONDS, MEDIA_USER, PARENT_DOMAINS,
                    PARENT_SECONDS, PROVIDERS, REMAPAD_ID, REMAPAD_OPTIONS,
                    SOCKET, Store, canonical_url, export_catalog, navigation_config, netflix_title,
                    pin_valid, title_name, url_filter, write_policy, youtube_channel)


def kill_browser():
    """Stop only this dedicated account's Chrome processes, including hung playback."""
    try:
        uid = pwd.getpwnam(MEDIA_USER).pw_uid
    except KeyError:
        return  # An interrupted install may not have reached account creation.
    for name in ('chrome', 'chrome_crashpad'):
        result = subprocess.run(['/usr/bin/pkill', '-KILL', '-u', str(uid), '-x', name],
                                check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode not in (0, 1):
            raise RuntimeError('Could not terminate the media browser.')


def emergency_lock():
    # Independent of the catalog: still works when SQLite is missing or corrupt.
    try:
        kill_browser()
    finally:
        write_policy()


class Controller:
    def __init__(self, store, policy=write_policy, stop_browser=kill_browser, clock=time.monotonic):
        self.store, self.policy, self.stop_browser, self.clock = store, policy, stop_browser, clock
        self.token = None
        self.parent = False
        self.deadline = 0
        self.heartbeat_deadline = 0
        self.lock()

    def lock(self):
        self.token, self.parent = None, False
        self.deadline = self.heartbeat_deadline = 0
        try:
            self.stop_browser()
        finally:
            self.policy()

    def expire(self):
        if self.token and (self.clock() >= self.deadline or self.clock() >= self.heartbeat_deadline):
            self.lock()

    def grant(self, url, allow, parent):
        self.lock()
        try:
            self.policy(allow)
        except Exception:
            self.lock()
            raise
        self.token = secrets.token_hex(24)
        self.parent = parent
        self.deadline = self.clock() + (PARENT_SECONDS if parent else 6 * 60 * 60)
        self.heartbeat_deadline = self.clock() + HEARTBEAT_SECONDS
        return {'ok': True, 'token': self.token, 'url': url, 'parent': parent,
                'seconds': int(self.deadline - self.clock())}

    def dispatch(self, request):
        self.expire()
        if not isinstance(request, dict):
            raise ValueError('Expected a JSON object.')
        op = request.get('op')
        if op == 'status':
            return {'ok': True, 'active': self.token is not None, 'parent': self.parent,
                    'seconds': max(0, int(self.deadline - self.clock()))}
        if op == 'heartbeat':
            token = request.get('token')
            if not self.token or not isinstance(token, str) or not secrets.compare_digest(token, self.token):
                return {'ok': False, 'message': 'Session ended.'}
            self.heartbeat_deadline = self.clock() + HEARTBEAT_SECONDS
            return {'ok': True, 'parent': self.parent}
        if op == 'lock':
            # A late finalizer must not close a newer playback session.
            token = request.get('token')
            if token is not None and token != self.token:
                return {'ok': True}
            self.lock()
            return {'ok': True}
        if op in ('catalog-list', 'catalog-add', 'catalog-remove', 'catalog-rename'):
            token = request.get('token')
            if (not self.parent or not self.token or not isinstance(token, str)
                    or not secrets.compare_digest(token, self.token)):
                return {'ok': False, 'message': 'Enter Parent mode with your PIN first.'}
            if op == 'catalog-list':
                return {'ok': True, 'titles': self.store.titles()}
            if op == 'catalog-add':
                if not isinstance(request.get('name'), str):
                    raise ValueError('Enter a title name.')
                self.store.add(request.get('provider'), request['name'], request.get('url'))
            else:
                title_id = request.get('id')
                if type(title_id) is not int:
                    raise ValueError('Expected a numeric title ID.')
                if op == 'catalog-remove':
                    self.store.remove(title_id)
                else:
                    if not isinstance(request.get('name'), str):
                        raise ValueError('Enter a title name.')
                    name = title_name(request['name'])
                    with self.store.connect() as db:
                        if not db.execute('UPDATE titles SET name=? WHERE id=?', (name, title_id)).rowcount:
                            raise ValueError('Title not found.')
            export_catalog(self.store)
            return {'ok': True}
        if op == 'unlock':
            provider = request.get('provider')
            if provider not in (*PROVIDERS, 'setup', 'gamepad', 'configuration'):
                raise ValueError('Unknown provider.')
            valid, message = self.store.verify_pin(request.get('pin'))
            if not valid:
                return {'ok': False, 'message': message}
            if provider in ('setup', 'configuration'):
                navigation = navigation_config()
                if not navigation:
                    raise ValueError('Remote extension is missing. Re-run the installer.')
                url = f'chrome-extension://{navigation["id"]}'
                page = '/configuration.html' if provider == 'configuration' else '/help.html'
                return self.grant(url + page, [url, 'chrome://policy'], True)
            if provider == 'gamepad':
                return self.grant(REMAPAD_OPTIONS,
                                  [f'chrome-extension://{REMAPAD_ID}', 'chrome://policy'], True)
            url = PROVIDERS[provider][1]
            if 'id' in request:
                title = next((t for t in self.store.titles()
                              if type(request['id']) is int and t['id'] == request['id']
                              and t['provider'] == provider), None)
                if title is None:
                    raise ValueError('Title not found. Refresh the launcher.')
                url = canonical_url(provider, title['url'])
            navigation = navigation_config()
            allow = list(PARENT_DOMAINS[provider])
            if navigation:
                allow.append(f'chrome-extension://{navigation["id"]}')
            return self.grant(url, allow, True)
        if op in ('play', 'open-title'):
            title_id = request.get('id')
            if type(title_id) is not int:
                raise ValueError('Expected a numeric title ID.')
            title = next((t for t in self.store.titles() if t['id'] == title_id), None)
            if title is None:
                raise ValueError('Title not found. Refresh the launcher.')
            url = canonical_url(title['provider'], title['url'])
            channel = youtube_channel(url) if title['provider'] == 'youtube' else None
            if channel:
                if 'video_id' not in request:
                    return {'ok': True, 'name': title['name'], 'videos': channel['videos'],
                            'coverage': channel['coverage']}
                video_id = request['video_id']
                if not isinstance(video_id, str) or not any(v['id'] == video_id for v in channel['videos']):
                    raise ValueError('That video does not belong to this approved channel list.')
                url = canonical_url('youtube', f'https://www.youtube.com/watch?v={video_id}')
                return self.grant(url, [url_filter(url), 'https://.consent.youtube.com/'], False)
            if 'video_id' in request:
                raise ValueError('This title has no approved video list.')
            metadata = netflix_title(url) if title['provider'] == 'netflix' else None
            if metadata and metadata['kind'] == 'series':
                episodes = metadata['episodes']
                if 'episode_id' not in request:
                    return {'ok': True, 'name': title['name'], 'episodes': episodes,
                            'coverage': metadata['coverage']}
                episode_id = request['episode_id']
                if type(episode_id) is not int or not any(e['id'] == episode_id for e in episodes):
                    raise ValueError('That episode does not belong to this approved series list.')
                url = canonical_url('netflix', f'https://www.netflix.com/watch/{episode_id}')
                # Permit next-episode navigation only among the verified episodes of this show.
                allow = [url_filter(canonical_url('netflix', f'https://www.netflix.com/watch/{e["id"]}'))
                         for e in episodes]
                return self.grant(url, allow, False)
            if 'episode_id' in request:
                raise ValueError('This title has no approved episode list.')
            if metadata:
                url = metadata['url']
            allow = [url_filter(url)]
            if title['provider'] == 'youtube':
                allow.append('https://.consent.youtube.com/')
            return self.grant(url, allow, False)
        raise ValueError('Unknown operation.')


def read_request(connection):
    connection.settimeout(1)
    data = b''
    while b'\n' not in data:
        piece = connection.recv(1025 - len(data))
        if not piece:
            raise ValueError('Incomplete request.')
        data += piece
        if len(data) > 1024:
            raise ValueError('Request too large.')
    line, tail = data.split(b'\n', 1)
    if tail:
        raise ValueError('Only one request per connection is supported.')
    return json.loads(line)


def serve():
    account = pwd.getpwnam(MEDIA_USER)
    controller = Controller(Store())
    running = True

    def stop(_signum, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    SOCKET.unlink(missing_ok=True)
    try:
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(SOCKET))
            os.chown(SOCKET, 0, account.pw_gid)
            os.chmod(SOCKET, 0o660)
            server.listen(8)
            server.settimeout(0.5)
            while running:
                controller.expire()
                try:
                    connection, _ = server.accept()
                except socket.timeout:
                    continue
                with connection:
                    credentials = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                    _, uid, _ = struct.unpack('3i', credentials)
                    if uid not in (0, account.pw_uid):
                        continue
                    try:
                        response = controller.dispatch(read_request(connection))
                    except (ValueError, UnicodeError, socket.timeout) as exc:
                        response = {'ok': False, 'message': str(exc)}
                    # Unexpected storage/policy errors terminate the service, invoking ExecStopPost.
                    try:
                        connection.sendall(json.dumps(response).encode() + b'\n')
                    except (BrokenPipeError, ConnectionResetError, socket.timeout):
                        pass
    finally:
        try:
            controller.lock()
        finally:
            SOCKET.unlink(missing_ok=True)


def prompt_pin():
    if not sys.stdin.isatty():
        raise ValueError('Set the PIN in an interactive administrator terminal.')
    pin = getpass.getpass('New parent PIN (6–8 digits): ')
    if not pin_valid(pin):
        raise ValueError('PIN must be 6–8 ASCII digits.')
    if pin != getpass.getpass('Repeat parent PIN: '):
        raise ValueError('PINs do not match.')
    return pin


def main(argv=None):
    parser = argparse.ArgumentParser(description='Family Cinema administrator commands (run with sudo).')
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('serve', 'emergency-lock', 'force-lock', 'list', 'pin', 'refresh', 'status'):
        sub.add_parser(command)
    add = sub.add_parser('add')
    add.add_argument('provider', choices=PROVIDERS)
    add.add_argument('name')
    add.add_argument('url')
    remove = sub.add_parser('remove')
    remove.add_argument('id', type=int)
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        parser.error('Run this command with sudo.')
    if args.command == 'serve':
        serve()
        return
    if args.command == 'emergency-lock':
        emergency_lock()
        return
    store = Store()
    if args.command == 'list':
        print(json.dumps(store.titles(), indent=2))
        return
    if args.command == 'status':
        print(json.dumps({key: {'approved_playback': True}
                          for key in PROVIDERS}, indent=2))
        subprocess.run(['/usr/bin/systemctl', '--no-pager', 'status', 'family-cinema.service'], check=False)
        return
    pin = prompt_pin() if args.command == 'pin' else None
    with open('/run/lock/family-cinema-admin.lock', 'a', encoding='utf-8') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        active = subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', 'family-cinema.service'],
                                check=False).returncode == 0
        subprocess.run(['/usr/bin/systemctl', 'stop', 'family-cinema.service'], check=True)
        emergency_lock()
        try:
            if args.command == 'add':
                print('Added title', store.add(args.provider, args.name, args.url))
            elif args.command == 'remove':
                store.remove(args.id)
            elif args.command == 'pin':
                store.set_pin(pin)
            export_catalog(store)
        finally:
            if active:
                subprocess.run(['/usr/bin/systemctl', 'start', 'family-cinema.service'], check=True)
    print('Restricted policy restored. Select Refresh titles on the TV after catalog changes.')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Do not log request data, credentials, or PIN hashes.
        print(f'Family Cinema: {error}', file=sys.stderr)
        sys.exit(1)
