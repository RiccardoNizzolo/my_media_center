#!/usr/bin/python3
"""Ubuntu 24.04 installer; dry-run works without privileges on other platforms."""

import argparse
import base64
import configparser
import fcntl
import grp
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import secrets
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (APP, CONFIG, DATABASE, MEDIA_USER, POLICY, PRIVATE, Store,
                    atomic_write, export_catalog, write_policy)
from core import emergency_lock, prompt_pin
from client import request
from icons import create_icons
from extension_package import package_extension

SOURCE = Path(__file__).resolve().parent.parent
STATE = PRIVATE / 'install-state.json'
GDM = Path('/etc/gdm3/custom.conf')
ACCOUNTS = Path('/var/lib/AccountsService/users/family-media')
SERVICE = Path('/etc/systemd/system/family-cinema.service')
SESSION = Path('/usr/share/xsessions/family-cinema.desktop')
WRAPPER = Path('/usr/local/bin/family-cinema')
NATIVE_HOST = Path('/etc/opt/chrome/native-messaging-hosts/family_cinema.json')
RESTART_POLICY = Path('/etc/polkit-1/rules.d/50-family-cinema-restart.rules')
FLEX_URL = 'https://github.com/complexlogic/flex-launcher/releases/download/v2.2/flex-launcher_2.2_amd64.deb'
# Observed from the upstream v2.2 amd64 release asset on 2026-12-20.
FLEX_SHA256 = '7cc43838b246bf1fda9f25c39e755794e5f29e2d61dd658710f66114a80f74b5'
CHROME_URL = 'https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb'
PACKAGES = ['ca-certificates', 'curl', 'openbox', 'x11-xserver-utils', 'python3-tk',
            'python3-pil', 'fonts-dejavu-core', 'libsdl2-2.0-0', 'procps', 'openssl']
FORBIDDEN_GROUPS = {'sudo', 'docker', 'lxd', 'disk', 'libvirt', 'root', 'adm', 'input'}


def run(argv, **kwargs):
    return subprocess.run(argv, check=True, **kwargs)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_path(path):
    """All existing ancestors of installer-owned paths must be root-controlled."""
    path = Path(path)
    for candidate in (path, *path.parents):
        if candidate.is_symlink():
            raise ValueError(f'Refusing symlink: {candidate}')
        if candidate.exists():
            info = candidate.stat()
            # AccountsService can ship with a root:root 0775 parent directory.
            # Accept that specific system directory without changing its mode;
            # installer files and all other ancestors retain the strict check.
            accounts_parent = (
                candidate == Path('/var/lib/AccountsService')
                and info.st_uid == info.st_gid == 0
                and stat.S_ISDIR(info.st_mode)
                and stat.S_IMODE(info.st_mode) == 0o775
            )
            if info.st_uid != 0 or (info.st_mode & 0o022 and not accounts_parent):
                raise ValueError(f'Path is not root-owned and protected: {candidate}')


def gdm_configuration(original, autologin):
    if not autologin:
        return original
    config = configparser.ConfigParser(interpolation=None, strict=True)
    config.optionxform = str
    config.read_string(original.decode())
    if not config.has_section('daemon'):
        config.add_section('daemon')
    config['daemon']['AutomaticLoginEnable'] = 'true'
    config['daemon']['AutomaticLogin'] = MEDIA_USER
    config['daemon']['TimedLoginEnable'] = 'false'
    # The .desktop session is X11; preserve the administrator's Wayland setting.
    output = io.StringIO()
    config.write(output, space_around_delimiters=False)
    return output.getvalue().encode()


def accounts_configuration(original):
    config = configparser.ConfigParser(interpolation=None)
    config.optionxform = str
    config.read_string(original.decode())
    if not config.has_section('User'):
        config.add_section('User')
    config['User'].update(Session='family-cinema', XSession='family-cinema', SystemAccount='false')
    output = io.StringIO()
    config.write(output, space_around_delimiters=False)
    return output.getvalue().encode()


class InstallationState:
    """Persist original bytes before replacing any integration file."""
    def __init__(self, path=STATE):
        self.path = Path(path)
        self.value = json.loads(self.path.read_text()) if self.path.exists() else {
            'version': 1, 'files': {}, 'account_created': False, 'complete': False,
        }
        if self.value.get('version') != 1:
            raise ValueError('Unknown installation state version.')

    def save(self):
        atomic_write(self.path, json.dumps(self.value, indent=2) + '\n', 0o600)

    def capture(self, path):
        path = Path(path)
        key = str(path)
        if key not in self.value['files']:
            exists = path.exists()
            content = path.read_bytes() if exists else None
            self.value['files'][key] = {
                'original': base64.b64encode(content).decode() if exists else None,
                'mode': stat.S_IMODE(path.stat().st_mode) if exists else 0o644,
                'installed_hash': digest(content) if exists else None,
            }
            self.save()

    def original(self, path):
        record = self.value['files'][str(path)]
        return base64.b64decode(record['original']) if record['original'] is not None else None

    def verify(self, path):
        path = Path(path)
        if str(path) not in self.value['files']:
            return
        record = self.value['files'][str(path)]
        original = self.original(path)
        current = digest(path.read_bytes()) if path.exists() else None
        permitted = {record['installed_hash'], digest(original) if original is not None else None}
        if current not in permitted:
            # AccountsService updates unrelated user metadata after login. Preserve it,
            # while still detecting changes to the session selection we manage.
            if path == ACCOUNTS and path.is_file():
                config = configparser.ConfigParser(interpolation=None)
                config.read_string(path.read_text())
                if config.has_section('User') and all(config['User'].get(k) == v for k, v in
                        {'Session': 'family-cinema', 'XSession': 'family-cinema', 'SystemAccount': 'false'}.items()):
                    return
            raise ValueError(f'{path} changed outside the installer. Preserve your edits and reconcile it '
                             f'with the original in {self.path} before retrying.')

    def write(self, path, data, mode=0o644):
        path = Path(path)
        self.capture(path)
        self.verify(path)
        data = data.encode() if isinstance(data, str) else data
        # Record the intended hash before replacement so interrupted writes can be resumed.
        self.value['files'][str(path)]['installed_hash'] = digest(data)
        self.save()
        atomic_write(path, data, mode)

    def restore(self, path):
        path = Path(path)
        self.verify(path)
        record = self.value['files'][str(path)]
        original = self.original(path)
        if original is None:
            path.unlink(missing_ok=True)
        else:
            atomic_write(path, original, record['mode'])


def preflight(rollback=False):
    if os.geteuid() != 0:
        raise ValueError('Run with sudo, or use --dry-run to inspect the proposed installation.')
    if sys.platform != 'linux':
        raise ValueError('Installation requires Ubuntu 24.04 LTS Desktop amd64.')
    release = dict(line.split('=', 1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line)
    if release.get('ID', '').strip('"') != 'ubuntu' or release.get('VERSION_ID', '').strip('"') != '24.04':
        raise ValueError('Only Ubuntu 24.04 LTS is supported.')
    arch = run(['/usr/bin/dpkg', '--print-architecture'], capture_output=True, text=True).stdout.strip()
    if arch != 'amd64':
        raise ValueError('Only amd64 is supported.')
    if not Path('/run/systemd/system').is_dir():
        raise ValueError('A booted Ubuntu desktop with systemd is required; containers are not supported.')
    for path in (APP, CONFIG, POLICY, SERVICE, SESSION, WRAPPER, GDM, ACCOUNTS, RESTART_POLICY, NATIVE_HOST):
        safe_path(path)
    if CONFIG.exists():
        for path in CONFIG.rglob('*'):
            safe_path(path)
    if APP.exists():
        for path in APP.rglob('*'):
            safe_path(path)
    if rollback:
        if not STATE.exists():
            raise ValueError('No Family Cinema installation state found.')
        return
    if not sys.stdin.isatty():
        raise ValueError('Use an interactive administrator terminal for installation and PIN setup.')
    admin = os.environ.get('SUDO_USER')
    if not admin or admin in ('root', MEDIA_USER):
        raise ValueError('Run sudo from an existing password-protected Ubuntu administrator account.')
    account = pwd.getpwnam(admin)
    groups = run(['/usr/bin/id', '-nG', admin], capture_output=True, text=True).stdout.split()
    password_status = run(['/usr/bin/passwd', '-S', admin], capture_output=True, text=True).stdout.split()
    if account.pw_uid == 0 or 'sudo' not in groups or len(password_status) < 2 or password_status[1] != 'P':
        raise ValueError('The invoking account must have a password and belong to sudo.')
    manager = Path('/etc/X11/default-display-manager')
    if not manager.exists() or Path(manager.read_text().strip()).name != 'gdm3' or not GDM.is_file():
        raise ValueError('GDM3 must already be the selected display manager.')
    if not STATE.exists():
        for path in (APP, CONFIG, POLICY, SERVICE, SESSION, WRAPPER, ACCOUNTS, RESTART_POLICY, NATIVE_HOST, Path('/home/family-media')):
            if path.exists() or path.is_symlink():
                raise ValueError(f'Existing unowned Family Cinema path: {path}')
        try:
            pwd.getpwnam(MEDIA_USER)
        except KeyError:
            pass
        else:
            raise ValueError('The family-media account already exists and is not installer-owned.')
        try:
            grp.getgrnam(MEDIA_USER)
        except KeyError:
            pass
        else:
            raise ValueError('The family-media group already exists and is not installer-owned.')
    for directory in (POLICY.parent, POLICY.parent.parent / 'recommended'):
        if directory.exists():
            for path in directory.glob('*.json'):
                if path != POLICY or not STATE.exists():
                    raise ValueError(f'Existing Chrome policy conflicts with this installer: {path}')
    if STATE.exists():
        state = InstallationState()
        for path in (RESTART_POLICY, NATIVE_HOST):
            if path.exists() and str(path) not in state.value['files']:
                raise ValueError(f'Existing unowned Family Cinema path: {path}')
        for path in state.value['files']:
            state.verify(path)


def validate_package(path, name, version=None):
    for field, expected in (('Package', name), ('Architecture', 'amd64'), ('Version', version)):
        if expected is not None:
            actual = run(['/usr/bin/dpkg-deb', '--field', str(path), field], capture_output=True, text=True).stdout.strip()
            if actual != expected:
                raise ValueError(f'Unexpected {field} in downloaded {name} package.')


def download(url, path, sha256=None):
    run(['/usr/bin/curl', '--fail', '--location', '--silent', '--show-error',
         '--proto', '=https', '--proto-redir', '=https', '--tlsv1.2',
         '--connect-timeout', '20', '--max-time', '600', '--retry', '3',
         '--output', str(path), url])
    if sha256 and digest(path.read_bytes()) != sha256:
        raise ValueError('Flex Launcher checksum does not match the pinned upstream package.')


def install_packages(with_docker):
    run(['/usr/bin/apt-get', 'update'])
    run(['/usr/bin/apt-get', 'install', '-y', *PACKAGES])
    with tempfile.TemporaryDirectory(prefix='family-cinema-', dir='/var/tmp') as temporary:
        directory = Path(temporary)
        os.chmod(directory, 0o755)  # apt's _apt user must be able to read the packages.
        flex = directory / 'flex-launcher.deb'
        download(FLEX_URL, flex, FLEX_SHA256)
        validate_package(flex, 'flex-launcher', '2.2')
        chrome = directory / 'google-chrome.deb'
        download(CHROME_URL, chrome)
        validate_package(chrome, 'google-chrome-stable')
        for path in (flex, chrome):
            path.chmod(0o644)
        run(['/usr/bin/apt-get', 'install', '-y', str(flex), str(chrome)])
    if with_docker:
        result = subprocess.run(['/usr/bin/dpkg-query', '-W', '-f=${Status}', 'docker-ce'],
                                check=False, capture_output=True, text=True)
        if 'install ok installed' in result.stdout:
            print('Existing Docker CE retained. Compose installation is managed by its existing repository.')
        else:
            run(['/usr/bin/apt-get', 'install', '-y', 'docker.io', 'docker-compose-v2'])
        run(['/usr/bin/systemctl', 'enable', '--now', 'docker.service'])


def create_account(state):
    try:
        account = pwd.getpwnam(MEDIA_USER)
    except KeyError:
        state.value['account_created'] = True
        state.save()
        run(['/usr/sbin/useradd', '--create-home', '--user-group', '--shell', '/bin/bash', MEDIA_USER])
        account = pwd.getpwnam(MEDIA_USER)
    if not state.value['account_created']:
        raise ValueError('Refusing to adopt a pre-existing media account.')
    if account.pw_uid < 1000 or account.pw_dir != '/home/family-media':
        raise ValueError('The media account UID or home directory was changed.')
    groups = set(run(['/usr/bin/id', '-nG', MEDIA_USER], capture_output=True, text=True).stdout.split())
    if groups & FORBIDDEN_GROUPS:
        raise ValueError('The media account belongs to a privileged group. Remove that membership before retrying.')
    if not state.value.get('password_initialized'):
        run(['/usr/sbin/chpasswd'], input=f'{MEDIA_USER}:{secrets.token_urlsafe(48)}\n', text=True)
        state.value['password_initialized'] = True
        state.save()
    home = Path(account.pw_dir)
    if home.is_symlink() or home.stat().st_uid != account.pw_uid:
        raise ValueError('Unexpected media home ownership or symlink.')
    home.chmod(0o700)


def write_application(state):
    APP.mkdir(mode=0o755, parents=True, exist_ok=True)
    for name in ('common.py', 'core.py', 'client.py', 'native_host.py', 'session.sh',
                 'netflix-catalog.json', 'youtube-catalog.json'):
        atomic_write(APP / name, (SOURCE / 'src' / name).read_bytes(), 0o755 if name.endswith('.sh') else 0o644)
    atomic_write(APP / 'openbox.xml', (SOURCE / 'config/openbox.xml').read_bytes())
    create_icons(APP / 'icons')
    navigation = package_extension(SOURCE / 'extension', PRIVATE, APP / 'extension', CONFIG / 'navigation.json')
    atomic_write(APP / 'native-host', '#!/bin/sh\nexec /usr/bin/python3 -I /opt/family-cinema/native_host.py\n', 0o755)
    NATIVE_HOST.parent.mkdir(parents=True, exist_ok=True)
    state.write(NATIVE_HOST, json.dumps({
        'name': 'family_cinema', 'description': 'Family Cinema parent catalog',
        'path': str(APP / 'native-host'), 'type': 'stdio',
        'allowed_origins': [f'chrome-extension://{navigation["id"]}/'],
    }) + '\n')
    for source, target in (('family-cinema.service', SERVICE), ('family-cinema.desktop', SESSION),
                           ('50-family-cinema-restart.rules', RESTART_POLICY)):
        target.parent.mkdir(parents=True, exist_ok=True)
        state.write(target, (SOURCE / 'config' / source).read_bytes())
    state.write(WRAPPER, '#!/bin/sh\nexec /usr/bin/python3 -I /opt/family-cinema/core.py "$@"\n', 0o755)
    ACCOUNTS.parent.mkdir(parents=True, exist_ok=True)
    state.write(ACCOUNTS, accounts_configuration(ACCOUNTS.read_bytes() if ACCOUNTS.exists() else b''), 0o600)


def import_starter_catalog(store):
    # Record the migration with its inserts so retries cannot duplicate entries.
    from common import canonical_url, title_name
    rows = json.loads((SOURCE / 'config/starter-catalog.json').read_text())
    entries = [(title_name(row['name']), row['provider'], canonical_url(row['provider'], row['url']))
               for row in rows]
    with store.connect() as db:
        if not db.execute("SELECT 1 FROM settings WHERE key='starter_catalog_v1'").fetchone():
            existing = {row[0] for row in db.execute('SELECT url FROM titles')}
            missing = [row for row in entries if row[2] not in existing]
            if len(existing) + len(missing) > 500:
                raise ValueError('Starter catalog would exceed the 500-entry limit.')
            db.executemany('INSERT INTO titles(name, provider, url) VALUES (?, ?, ?)', missing)
            db.execute("INSERT INTO settings VALUES ('starter_catalog_v1', 'true')")
        # Repair old generated labels without changing custom names or restoring deletions.
        for name, provider, url in entries:
            if provider == 'netflix':
                identifier = url.rsplit('=', 1)[-1] if '?jbv=' in url else url.rsplit('/', 1)[-1]
                db.execute('UPDATE titles SET name=? WHERE provider=? AND url=? AND name IN (?, ?)',
                           (name, provider, url, 'Netflix title ' + identifier,
                            'Netflix video ' + identifier))


def wait_for_controller():
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            status = request({'op': 'status'})
            if not status['active'] and not status['parent']:
                return
        except (OSError, ValueError, RuntimeError):
            pass
        time.sleep(0.25)
    raise RuntimeError('Controller did not become ready in locked mode; autologin was not enabled.')


def terminate_media_session():
    logged_in = subprocess.run(['/usr/bin/loginctl', 'show-user', MEDIA_USER, '-p', 'State', '--value'],
                               check=False, capture_output=True)
    if logged_in.returncode == 0:
        run(['/usr/bin/loginctl', 'terminate-user', MEDIA_USER])


def rollback():
    state = InstallationState()
    # Check all restoration targets before stopping anything or changing the display manager.
    for path in state.value['files']:
        state.verify(path)
    (CONFIG / 'enabled').unlink(missing_ok=True)
    if SERVICE.exists():
        run(['/usr/bin/systemctl', 'disable', '--now', 'family-cinema.service'])
    if state.value['account_created']:
        emergency_lock()
        terminate_media_session()
    for path in reversed(list(state.value['files'])):
        state.restore(path)
    POLICY.unlink(missing_ok=True)
    run(['/usr/bin/systemctl', 'daemon-reload'])
    state.value.update(complete=False, rolled_back=True)
    state.save()
    print('Original login configuration restored; media session disabled; Chrome policy removed. '
          'Packages, media account, catalog and provider profile were retained. Reboot when ready.')


def install(args):
    CONFIG.mkdir(mode=0o755, exist_ok=True)
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    POLICY.parent.mkdir(parents=True, exist_ok=True)
    state = InstallationState()
    state.save()
    state.capture(GDM)
    backup = PRIVATE / 'gdm-custom.conf.original'
    if not backup.exists():
        atomic_write(backup, state.original(GDM), 0o600)
    (CONFIG / 'enabled').unlink(missing_ok=True)
    if SERVICE.exists():
        run(['/usr/bin/systemctl', 'stop', 'family-cinema.service'])
    state.value['complete'] = False
    state.save()
    try:
        # Get the PIN before long-running package changes, and never put it in argv or an environment.
        store = Store()
        store.initialize()
        if not store.get('pin'):
            store.set_pin(prompt_pin())
        create_account(state)
        emergency_lock()
        terminate_media_session()
        install_packages(args.with_docker)
        write_application(state)
        import_starter_catalog(store)
        export_catalog(store)
        write_policy()
        run(['/usr/bin/systemctl', 'daemon-reload'])
        run(['/usr/bin/systemctl', 'enable', '--now', 'family-cinema.service'])
        run(['/usr/bin/systemctl', 'is-active', '--quiet', 'family-cinema.service'])
        wait_for_controller()
        # Enable autologin only after the controller starts successfully.
        state.write(GDM, gdm_configuration(state.original(GDM), not args.no_autologin),
                    state.value['files'][str(GDM)]['mode'])
        atomic_write(CONFIG / 'enabled', 'enabled\n')
        state.value.update(complete=True, rolled_back=False)
        state.save()
    except BaseException:
        (CONFIG / 'enabled').unlink(missing_ok=True)
        try:
            state.restore(GDM)
            if state.value['account_created']:
                emergency_lock()
        except Exception as cleanup_error:
            print(f'Recovery also needs attention: {cleanup_error}', file=sys.stderr)
        print('Installation interrupted. Autologin has been restored where possible. '
              'Retry this installer, or run it with --rollback. Installed packages are retained.', file=sys.stderr)
        raise
    print('\nInstalled Family Cinema. Reboot when ready (no reboot was performed).\n'
          'First use: Parent mode → G10S remote help, then sign in to each provider.\n'
          'F9: Main account. F10 / remote Home: launcher. F12: Restart confirmation. Ctrl+Alt+F3: recovery.\n'
          'Approved-title playback is disabled until explicitly enabled for supervised testing.\n'
          'Chrome policies and managed remote extensions apply to ALL Chrome users on this PC.\n'
          'Use Firefox in the administrator account. See README.md and docs/acceptance.md.')
    if args.no_autologin:
        print('Autologin is off. To allow manual media login: sudo passwd family-media; '
              'select Family Cinema at the GDM login screen.')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Install Family Cinema on Ubuntu 24.04 Desktop amd64.')
    parser.add_argument('--no-autologin', action='store_true', help='Preserve/restore the original GDM autologin configuration.')
    parser.add_argument('--with-docker', action='store_true', help='Install Ubuntu Docker/Compose packages; no media-user Docker access.')
    parser.add_argument('--rollback', action='store_true', help='Restore login integration and remove the Chrome policy; retain data/packages.')
    parser.add_argument('--dry-run', action='store_true', help='Print planned changes without modifying the machine or downloading packages.')
    parser.add_argument('--check', action='store_true', help='Validate this target machine without changing it.')
    args = parser.parse_args(argv)
    if args.rollback and (args.no_autologin or args.with_docker):
        parser.error('--rollback cannot be combined with installation options.')
    if args.dry_run:
        print('ROLLBACK' if args.rollback else 'INSTALL: Ubuntu 24.04 LTS Desktop / GDM3 / amd64')
        print('Managed integration:', ', '.join(map(str, (GDM, ACCOUNTS, SERVICE, SESSION, WRAPPER, POLICY, RESTART_POLICY, NATIVE_HOST))))
        print('Application:', APP, '| private catalog/backups:', PRIVATE)
        print('Account: family-media; existing administrator passwords remain unchanged.')
        print('GDM autologin:', 'restore original' if args.no_autologin or args.rollback else 'family-media, after successful service start')
        print('Packages:', ', '.join(PACKAGES), '+ Flex Launcher 2.2 + current Google Chrome stable')
        print('Flex SHA256:', FLEX_SHA256)
        print('Chrome: official HTTPS package bootstrap; later updates use Google package configuration.')
        print('Remapad: force-installed from Chrome Web Store; applies to ALL Chrome profiles.')
        print('G10S: local signed arrow-navigation extension, managed through a local file update URL.')
        print('Parent sessions: 30 minutes. Approved titles: open directly without PIN. Parent browsing requires PIN.')
        print('Controls: F7 Approve title in Parent mode; F9 Main account; F10 Home; F12 Restart confirmation. Import six starter catalog links once.')
        print('Docker:', 'requested' if args.with_docker else 'unchanged')
        print('No target validation, package installation, service changes, reboot or downloads performed.')
        return
    preflight(args.rollback)
    if args.check:
        print('Preflight passed. No changes made.')
        return
    print('This configures machine-wide Chrome restrictions and remote extensions for every Chrome profile.\n'
          'Administrator accounts remain protected; use Firefox there. Provider restrictions are experimental.')
    # A single lock also excludes administrator catalog mutations during upgrade/rollback.
    with open('/run/lock/family-cinema-admin.lock', 'a', encoding='utf-8') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.rollback:
            rollback()
        else:
            install(args)


if __name__ == '__main__':
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        print(f'Family Cinema installer: {error}', file=sys.stderr)
        sys.exit(1)
