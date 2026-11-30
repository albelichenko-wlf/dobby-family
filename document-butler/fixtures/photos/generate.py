"""Deterministic fictional photo fixtures; no accounts or payment payloads.

Run with the repository .venv Python. Requires Pillow 13.0.0; uses its
bundled Aileron font. Byte reproduction assumes identical Pillow versions.
No network, random state, clock, EXIF, PDF, or personal data is used.
"""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

GROUPS = {
    'single_invoice': ['single_invoice.jpg'],
    'school_album': ['school_page_1.jpg', 'school_page_2.png'],
}


def font(size, bold=False):
    return ImageFont.load_default(size=size)


def render(lines, angle, destination):
    paper = Image.new('RGB', (1180, 1640), (252, 250, 242))
    draw = ImageDraw.Draw(paper)
    draw.rectangle((45, 40, 1135, 130), fill=(239, 222, 211))
    draw.text((65, 60), 'SYNTHETIC SAMPLE — NOT PAYABLE', font=font(34, True), fill=(116, 43, 38))
    draw.line((65, 150, 1115, 150), fill=(100, 116, 128), width=3)
    for y, text, size, bold in lines:
        face = font(size)
        assert draw.textbbox((75, y), text, font=face)[2] < 1135, 'Text exceeds paper width'
        draw.text((75, y), text, font=face, fill=(30, 40, 52), stroke_width=int(bold))
    draw.line((75, 1480, 1105, 1480), fill=(160, 160, 155), width=2)
    draw.text((75, 1510), 'Fictional demonstration. No real persons or accounts.', font=font(27), fill=(75, 75, 75))
    draw.text((75, 1555), 'Synthetic document — no payment can be made.', font=font(27), fill=(75, 75, 75))
    background = Image.new('RGB', (1320, 1800), (164, 157, 146))
    rotated = paper.convert('RGBA').rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    x, y = (1320 - rotated.width) // 2, (1800 - rotated.height) // 2
    shadow = Image.new('RGBA', rotated.size, (65, 59, 52, 0))
    shadow.putalpha(rotated.getchannel('A').point([a // 3 for a in range(256)]))
    background.paste(shadow, (x + 12, y + 14), shadow)
    background.paste(rotated, (x, y), rotated)
    if destination.suffix == '.jpg':
        background.save(destination, format='JPEG', quality=94, subsampling=0, optimize=False)
    else:
        background.save(destination, format='PNG', compress_level=9)


def generate(output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    render([
        (210, 'Alpenquill Demo Atelier', 48, True),
        (285, 'FICTIONAL SWISS INVOICE', 34, True),
        (390, 'Invoice date: 14 September 2026', 34, False),
        (455, 'Reference: DEMO-AQ-2026-017', 34, False),
        (570, 'Description', 32, True),
        (635, 'Sample stationery design service', 33, False),
        (735, 'Quantity: 1 demonstration package', 32, False),
        (875, 'TOTAL   CHF 148.50', 47, True),
        (1050, 'This is a fictional invoice for testing only.', 31, False),
        (1110, 'No goods or services have been supplied.', 31, False),
        (1265, 'NOT PAYABLE — DO NOT TRANSFER FUNDS', 32, True),
    ], -0.7, output_dir / 'single_invoice.jpg')
    render([
        (210, 'Cloudberry Demo School', 47, True),
        (285, 'FAMILY LETTER                         Page 1/2', 33, True),
        (390, 'Date: 21 September 2026', 34, False),
        (500, 'Autumn nature discovery afternoon', 39, True),
        (620, 'Dear demonstration families,', 33, False),
        (720, 'Our fictional class will explore leaves, seeds', 32, False),
        (775, 'and seasonal colours during a school outing.', 32, False),
        (890, 'The activity is part of our classroom project.', 32, False),
        (1000, 'Please read page 2 for the event schedule', 32, False),
        (1055, 'and what children should bring.', 32, False),
        (1240, 'This letter continues on page 2.', 33, True),
    ], 0.55, output_dir / 'school_page_1.jpg')
    render([
        (210, 'Autumn nature discovery afternoon', 40, True),
        (290, 'FAMILY LETTER                         Page 2/2', 33, True),
        (430, 'Event: 8 October 2026, 13:30–15:00', 35, True),
        (535, 'Meeting place: the fictional school courtyard.', 31, False),
        (650, 'Bring a rain jacket and a reusable water bottle.', 31, False),
        (760, 'Children return before the usual school finish.', 31, False),
        (875, 'Participation is free. No payment is requested.', 31, True),
        (990, 'No reply or registration is required.', 32, False),
        (1160, 'With kind regards,', 33, False),
        (1220, 'The demonstration teaching team', 33, False),
        (1350, 'End of letter — keep both pages together.', 31, True),
    ], -0.45, output_dir / 'school_page_2.png')
    expected = {
        'single_invoice': {
            'category': 'Invoice', 'document_type': 'invoice',
            'issuer': 'Alpenquill Demo Atelier', 'date': '2026-09-14',
            'summary': 'Fictional invoice for a sample stationery design service.',
            'amount': '148.50', 'currency': 'CHF', 'deadline': '',
            'reference': 'DEMO-AQ-2026-017', 'uncertain_fields': [],
        },
        'school_album': {
            'category': 'School', 'document_type': 'letter',
            'issuer': 'Cloudberry Demo School', 'date': '2026-09-21',
            'summary': 'Two-page family letter about a free nature discovery afternoon on 8 October 2026, 13:30–15:00; bring a rain jacket and water bottle.',
            'amount': '', 'currency': '', 'deadline': '', 'reference': '',
            'uncertain_fields': [],
        },
    }
    (output_dir / 'expected.json').write_text(json.dumps(expected, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    files = [
        {'file': name, 'sha256': hashlib.sha256((output_dir / name).read_bytes()).hexdigest()}
        for pages in GROUPS.values() for name in pages
    ]
    (output_dir / 'manifest.json').write_text(json.dumps({'files': files, 'groups': GROUPS}, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=Path(__file__).resolve().parent)
    generate(parser.parse_args().output_dir)
