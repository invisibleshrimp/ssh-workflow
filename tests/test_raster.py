"""Reading PNG and ICO files for icons, and drawing bundled badges and own images."""
import struct
import tkinter as tk
import zlib

from fixture import Results, make_sandbox

import icons
import item_icons
import raster

results = Results("raster")
folder = make_sandbox("raster").parent


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width, height, color_type, rows, *, filter_kind=0, palette=None, transparency=None):
    """Encode rows of channel bytes with one filter type, to exercise the decoder's unfiltering."""
    channels = raster.CHANNELS[color_type]
    raw = bytearray()
    previous = bytes(width * channels)
    for row in rows:
        line = bytes(row)
        out = bytearray()
        for i, value in enumerate(line):
            left = line[i - channels] if i >= channels else 0
            up = previous[i]
            corner = previous[i - channels] if i >= channels else 0
            if filter_kind == 1:
                value -= left
            elif filter_kind == 2:
                value -= up
            elif filter_kind == 3:
                value -= (left + up) // 2
            elif filter_kind == 4:
                estimate = left + up - corner
                pa, pb, pc = abs(estimate - left), abs(estimate - up), abs(estimate - corner)
                value -= left if pa <= pb and pa <= pc else up if pb <= pc else corner
            out.append(value & 255)
        raw += bytes([filter_kind]) + out
        previous = line
    data = raster.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0))
    if palette:
        data += chunk(b"PLTE", bytes(sum(palette, ())))
    if transparency:
        data += chunk(b"tRNS", bytes(transparency))
    return data + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")


rgba_rows = [[value for x in range(4) for value in ((x * 40 + y) % 256, (y * 60) % 256, (x * y * 13) % 256,
                                                     255 - x * 30)] for y in range(3)]
expected = [[((x * 40 + y) % 256, (y * 60) % 256, (x * y * 13) % 256, (255 - x * 30) / 255) for x in range(4)]
            for y in range(3)]
for kind in range(5):
    decoded = raster.decode_png(png(4, 3, 6, rgba_rows, filter_kind=kind))
    results.check(f"RGBA with filter {kind}", decoded == (4, 3, expected), decoded[2][1][:2])

rgb = raster.decode_png(png(2, 1, 2, [[10, 20, 30, 40, 50, 60]], filter_kind=4))
results.check("RGB is opaque", rgb[2] == [[(10, 20, 30, 1.0), (40, 50, 60, 1.0)]], rgb)
grey = raster.decode_png(png(2, 1, 4, [[100, 255, 7, 0]]))
results.check("grey with alpha", grey[2] == [[(100, 100, 100, 1.0), (7, 7, 7, 0.0)]], grey)
indexed = raster.decode_png(png(2, 1, 3, [[0, 1]], palette=[(255, 0, 0), (0, 0, 255)], transparency=[0]))
results.check("palette with transparency", indexed[2] == [[(255, 0, 0, 0.0), (0, 0, 255, 1.0)]], indexed)
results.check("own encoder round-trips", raster.decode_png(icons._png(expected))[2] == [
    [(r, g, b, round(a * 255) / 255) for r, g, b, a in row] for row in expected])


def rejected(data):
    try:
        raster.decode(data)
    except (ValueError, struct.error, zlib.error, IndexError):
        return True
    return False


results.check("text file is rejected", rejected(b"hello, not an image at all"))
results.check("16-bit PNG is rejected",
              rejected(raster.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 16, 6, 0, 0, 0))))


def ico(entries):
    """ICO with (width, height, bits, image bytes) entries."""
    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = 6 + 16 * len(entries)
    table = body = b""
    for width, height, bits, image in entries:
        table += struct.pack("<BBBBHHII", width % 256, height % 256, 0, 0, 1, bits, len(image), offset + len(body))
        body += image
    return header + table + body


def bitmap(width, height, bits, pixel, hidden=()):
    header = struct.pack("<IiiHHIIiiII", 40, width, height * 2, 1, bits, 0, 0, 0, 0, 0, 0)
    stride = ((width * bits + 31) // 32) * 4
    rows = b""
    for _y in range(height):
        line = b"".join(bytes(pixel[:bits // 8]) for _x in range(width))
        rows += line + bytes(stride - len(line))
    mask_stride = ((width + 31) // 32) * 4
    mask = b""
    for y in range(height - 1, -1, -1):  # Bottom-up, like the colour rows.
        line = bytearray(mask_stride)
        for x in range(width):
            if (x, y) in hidden:
                line[x // 8] |= 0x80 >> (x % 8)
        mask += bytes(line)
    return header + rows + mask


small = bitmap(2, 2, 32, (255, 0, 0, 128))  # Blue at half opacity (BGRA).
large = bitmap(4, 4, 24, (0, 255, 0), hidden={(0, 0)})  # Green, top-left pixel masked out.
width, height, rows = raster.decode(ico([(2, 2, 32, small), (4, 4, 24, large)]))
results.check("ICO picks the largest image", (width, height) == (4, 4), (width, height))
results.check("24-bit ICO uses the mask", rows[0][0][3] == 0.0 and rows[0][1] == (0, 255, 0, 1.0), rows[0][:2])
width, height, rows = raster.decode(ico([(2, 2, 32, small)]))
results.check("32-bit ICO keeps alpha", rows[1][1] == (0, 0, 255, 128 / 255), rows[1][1])
embedded = png(3, 3, 6, [[9, 8, 7, 255] * 3] * 3)
results.check("ICO with embedded PNG", raster.decode(ico([(3, 3, 32, embedded)]))[2][2][2] == (9, 8, 7, 1.0))

# Scaling keeps the aspect ratio and centres the picture.
wide = raster.fit(40, 20, [[(200, 30, 30, 1.0)] * 40 for _ in range(20)], 16)
results.check("wide image centred vertically", wide[0][8][3] == 0.0 and wide[8][8][3] == 1.0
              and wide[8][8][:3] == (200, 30, 30), (wide[0][8], wide[8][8]))
half = raster.fit(2, 1, [[(255, 255, 255, 1.0), (0, 0, 0, 0.0)]], 1)
results.check("transparent pixels do not darken edges", half[0][0] == (255, 255, 255, 0.5), half)

# Import normalises to a 64 px PNG with a content name; the same picture is stored once.
source = folder / "logo.ico"
source.write_bytes(ico([(2, 2, 32, small)]))
icon_folder = folder / "icons"
name = raster.import_image(source, icon_folder)
results.check("own image label", item_icons.icon_label("file:" + name) == "Egen bild")
results.check("imported file name", item_icons.USER_FILE.fullmatch("file:" + name), name)
results.check("imported as 64 px", raster.decode(icon_folder / name)[:2] == (64, 64))
results.check("same picture stored once", raster.import_image(source, icon_folder) == name
              and len(list(icon_folder.iterdir())) == 1)

# Photos and other formats (Pillow): JPEG, BMP, GIF, WebP and TIFF become the same 64 px PNG icon.
from PIL import Image  # noqa: E402

formats = folder / "formats"
formats.mkdir()
photo = Image.new("RGB", (300, 150), (200, 40, 40))
for suffix, options in ((".jpg", {"quality": 95}), (".jpeg", {}), (".bmp", {}), (".gif", {}), (".webp", {}),
                        (".tiff", {})):
    path = formats / f"logo{suffix}"
    photo.save(path, **options)
    imported = raster.import_image(path, formats / "icons")
    width, height, pixels = raster.decode(formats / "icons" / imported)
    centre, corner = pixels[32][32], pixels[2][2]
    results.check(f"{suffix} becomes a 64 px icon", (width, height) == (64, 64)
                  and abs(centre[0] - 200) < 12 and centre[3] == 1.0 and corner[3] == 0.0, (centre, corner))
results.check("picker offers the photo formats", all(kind in raster.PICTURE_TYPES for kind in ("*.jpg", "*.jpeg", "*.bmp",
                                                                                               "*.gif", "*.webp")))

# A phone photo taken sideways is turned upright from its EXIF orientation.
tall = Image.new("RGB", (40, 80), (30, 30, 200))
exif = tall.getexif()
exif[0x0112] = 6  # Rotate 90 degrees to show.
tall.save(formats / "sideways.jpg", exif=exif.tobytes())
_w, _h, pixels = raster.decode(formats / "icons" / raster.import_image(formats / "sideways.jpg", formats / "icons"))
results.check("EXIF rotation applied (tall photo shown wide)", pixels[32][2][3] == 1.0 and pixels[2][32][3] == 0.0,
              (pixels[32][2], pixels[2][32]))

broken = formats / "broken.jpg"
broken.write_bytes(b"\xff\xd8\xff\xe0 not really a jpeg")
try:
    raster.import_image(broken, formats / "icons")
    results.check("broken JPEG gives a clear error", False, "no error")
except ValueError as error:
    results.check("broken JPEG gives a clear error", "JPEG" in str(error), error)

# Without Pillow, PNG and ICO still work with the built-in reader.
import sys  # noqa: E402

saved = {name: module for name, module in sys.modules.items() if name == "PIL" or name.startswith("PIL.")}
for module_name in saved:
    sys.modules[module_name] = None
try:
    plain = raster.import_image(source, formats / "plain")
    results.check("no Pillow: ICO still imports with the built-in reader",
                  raster.decode(formats / "plain" / plain)[:2] == (64, 64), plain)
finally:
    for module_name, module in saved.items():
        sys.modules[module_name] = module

# Transparent backgrounds: a logo on white gets a see-through background on request.
logo = Image.new("RGB", (160, 120), (255, 255, 255))
from PIL import ImageDraw  # noqa: E402

ImageDraw.Draw(logo).ellipse((20, 20, 140, 100), fill=(20, 60, 200))
logo.save(formats / "white.jpg", quality=95)
loaded = raster.load_picture(formats / "white.jpg")
results.check("one-coloured background found", raster.solid_background(*loaded) is not None)
results.check("photo-like picture has no solid background", raster.solid_background(
    *raster.load_picture(formats / "logo.jpg")) is None)
kept = raster.normalise(*loaded)
clear = raster.normalise(*loaded, transparent=True)
results.check("background kept unless asked", kept[30][2][3] == 1.0 and kept[30][2][0] > 240, kept[30][2])
corner_y = next(y for y in range(64) if any(pixel[3] for pixel in clear[y]))  # Top of the trimmed motif.
results.check("background removed when asked", clear[corner_y][0][3] == 0.0 and clear[corner_y + 1][1][3] == 0.0
              and clear[32][32][2] > 150 and clear[32][32][3] == 1.0, (clear[corner_y][0], clear[32][32]))
results.check("motif fills the width after removal", clear[32][0][3] > 0.5 or clear[32][1][3] > 0.0
              or any(clear[32][x][3] > 0.5 for x in range(3)), [clear[32][x] for x in range(3)])
results.check("transparent PNGs are left alone", raster.solid_background(*raster.decode(
    raster.PNG_SIGNATURE and icons._png([[(0, 0, 0, 0.0)] * 4] + [[(9, 9, 9, 1.0)] * 4] * 3))) is None)
flat = [[(200, 30, 30, 1.0)] * 20 for _ in range(10)]
results.check("a one-coloured picture is not a background", raster.solid_background(20, 10, flat) is None)

# Same size everywhere: empty edges are cut away, so a small logo with lots of space fills the box.
padded = [[(0, 0, 0, 0.0)] * 60 for _ in range(60)]
for y in range(25, 35):
    for x in range(20, 40):
        padded[y][x] = (10, 200, 10, 1.0)
width, height, rows = raster.trim(60, 60, padded)
results.check("trim cuts transparent edges", (width, height) == (20, 10), (width, height))
(icon_folder / "aaaaaaaaaaaa.png").write_bytes(icons._png(padded))
root_probe = tk.Tk()
root_probe.withdraw()
icons.set_user_icon_dir(icon_folder)
drawn = icons.IconSet(root_probe).get("file:aaaaaaaaaaaa.png", "#ffffff", size=16)
results.check("old padded picture drawn as wide as the box", drawn.get(1, 8)[1] > 100 and drawn.get(14, 8)[1] > 100
              and drawn.transparency_get(0, 8), (drawn.get(1, 8), drawn.get(14, 8)))
root_probe.destroy()
(icon_folder / "aaaaaaaaaaaa.png").unlink()

# Validation of saved names.
for bad in ("brand:exempel", "file:../settings.json", "file:abc.png", "unknown", None, 3):
    results.check(f"invalid icon {bad!r} rejected", not item_icons.valid_icon(bad))

# Drawing: badges, own images with a status dot, and a missing file as a warning icon.
root = tk.Tk()
root.withdraw()
icons.set_user_icon_dir(icon_folder)
icon_set = icons.IconSet(root)
plain = icon_set.get("file:" + name, "#ffffff", size=32)
dotted = icon_set.get("file:" + name, "#ffffff", size=32, badge="dot", badge_color="#3ddc97")
results.check("status dot drawn over own image", plain.get(28, 28) != dotted.get(28, 28),
              (plain.get(28, 28), dotted.get(28, 28)))
padded = icon_set.get("file:" + name, "#ffffff", size=16, pad=(0, 6))
results.check("padding beside a picture", (padded.width(), padded.height()) == (22, 16))
missing = icon_set.get("file:0123456789ab.png", "#ffffff", size=16)
results.check("missing file falls back to a warning icon", missing.width() == 16)
results.check("user images listed", item_icons.user_images() == ["file:" + name], item_icons.user_images())
root.destroy()
results.finish()
