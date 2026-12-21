"""Generate simple labelled tiles at install time, using Ubuntu's Pillow package."""

from pathlib import Path


def create_icons(directory):
    from PIL import Image, ImageDraw, ImageFont
    directory = Path(directory)
    directory.mkdir(exist_ok=True)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 34)
    icons = {
        'netflix': ('NETFLIX', '#B91C1C'), 'prime': ('PRIME', '#0369A1'),
        'youtube': ('YOUTUBE', '#DC2626'), 'parent': ('PARENT', '#4338CA'),
        'refresh': ('REFRESH', '#047857'), 'user': ('ACCOUNT', '#475569'),
        'back': ('BACK', '#334155'), 'restart': ('RESTART', '#B45309'),
    }
    for key, (label, color) in icons.items():
        image = Image.new('RGB', (320, 320), '#101827')
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((12, 12, 308, 308), radius=36, fill=color)
        draw.text((160, 160), label, font=font, anchor='mm', fill='white')
        image.save(directory / (key + '.png'))
