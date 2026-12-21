#!/usr/bin/python3
"""One bounded Chrome native message, forwarded with the browser's lease token."""
import json
import os
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from client import request
from common import canonical_url


def handle(message):
    if not isinstance(message, dict) or message.get('op') not in (
            'catalog-list', 'catalog-add', 'catalog-remove', 'catalog-rename'):
        raise ValueError('Unsupported catalog operation.')
    message['token'] = os.environ.get('FAMILY_CINEMA_TOKEN', '')
    if message['op'] == 'catalog-add':
        # Drop provider tracking parameters before the bounded socket request.
        provider = message.get('provider')
        if not isinstance(provider, str):
            raise ValueError('Choose a provider.')
        message['url'] = canonical_url(provider, message.get('url'))
    return request(message)


def main():
    try:
        header = sys.stdin.buffer.read(4)
        if len(header) != 4:
            raise ValueError('Incomplete message.')
        size = struct.unpack('=I', header)[0]
        if not 0 < size <= 4096:
            raise ValueError('Message too large.')
        result = handle(json.loads(sys.stdin.buffer.read(size)))
    except (ValueError, OSError, RuntimeError) as error:
        result = {'ok': False, 'message': str(error)}
    data = json.dumps(result).encode()
    sys.stdout.buffer.write(struct.pack('=I', len(data)) + data)
    sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
