"""Shared, standard-library-only Family Cinema data and policy helpers."""

from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urlsplit

APP = Path('/opt/family-cinema')
CONFIG = Path('/etc/family-cinema')
PRIVATE = CONFIG / 'private'
DATABASE = PRIVATE / 'catalog.sqlite3'
POLICY = Path('/etc/opt/chrome/policies/managed/90-family-cinema.json')
SOCKET = Path('/run/family-cinema/control.sock')
MEDIA_USER = 'family-media'
REMAPAD_ID = 'nbjngbeilcghlhgcofapgclljddnlaol'
REMAPAD_OPTIONS = f'chrome-extension://{REMAPAD_ID}/options/options.html'
NAVIGATION = CONFIG / 'navigation.json'
NAVIGATION_UPDATE = (APP / 'extension/updates.xml').as_uri()
PARENT_SECONDS = 30 * 60
HEARTBEAT_SECONDS = 15
PIN_ITERATIONS = 600_000
PROVIDERS = {
    'netflix': ('Netflix', 'https://www.netflix.com/browse'),
    'prime': ('Prime Video', 'https://www.primevideo.com/'),
    'youtube': ('YouTube', 'https://www.youtube.com/'),
}
PARENT_DOMAINS = {
    'netflix': ['https://netflix.com'],
    'prime': ['https://primevideo.com', 'https://amazon.it', 'https://amazon.com'],
    'youtube': ['https://youtube.com', 'https://accounts.google.com',
                'https://consent.youtube.com', 'https://consent.google.com'],
}


def atomic_write(path, data, mode=0o644):
    path = Path(path)
    if path.is_symlink():
        raise ValueError(f'Refusing symlink: {path}')
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data.encode() if isinstance(data, str) else data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def canonical_url(provider, value):
    if provider not in PROVIDERS or not isinstance(value, str):
        raise ValueError('Unknown provider or invalid URL.')
    if not value or any(ord(c) < 33 or ord(c) == 127 for c in value) or '\\' in value:
        raise ValueError('URL contains whitespace or invalid characters.')
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or parsed.username or parsed.password
            or parsed.port is not None):
        raise ValueError('Use an official HTTPS URL without credentials or a port.')
    host = parsed.hostname
    if provider == 'netflix' and host == 'www.netflix.com':
        if re.fullmatch(r'/watch/[0-9]{5,12}', parsed.path):
            return f'https://www.netflix.com{parsed.path}'
        if re.fullmatch(r'/browse(?:/genre/[0-9]+)?', parsed.path):
            ids = parse_qs(parsed.query, keep_blank_values=True).get('jbv', [])
            if len(ids) == 1 and re.fullmatch(r'[0-9]{5,12}', ids[0]):
                return 'https://www.netflix.com/browse?' + urlencode({'jbv': ids[0]})
    if provider == 'prime' and host in ('www.primevideo.com', 'www.amazon.it', 'www.amazon.com'):
        pattern = r'/detail/([A-Z0-9]{8,32})' if host == 'www.primevideo.com' else r'/(?:gp/video/detail|dp)/([A-Z0-9]{8,32})'
        match = re.fullmatch(pattern, parsed.path.rstrip('/'))
        if match:
            prefix = '/detail/' if host == 'www.primevideo.com' else '/gp/video/detail/'
            return f'https://{host}{prefix}{match[1]}'
    if provider == 'youtube':
        if host in ('www.youtube.com', 'youtube.com') and re.fullmatch(r'/@[A-Za-z0-9_.-]{3,30}/videos/?', parsed.path):
            return 'https://www.youtube.com' + parsed.path.rstrip('/')
        video = None
        if host in ('www.youtube.com', 'youtube.com') and parsed.path == '/watch':
            values = parse_qs(parsed.query).get('v', [])
            if len(values) == 1:
                video = values[0]
        elif host == 'youtu.be':
            video = parsed.path[1:]
        if video and re.fullmatch(r'[A-Za-z0-9_-]{11}', video):
            return 'https://www.youtube.com/watch?' + urlencode({'v': video})
    raise ValueError('Unsupported title URL. Use a Netflix /watch/ID or browse?jbv=ID, Prime /detail/ID, or YouTube video/channel videos URL.')


def title_name(value):
    value = value.strip()
    if not 1 <= len(value) <= 80 or any(ord(c) < 32 or ord(c) == 127 or c == ';' for c in value):
        raise ValueError('Title must contain 1–80 characters, without semicolons or control characters.')
    return value


def url_filter(url):
    """Exact host, with query syntax used by Chromium's URL matcher tests."""
    parsed = urlsplit(url)
    result = f'{parsed.scheme}://.{parsed.hostname}{parsed.path}'
    return result + ('?' + parsed.query if parsed.query else '')


def netflix_title(url):
    """Look up verified title/episode relationships in the installed, root-owned data."""
    parsed = urlsplit(canonical_url('netflix', url))
    if parsed.path != '/browse':
        return None  # Explicit episode/movie links keep their original meaning.
    identifier = parse_qs(parsed.query)['jbv'][0]
    catalog = json.loads(Path(__file__).with_name('netflix-catalog.json').read_text())
    metadata = catalog.get(identifier)
    if metadata and metadata['kind'] == 'movie':
        return dict(metadata, url=f'https://www.netflix.com/watch/{identifier}')
    return metadata


def youtube_channel(url):
    url = canonical_url('youtube', url)
    if urlsplit(url).path == '/watch':
        return None
    catalog = json.loads(Path(__file__).with_name('youtube-catalog.json').read_text())
    return catalog.get(url)


def pin_valid(pin):
    return isinstance(pin, str) and re.fullmatch(r'[0-9]{6,8}', pin) is not None


class Store:
    def __init__(self, path=DATABASE):
        self.path = Path(path)

    @contextmanager
    def connect(self):
        # Opening a missing database must fail, rather than silently creating one.
        db = sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            if db.execute('PRAGMA user_version').fetchone()[0] != 1:
                raise ValueError('Unsupported or uninitialized catalog schema.')
            with db:
                yield db
        finally:
            db.close()

    def initialize(self):
        if self.path.exists():
            with self.connect():
                return
        fd, temporary = tempfile.mkstemp(prefix='.catalog-', dir=self.path.parent)
        os.close(fd)
        try:
            db = sqlite3.connect(temporary)
            try:
                with db:
                    db.executescript('''
                        CREATE TABLE titles (id INTEGER PRIMARY KEY AUTOINCREMENT,
                            name TEXT NOT NULL, provider TEXT NOT NULL, url TEXT NOT NULL UNIQUE);
                        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                        PRAGMA user_version=1;
                    ''')
            finally:
                db.close()
            atomic_write(self.path, Path(temporary).read_bytes(), 0o600)
        finally:
            os.unlink(temporary)

    def get(self, key, default=None):
        with self.connect() as db:
            row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO settings VALUES (?, ?)', (key, json.dumps(value)))

    def titles(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute('SELECT * FROM titles ORDER BY id')]

    def add(self, provider, name, url):
        name, url = title_name(name), canonical_url(provider, url)
        with self.connect() as db:
            if db.execute('SELECT COUNT(*) FROM titles').fetchone()[0] >= 500:
                raise ValueError('The catalog is limited to 500 titles.')
            try:
                return db.execute('INSERT INTO titles(name, provider, url) VALUES (?, ?, ?)',
                                  (name, provider, url)).lastrowid
            except sqlite3.IntegrityError as exc:
                raise ValueError('That title URL is already in the catalog.') from exc

    def remove(self, title_id):
        with self.connect() as db:
            if not db.execute('DELETE FROM titles WHERE id=?', (title_id,)).rowcount:
                raise ValueError('Title not found.')

    def set_pin(self, pin):
        if not pin_valid(pin):
            raise ValueError('PIN must be 6–8 ASCII digits.')
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac('sha256', pin.encode(), salt, PIN_ITERATIONS)
        self.set('pin', {'salt': salt.hex(), 'hash': digest.hex(), 'iterations': PIN_ITERATIONS,
                         'failures': 0, 'blocked_until': 0})

    def verify_pin(self, pin, now=None):
        now = time.time() if now is None else now
        # The controller handles requests serially. Persist the complete rate-limit state.
        record = self.get('pin')
        if not record:
            raise ValueError('Parent PIN has not been configured.')
        if record['blocked_until'] > now:
            return False, 'Too many attempts. Try again in five minutes.'
        if record['blocked_until']:
            record.update(failures=0, blocked_until=0)
        valid = False
        if pin_valid(pin):
            digest = hashlib.pbkdf2_hmac('sha256', pin.encode(), bytes.fromhex(record['salt']),
                                        record['iterations']).hex()
            valid = hmac.compare_digest(record['hash'], digest)
        if valid:
            record.update(failures=0, blocked_until=0)
        else:
            record['failures'] += 1
            if record['failures'] >= 5:
                record['blocked_until'] = now + 300
        self.set('pin', record)
        return valid, 'PIN accepted.' if valid else 'Incorrect PIN or temporarily locked.'


def navigation_config(path=NAVIGATION):
    try:
        value = json.loads(Path(path).read_text())
        if re.fullmatch('[a-p]{32}', value['id']) and value['update_url'] == NAVIGATION_UPDATE:
            return value
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def chrome_policy(allow=()):
    policy = {
        'URLBlocklist': ['*'], 'URLAllowlist': list(allow),
        'BrowserSignin': 0, 'SyncDisabled': True, 'BrowserGuestModeEnabled': False,
        'BrowserAddPersonEnabled': False, 'IncognitoModeAvailability': 1,
        'DeveloperToolsAvailability': 2, 'PasswordManagerEnabled': False,
        'DownloadRestrictions': 3, 'PrintingEnabled': False,
        'BackgroundModeEnabled': False, 'RestoreOnStartup': 5,
        'DefaultBrowserSettingEnabled': False,
        'ExtensionSettings': {
            '*': {'installation_mode': 'blocked'},
            REMAPAD_ID: {'installation_mode': 'force_installed',
                        'update_url': 'https://clients2.google.com/service/update2/crx'},
        },
    }
    navigation = navigation_config()
    if navigation:
        policy['ExtensionSettings'][navigation['id']] = {
            'installation_mode': 'force_installed', 'update_url': navigation['update_url'],
            'override_update_url': True,
        }
    return policy


def write_policy(allow=(), path=POLICY):
    atomic_write(path, json.dumps(chrome_policy(allow), indent=2) + '\n')


def render_flex(titles):
    client = f'/usr/bin/python3 -I {APP}/client.py'
    icon = f'{APP}/icons'
    sections = ['''[General]
DefaultMenu=Family Cinema
OnLaunch=Blank
WrapEntries=true
InhibitOSScreensaver=true

[Background]
Mode=Color
Color=#101827

[Layout]
MaxButtons=5
IconSize=180
IconSpacing=50

[Titles]
Enabled=true
Font=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf
FontSize=26

[Highlight]
Enabled=true
OutlineSize=4
OutlineColor=#60A5FA

[Gamepad]
Enabled=true
DeviceIndex=-1
ButtonA=:select
ButtonB=:back
ButtonDPadLeft=:left
ButtonDPadRight=:right
LStickX-=:left
LStickX+=:right

[Family Cinema]''']
    sections.append(f'Entry=All titles;{icon}/back.png;{client} home')
    sections.extend([
        f'Entry=Parent mode;{icon}/parent.png;:submenu Parent mode',
        f'Entry=Main account (F9);{icon}/user.png;{client} switch-user',
        f'Entry=Restart (F12);{icon}/restart.png;{client} restart',
        f'Entry=Refresh titles;{icon}/refresh.png;{client} refresh',
        '\n[Parent mode]',
    ])
    for key, (label, _) in PROVIDERS.items():
        sections.append(f'Entry={label};{icon}/{key}.png;{client} parent {key}')
    sections.append(f'Entry=Configuration;{icon}/parent.png;{client} parent configuration')
    sections.append(f'Entry=G10S remote help;{icon}/parent.png;{client} parent setup')
    sections.append(f'Entry=Gamepad setup;{icon}/parent.png;{client} parent gamepad')
    sections.append(f'Entry=Back;{icon}/back.png;:back')
    return '\n'.join(sections) + '\n'


def export_catalog(store, directory=CONFIG):
    rows = store.titles()
    atomic_write(Path(directory) / 'catalog.json', json.dumps(rows, indent=2) + '\n')
    atomic_write(Path(directory) / 'flex.ini', render_flex(rows))
