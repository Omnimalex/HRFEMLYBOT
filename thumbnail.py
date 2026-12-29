"""1280x720 'Now Playing' card."""
import asyncio
import io
import os
import uuid

import aiohttp
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H = 1280, 720
RED = (255, 65, 85)
FONTS = (
    "font.ttf",  # drop your own bold font here
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)


def _font(size: int):
    for path in FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)
    except (TypeError, OSError):
        return ImageFont.load_default()


def _fit(draw, text: str, font, width: int) -> str:
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "...", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "..."


def _mask(size, radius):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *size), radius, fill=255)
    return mask


def _render(cover_bytes, title, duration, requested_by, up_next, out):
    try:
        cover = Image.open(io.BytesIO(cover_bytes)).convert("RGB")
    except Exception:
        cover = Image.new("RGB", (640, 640), (45, 30, 50))

    # Blurred, darkened background
    base = ImageOps.fit(cover, (W, H)).filter(ImageFilter.GaussianBlur(28)).convert("RGBA")
    base = Image.alpha_composite(base, Image.new("RGBA", (W, H), (0, 0, 0, 120)))

    # Glass card and bottom strip
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle((70, 75, 1210, 565), 36, fill=(255, 255, 255, 30),
                        outline=(*RED, 210), width=3)
    d.rectangle((0, 620, W, H), fill=(0, 0, 0, 165))
    base = Image.alpha_composite(base, layer)

    base.paste(ImageOps.fit(cover, (380, 380)), (125, 130), _mask((380, 380), 30))
    d = ImageDraw.Draw(base)

    # "NOW PLAYING" pill (dot is drawn, so any font works)
    d.rounded_rectangle((560, 140, 850, 192), 26, fill=RED)
    d.ellipse((584, 158, 600, 174), fill="white")
    d.text((614, 166), "NOW PLAYING", font=_font(25), fill="white", anchor="lm")

    big, small = _font(46), _font(28)
    d.text((560, 225), _fit(d, title, big, 600), font=big, fill="white")
    d.text((560, 310), f"Duration: {duration}", font=small, fill=(220, 220, 220))
    d.text((560, 356), _fit(d, f"Requested by: {requested_by}", small, 600),
           font=small, fill=(220, 220, 220))

    # Progress bar
    d.rounded_rectangle((560, 440, 1155, 450), 5, fill=(150, 150, 150))
    d.rounded_rectangle((560, 440, 700, 450), 5, fill=RED)
    d.ellipse((688, 433, 712, 457), fill="white")
    d.text((560, 470), "0:00", font=_font(22), fill="white")
    d.text((1155, 470), duration, font=_font(22), fill="white", anchor="ra")

    # Skip icon + up next
    for x in (72, 90):
        d.polygon([(x, 656), (x, 684), (x + 18, 670)], fill=RED)
    d.rectangle((110, 656, 115, 684), fill=RED)
    text = f"UP NEXT: {up_next}" if up_next else "Queue empty"
    d.text((135, 670), _fit(d, text, small, 1080), font=small, fill="white", anchor="lm")

    base.convert("RGB").save(out, "PNG")


async def make_thumbnail(track) -> str:
    data = b""
    if track.thumbnail_url:
        try:
            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(track.thumbnail_url) as resp:
                    if resp.status == 200:
                        data = await resp.read()
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass
    os.makedirs("downloads", exist_ok=True)
    out = f"downloads/thumb_{uuid.uuid4().hex}.png"
    await asyncio.to_thread(_render, data, track.title, track.duration,
                            track.requested_by, track.next_song, out)
    return out


def remove(path) -> None:
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass
