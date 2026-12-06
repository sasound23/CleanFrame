"""Owner-only logos, wallpapers and input tiles, added at preview/package time.

Nothing here is copied into app/ or committed. Sources live outside the repo
(default: ~/Pictures/CleanFrame Logos and ~/Pictures/CleanFrame Wallpapers) and
the settings live in ignored .local/local-assets.json:

    {
      "logos": "~/Pictures/CleanFrame Logos",
      "wallpapers": "~/Pictures/CleanFrame Wallpapers",
      "inputs": [{"port": 2, "label": "PS5"}, {"port": 4, "label": "DVD"}],
      "names": {"Plex - Free Movies and TV": "Plex"},
      "artIdleMinutes": 10
    }

Logos: a file named after an app or input ("YouTube TV.png", "PS5.png")
replaces that tile's icon.
Names: "names" maps the TV's app name (or app ID) to the name shown on the tile. Dark artwork on a light or transparent background
becomes the icon shape; light artwork on transparency keeps its alpha.

Wallpapers: when the folder holds photos, they replace the bundled gallery.
Each photo gets the same derived files as the bundled ones (background,
thumbnail, panel backdrop and four registered materials), generated with
Pillow and cached in .local/local-assets-cache/.
"""
from pathlib import Path
import hashlib
import io
import json
import re

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {'logos': '~/Pictures/CleanFrame Logos', 'wallpapers': '~/Pictures/CleanFrame Wallpapers', 'inputs': [], 'names': {}, 'artIdleMinutes': 0}
LOGO_TYPES = {'.png', '.jpg', '.jpeg', '.webp', '.svg'}
PHOTO_TYPES = {'.png', '.jpg', '.jpeg', '.webp', '.heic'}
MAX_WALLPAPERS = 30
MAX_INPUTS = 8
W, H, PAD = 1920, 1080, 96
CACHE_VERSION = 'local-assets-1'


def pillow():
    try:
        from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps
    except ImportError:
        raise ValueError('Your logos and wallpapers need Pillow. Run: brew install pillow') from None
    return Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps


def load_config(root=ROOT):
    path = root / '.local/local-assets.json'
    config = dict(DEFAULTS)
    if path.is_file():
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            raise ValueError('.local/local-assets.json is not valid JSON.') from None
        if not isinstance(data, dict):
            raise ValueError('.local/local-assets.json must hold an object.')
        config.update({k: v for k, v in data.items() if k in DEFAULTS})
    inputs = []
    for item in config['inputs'] if isinstance(config['inputs'], list) else []:
        if not isinstance(item, dict):
            continue
        port, label = item.get('port'), item.get('label')
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 8:
            raise ValueError('Each input in .local/local-assets.json needs a port from 1 to 8.')
        label = label.strip()[:40] if isinstance(label, str) and label.strip() else 'HDMI ' + str(port)
        if any(i['port'] == port for i in inputs):
            continue
        inputs.append({'port': port, 'label': label})
    config['inputs'] = inputs[:MAX_INPUTS]
    names = {}
    for key, value in (config['names'] if isinstance(config['names'], dict) else {}).items():
        if isinstance(key, str) and key.strip() and isinstance(value, str) and value.strip():
            names[key.strip()[:160]] = value.strip()[:40]
    config['names'] = names
    idle = config['artIdleMinutes']
    config['artIdleMinutes'] = idle if isinstance(idle, int) and not isinstance(idle, bool) and 1 <= idle <= 240 else 0
    return config


def folder(value):
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value).expanduser()
    return path if path.is_dir() else None


def files_in(path, types):
    if path is None:
        return []
    found = [p for p in path.iterdir() if p.is_file() and not p.name.startswith('.') and p.suffix.lower() in types]
    return sorted(found, key=lambda p: p.name.lower())


def key_of(name):
    return re.sub(r'\s+', ' ', name).strip().lower()


def slug(name):
    value = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    return value[:40] or 'item'


def unique(base, taken):
    value, n = base, 2
    while value in taken:
        value = base + '-' + str(n)
        n += 1
    taken.add(value)
    return value


def cached(root, kind, source, build):
    """Rebuild only when the source bytes or the recipe change."""
    digest = hashlib.sha256((CACHE_VERSION + kind).encode() + source.read_bytes()).hexdigest()[:24]
    folder_path = root / '.local/local-assets-cache' / kind / digest
    manifest = folder_path / 'manifest.json'
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text())
            if all((folder_path / name).is_file() for name in data['files']):
                return folder_path, data
        except (OSError, ValueError, KeyError):
            pass
    folder_path.mkdir(parents=True, exist_ok=True)
    files, meta = build()
    for name, content in files.items():
        (folder_path / name).write_bytes(content)
    data = {'files': sorted(files), 'meta': meta}
    manifest.write_text(json.dumps(data))
    return folder_path, data


def encode(image, fmt, **options):
    out = io.BytesIO()
    image.save(out, fmt, **options)
    return out.getvalue()


# ---------- Logos ----------

def build_logo(source):
    Image, ImageChops, _, _, _, ImageOps = pillow()
    image = ImageOps.exif_transpose(Image.open(source)).convert('RGBA')
    image.thumbnail((1024, 1024), Image.LANCZOS)
    alpha = image.getchannel('A')
    luma = image.convert('L')
    transparent = sum(alpha.histogram()[:128]) / (image.width * image.height)
    # Darkness: background at or above 190 drops out; ink at or below 80 is solid.
    dark = luma.point(lambda v: 255 if v <= 80 else 0 if v >= 190 else int(255 * (190 - v) / 110))
    if transparent > .05:
        opaque = Image.composite(luma, Image.new('L', luma.size, 0), alpha.point(lambda v: 255 if v > 128 else 0))
        count = sum(alpha.point(lambda v: 1 if v > 128 else 0).histogram()[1:]) or 1
        mean = sum(i * n for i, n in enumerate(opaque.histogram())) / count
        mask = alpha if mean > 160 else ImageChops.multiply(alpha, dark)
    else:
        mask = dark
    box = mask.point(lambda v: 255 if v > 16 else 0).getbbox()
    if not box:
        raise ValueError('Logo has no visible shape: ' + source.name)
    mask = mask.crop(box)
    side = int(max(mask.size) * 1.08)
    square = Image.new('L', (side, side), 0)
    square.paste(mask, ((side - mask.width) // 2, (side - mask.height) // 2))
    square = square.resize((480, 480), Image.LANCZOS)
    icon = Image.new('RGBA', square.size, (255, 255, 255, 0))
    icon.putalpha(square)
    # Same measurement as scripts/build-icon-metrics.mjs, in a 240px viewport.
    small = square.resize((240, 240), Image.LANCZOS)
    x0, y0, x1, y1 = small.point(lambda v: 255 if v > 8 else 0).getbbox()
    ink = sum(i * n for i, n in enumerate(small.crop((x0, y0, x1, y1)).histogram())) / 255
    metrics = {'n': 240, 'x': x0, 'y': y0, 'w': x1 - x0, 'h': y1 - y0, 'fill': ink / ((x1 - x0) * (y1 - y0))}
    return {'icon.png': encode(icon, 'PNG', optimize=True)}, metrics


def logo_overlay(root, config):
    assets, table, taken = {}, {}, set()
    for source in files_in(folder(config['logos']), LOGO_TYPES):
        key, name = key_of(source.stem), unique('local-' + slug(source.stem), taken)
        if source.suffix.lower() == '.svg':
            data = source.read_bytes()
            if b'<script' in data.lower():
                raise ValueError('SVG logos cannot contain scripts: ' + source.name)
            path = 'assets/icons/' + name + '.svg'
            assets[path] = data
            table[key] = {'src': path, 'm': None}
            continue
        cache, data = cached(root, 'logos', source, lambda s=source: build_logo(s))
        path = 'assets/icons/' + name + '.png'
        assets[path] = cache / 'icon.png'
        table[key] = {'src': path, 'm': data['meta']}
    return assets, table


# ---------- Wallpapers ----------

def mirrored(photo, Image, ImageOps):
    padded = Image.new('RGB', (W + 2 * PAD, H + 2 * PAD))
    flips = {-1: True, 0: False, 1: True}
    for y in (-1, 0, 1):
        for x in (-1, 0, 1):
            tile = photo
            if flips[x]:
                tile = ImageOps.mirror(tile)
            if flips[y]:
                tile = ImageOps.flip(tile)
            padded.paste(tile, (PAD + x * W, PAD + y * H))
    return padded


def soft_highlights(image, Image, ImageChops):
    """Compress highlights above linear luminance .82, as build-materials.mjs does.

    The canvas recipe scales each pixel in linear light. Here the same curve is
    applied as an sRGB gain looked up from the pixel's luma: close for the
    near-neutral highlights it touches, and cheap enough for a Mac build.
    """
    def to_linear(v):
        return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4

    def to_srgb(v):
        return 12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055

    def gain(value):
        srgb = value / 255
        lum = to_linear(srgb)
        if lum <= .82 or srgb == 0:
            return 255
        return int(round(255 * to_srgb(.82 + .4 * (lum - .82)) / srgb))
    factor = image.convert('L').point([gain(v) for v in range(256)])
    return Image.merge('RGB', [ImageChops.multiply(channel, factor) for channel in image.split()])


def region_luma(image, box):
    histogram = image.convert('L').crop(box).histogram()
    total = sum(histogram) or 1
    return sum(i * n for i, n in enumerate(histogram)) / total


def build_wallpaper(source):
    Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps = pillow()
    try:
        original = Image.open(source)
    except Exception:
        raise ValueError('Cannot read photo ' + source.name + '. Save it as JPEG or PNG.') from None
    photo = ImageOps.fit(ImageOps.exif_transpose(original).convert('RGB'), (W, H), Image.LANCZOS)
    files = {
        'photo.jpg': encode(photo, 'JPEG', quality=90, optimize=True),
        'thumb.jpg': encode(photo.resize((512, 288), Image.LANCZOS), 'JPEG', quality=85, optimize=True),
    }
    padded = mirrored(photo, Image, ImageOps)
    frost = None
    for name, blur, saturation, quality in [('field-blur', 28, .92, 82), ('field-frost', 42, .92, 82), ('field-clear', 2, 1.06, 86)]:
        field = ImageEnhance.Color(padded.filter(ImageFilter.GaussianBlur(blur))).enhance(saturation).crop((PAD, PAD, PAD + W, PAD + H))
        if name != 'field-clear':
            field = soft_highlights(field, Image, ImageChops)
        files[name + '.jpg'] = encode(field, 'JPEG', quality=quality, optimize=True)
        if name == 'field-frost':
            frost = field
    files['panel.jpg'] = encode(frost.resize((320, 180), Image.LANCZOS), 'JPEG', quality=85, optimize=True)

    # Soft dock material: lower scrim, 14px blur, pulled toward the dock band's mean, then a bounded tint.
    base = photo.copy()
    scrim = Image.new('RGBA', (W, 520), (0, 0, 0, 0))
    draw = ImageDraw.Draw(scrim)
    for y in range(520):
        t = y / 520
        alpha = .42 * t / .7 if t < .7 else .42 + (.52 - .42) * (t - .7) / .3
        draw.line([(0, y), (W, y)], fill=(4, 10, 12, int(255 * alpha)))
    base.paste(scrim, (0, 560), scrim)
    soft = ImageEnhance.Color(base.filter(ImageFilter.GaussianBlur(14))).enhance(1.12)
    band = soft.crop((96, 676, 1824, 908)).resize((1, 1), Image.BOX).getpixel((0, 0))
    soft = Image.blend(soft, Image.new('RGB', (W, H), band), .35)
    histogram = soft.convert('L').crop((112, 720, 1808, 908)).histogram()
    total, running, high = sum(histogram), 0, 255
    for value, count in enumerate(histogram):
        running += count
        if running >= total * .95:
            high = value
            break
    tint = max(.28, min(.6, (high - 94) / (high - 8.87))) if high > 8.87 else .28
    soft = Image.blend(soft, Image.new('RGB', (W, H), (4, 10, 12)), tint)
    files['study-soft.jpg'] = encode(soft, 'JPEG', quality=94, optimize=True)

    # Offline appearance choices, from the same regions the UI draws on.
    overall = region_luma(photo, (0, 0, W, H))
    clock = region_luma(photo, (96, 64, 900, 360))
    top_right = region_luma(photo, (1300, 40, 1880, 180))
    bottom_right = region_luma(photo, (1300, 860, 1880, 1040))
    meta = {
        'tone': 'light' if overall > 118 else 'dark',
        'ut': {'tr': 'mist' if top_right > 110 else 'light', 'br': 'mist' if bottom_right > 110 else 'light'},
        'frostVeil': .3 if overall > 150 else .2 if overall > 118 else .12,
        'listColumn': 0, 'dockQuiet': False, 'clockMist': clock > 120,
    }
    return files, meta


def wallpaper_overlay(root, config):
    sources = files_in(folder(config['wallpapers']), PHOTO_TYPES)
    if not sources:
        return {}, None
    if len(sources) > MAX_WALLPAPERS:
        raise ValueError('Keep ' + str(MAX_WALLPAPERS) + ' photos or fewer in your wallpaper folder; it has ' + str(len(sources)) + '.')
    assets, catalog, taken = {}, [], set()
    for source in sources:
        wid = unique('u-' + slug(source.stem), taken)
        cache, data = cached(root, 'wallpapers', source, lambda s=source: build_wallpaper(s))
        assets['assets/wallpapers/' + wid + '.jpg'] = cache / 'photo.jpg'
        assets['assets/wallpapers/' + wid + '-thumb.jpg'] = cache / 'thumb.jpg'
        assets['assets/wallpapers/' + wid + '-panel.jpg'] = cache / 'panel.jpg'
        for material in ['field-blur', 'field-frost', 'field-clear', 'study-soft']:
            assets['assets/materials/' + wid + '-' + material + '.jpg'] = cache / (material + '.jpg')
        name = re.sub(r'[_-]+', ' ', source.stem).strip()[:60] or wid
        entry = {'id': wid, 'name': name, 'src': 'assets/wallpapers/' + wid + '.jpg', 'thumb': 'assets/wallpapers/' + wid + '-thumb.jpg'}
        entry.update(data['meta'])
        catalog.append(entry)
    assets['assets/wallpapers/catalog.js'] = ('/* Your wallpapers, generated by scripts/local_assets.py. */\nwindow.CleanFrameWallpapers = '
                                              + json.dumps(catalog, indent=2) + ';\n').encode()
    return assets, catalog


# ---------- Overlay ----------

def local_overlay(root=ROOT):
    """Return (assets, replaces_gallery). assets maps package paths to bytes or Paths."""
    config = load_config(root)
    assets, icons = logo_overlay(root, config)
    walls, catalog = wallpaper_overlay(root, config)
    assets.update(walls)
    assets['assets/local-assets.js'] = ('/* Owner-only tiles and logos. Generated at build time. */\n'
                                        'window.CleanFrameLocalIcons = ' + json.dumps(icons) + ';\n'
                                        'window.CleanFrameLocalInputs = ' + json.dumps(config['inputs']) + ';\n'
                                        'window.CleanFrameLocalNames = ' + json.dumps(config['names']) + ';\n'
                                        'window.CleanFrameLocalArtIdle = ' + json.dumps(config['artIdleMinutes']) + ';\n').encode()
    return assets, catalog is not None


def bundled_gallery_file(name):
    """Bundled photos and materials that a personal gallery replaces."""
    return bool(re.fullmatch(r'assets/(wallpapers|materials)/[^/]+\.jpg', name))


if __name__ == '__main__':
    overlay, replaces = local_overlay()
    print('Local assets: ' + str(len(overlay)) + ' files' + (', replacing the bundled wallpapers' if replaces else ''))
