"""Read images and scale them to icon size.

Used for the bundled letter badges and for icons the user picks from a file. PNG and ICO are
read without extra dependencies; JPEG, BMP, GIF, WebP and TIFF use Pillow, which is bundled in
the exe. Pixels are (r, g, b, a) with colour 0-255 and alpha 0-1, the format icons.py composes
and encodes.
"""
from __future__ import annotations

import hashlib
import struct
import zlib
from pathlib import Path

from i18n import tr
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def decode_png(data):
    """8-bit, non-interlaced PNG (grey, RGB, palette, grey+alpha, RGBA) -> (width, height, rows)."""
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError(tr("Filen är inte en PNG-bild."))
    position = len(PNG_SIGNATURE)
    header = palette = transparency = None
    compressed = bytearray()
    while position + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        body = data[position + 8:position + 8 + length]
        position += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif kind == b"tRNS":
            transparency = body
        elif kind == b"IDAT":
            compressed += body
        elif kind == b"IEND":
            break
    if header is None:
        raise ValueError(tr("PNG-bilden saknar huvud."))
    width, height, depth, color_type, _compression, _filter, interlace = header
    if depth != 8 or interlace or color_type not in CHANNELS:
        raise ValueError(tr("PNG-bilden använder ett format som inte stöds (bara 8 bitar per kanal, utan interlace)."))
    if width * height > 4096 * 4096:
        raise ValueError(tr("Bilden är för stor."))
    channels = CHANNELS[color_type]
    stride = width * channels
    raw = zlib.decompress(bytes(compressed))
    rows = []
    previous = bytearray(stride)
    for y in range(height):
        kind = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up = previous[i]
            corner = previous[i - channels] if i >= channels else 0
            if kind == 1:
                line[i] = (line[i] + left) & 255
            elif kind == 2:
                line[i] = (line[i] + up) & 255
            elif kind == 3:
                line[i] = (line[i] + (left + up) // 2) & 255
            elif kind == 4:
                estimate = left + up - corner
                pa, pb, pc = abs(estimate - left), abs(estimate - up), abs(estimate - corner)
                line[i] = (line[i] + (left if pa <= pb and pa <= pc else up if pb <= pc else corner)) & 255
        previous = line
        row = []
        for x in range(width):
            values = line[x * channels:(x + 1) * channels]
            if color_type == 6:
                r, g, b, a = values
            elif color_type == 2:
                r, g, b = values
                a = 255
            elif color_type == 4:
                r = g = b = values[0]
                a = values[1]
            elif color_type == 0:
                r = g = b = values[0]
                a = 255
            else:
                index = values[0]
                r, g, b = palette[index] if palette and index < len(palette) else (0, 0, 0)
                a = transparency[index] if transparency and index < len(transparency) else 255
            row.append((r, g, b, a / 255))
        rows.append(row)
    return width, height, rows


def decode_ico(data):
    """The largest image in an ICO file: embedded PNG, or 32/24-bit bitmap."""
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    if reserved != 0 or kind != 1 or not count:
        raise ValueError(tr("Filen är inte en ICO-fil."))
    entries = []
    for index in range(count):
        width, height, _colors, _reserved, _planes, _bits, size, offset = struct.unpack(
            "<BBBBHHII", data[6 + index * 16:22 + index * 16])
        entries.append(((width or 256) * (height or 256), offset, size))
    _area, offset, size = max(entries)
    image = data[offset:offset + size]
    if image.startswith(PNG_SIGNATURE):
        return decode_png(image)
    header_size, width, height, _planes, bits = struct.unpack("<IiiHH", image[:16])
    height //= 2  # Colour bitmap followed by the transparency mask.
    if bits not in (24, 32):
        raise ValueError(tr("ICO-filen använder ett färgdjup som inte stöds (bara 24 eller 32 bitar)."))
    stride = ((width * bits + 31) // 32) * 4
    mask_stride = ((width + 31) // 32) * 4
    pixels_start = header_size
    mask_start = pixels_start + stride * height
    rows = []
    for y in range(height):
        source = pixels_start + (height - 1 - y) * stride
        mask = mask_start + (height - 1 - y) * mask_stride
        row = []
        for x in range(width):
            b, g, r = image[source + x * bits // 8:source + x * bits // 8 + 3]
            if bits == 32:
                a = image[source + x * 4 + 3] / 255
            else:
                hidden = image[mask + x // 8] >> (7 - x % 8) & 1 if mask < len(image) else 0
                a = 0.0 if hidden else 1.0
            row.append((r, g, b, a))
        rows.append(row)
    return width, height, rows


def decode(path_or_bytes):
    data = Path(path_or_bytes).read_bytes() if isinstance(path_or_bytes, (str, Path)) else path_or_bytes
    if data.startswith(PNG_SIGNATURE):
        return decode_png(data)
    return decode_ico(data)


def fit(width, height, rows, size, margin=0):
    """Scale into a size x size square (aspect kept, centred), averaging with premultiplied alpha.

    ``margin`` leaves that many empty pixels on every side.
    """
    inner = max(1, size - 2 * margin)
    scale = max(width, height) / inner
    new_w, new_h = max(1, round(width / scale)), max(1, round(height / scale))
    left, top = (size - new_w) // 2, (size - new_h) // 2
    out = [[(0, 0, 0, 0.0)] * size for _ in range(size)]
    for y in range(new_h):
        y0, y1 = y * height / new_h, (y + 1) * height / new_h
        for x in range(new_w):
            x0, x1 = x * width / new_w, (x + 1) * width / new_w
            total = r = g = b = a = 0.0
            for sy in range(int(y0), min(height, int(y1 + 0.999))):
                wy = min(y1, sy + 1) - max(y0, sy)
                for sx in range(int(x0), min(width, int(x1 + 0.999))):
                    weight = wy * (min(x1, sx + 1) - max(x0, sx))
                    pr, pg, pb, pa = rows[sy][sx]
                    r += pr * pa * weight
                    g += pg * pa * weight
                    b += pb * pa * weight
                    a += pa * weight
                    total += weight
            if total and a:
                out[top + y][left + x] = (r / a, g / a, b / a, a / total)
    return out


def trim(width, height, rows, threshold=0.04):
    """Cut away fully transparent edges, so every picture fills its icon box the same way."""
    used_rows = [y for y in range(height) if any(pixel[3] > threshold for pixel in rows[y])]
    if not used_rows:
        return width, height, rows
    used_columns = [x for x in range(width) if any(rows[y][x][3] > threshold for y in used_rows)]
    top, bottom, left, right = used_rows[0], used_rows[-1] + 1, used_columns[0], used_columns[-1] + 1
    return right - left, bottom - top, [row[left:right] for row in rows[top:bottom]]


def _distance(one, other):
    return max(abs(one[0] - other[0]), abs(one[1] - other[1]), abs(one[2] - other[2]))


def border(width, height, rows):
    return ([rows[0][x] for x in range(width)] + [rows[height - 1][x] for x in range(width)]
            + [rows[y][0] for y in range(height)] + [rows[y][width - 1] for y in range(height)])


def solid_background(width, height, rows, tolerance=36):
    """The colour of an opaque, one-coloured background around the picture (e.g. white behind a logo), or None."""
    edge = border(width, height, rows)
    if not edge or any(pixel[3] < 0.9 for pixel in edge):
        return None  # Already transparent somewhere at the edge.
    counts = {}
    for pixel in edge:
        key = (pixel[0] // 16, pixel[1] // 16, pixel[2] // 16)
        counts[key] = counts.get(key, 0) + 1
    key = max(counts, key=counts.get)
    candidates = [pixel for pixel in edge if (pixel[0] // 16, pixel[1] // 16, pixel[2] // 16) == key]
    colour = tuple(sum(pixel[i] for pixel in candidates) / len(candidates) for i in range(3))
    close = sum(_distance(pixel, colour) <= tolerance for pixel in edge)
    if close < 0.85 * len(edge):
        return None
    # A picture that is all one colour has no motif to keep.
    motif = sum(_distance(pixel, colour) > tolerance for row in rows for pixel in row)
    return colour if motif >= 0.02 * width * height else None


def remove_background(width, height, rows, tolerance=36):
    """Make the background connected to the edges transparent, with soft edges against the picture."""
    colour = solid_background(width, height, rows, tolerance)
    if colour is None:
        return rows
    out = [list(row) for row in rows]
    removed = [[False] * width for _ in range(height)]
    queue = [(x, y) for x in range(width) for y in (0, height - 1)] + [
        (x, y) for y in range(height) for x in (0, width - 1)]
    while queue:
        x, y = queue.pop()
        if removed[y][x] or _distance(rows[y][x], colour) > tolerance:
            continue
        removed[y][x] = True
        out[y][x] = (0, 0, 0, 0.0)
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < width and 0 <= ny < height and not removed[ny][nx]:
                queue.append((nx, ny))
    # Anti-aliased pixels next to the removed background fade by how close they are to its colour.
    for y in range(height):
        for x in range(width):
            if removed[y][x]:
                continue
            if any(0 <= nx < width and 0 <= ny < height and removed[ny][nx]
                   for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))):
                r, g, b, a = rows[y][x]
                out[y][x] = (r, g, b, a * min(1.0, _distance(rows[y][x], colour) / (tolerance * 3)))
    return out


# File types offered in the icon picker. PNG and ICO always work; the rest need Pillow.
PICTURE_TYPES = ("*.png", "*.ico", "*.jpg", "*.jpeg", "*.jfif", "*.bmp", "*.gif", "*.webp", "*.tif", "*.tiff")
WORKING_SIZE = 256  # Large enough for clean edges, small enough for pure-Python processing.


def load_picture(path, limit=WORKING_SIZE):
    """Any supported picture as (width, height, rows), at most ``limit`` pixels on its longest side."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        width, height, rows = decode(path)
        if max(width, height) > limit:
            rows = fit(width, height, rows, limit)
            width = height = limit
        return width, height, rows
    Image.MAX_IMAGE_PIXELS = 8192 * 8192  # Refuse absurdly large files instead of filling the memory.
    try:
        with Image.open(path) as image:
            image.seek(0)  # First frame of an animated GIF or WebP.
            picture = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError(tr("Bilden kunde inte läsas. Välj en PNG-, JPEG-, BMP-, GIF-, WebP-, TIFF- eller ICO-fil.")) \
            from error
    picture.thumbnail((limit, limit), Image.LANCZOS)
    data = picture.tobytes()
    width, height = picture.size
    rows = []
    for y in range(height):
        line = data[y * width * 4:(y + 1) * width * 4]
        rows.append([(line[i], line[i + 1], line[i + 2], line[i + 3] / 255) for i in range(0, width * 4, 4)])
    return width, height, rows


def normalise(width, height, rows, size=64, *, transparent=False):
    """Icon pixels: optional transparent background, empty edges cut away, centred in the square."""
    # Trim first too: a saved icon may already have transparent bands around a one-coloured picture.
    width, height, rows = trim(width, height, rows)
    if transparent:
        rows = remove_background(width, height, rows)
        width, height, rows = trim(width, height, rows)
    return fit(width, height, rows, size)


def store(rows, folder):
    """Save icon pixels as a PNG named by its content; returns the file name."""
    from icons import _png

    data = _png(rows)
    name = hashlib.sha1(data).hexdigest()[:12] + ".png"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    if not target.exists():
        target.write_bytes(data)
    return name


def import_image(path, folder, size=64, *, transparent=False):
    """Copy a picture into the app's icon folder as a normalised 64 px PNG; returns its file name."""
    return store(normalise(*load_picture(path), size, transparent=transparent), folder)
