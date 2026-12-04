"""توليد بطاقات الأسئلة والألعاب بالصور."""
import io
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
    import arabic_reshaper
    from bidi.algorithm import get_display
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

BASE = Path(__file__).parent


def _fix_ar(text: str) -> str:
    if not PIL_AVAILABLE:
        return text
    return get_display(arabic_reshaper.reshape(text))


def _load_font(size: int):
    for candidate in ("font.ttf", "arial.ttf", "DejaVuSans.ttf"):
        path = BASE / candidate
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                pass
    return ImageFont.load_default()


def build_card(title: str, body: str, footer: str = "", accent=(88, 101, 242)):
    """ترجع discord.File أو None لو مكتبات الصور غير متوفرة."""
    if not PIL_AVAILABLE:
        return None
    import discord

    w, h = 840, 420
    img = Image.new("RGB", (w, h), (22, 24, 30))
    draw = ImageDraw.Draw(img)

    # إطار وبطاقة داخلية
    draw.rounded_rectangle([(14, 14), (w - 14, h - 14)], radius=26, outline=accent, width=4)
    draw.rounded_rectangle([(34, 34), (w - 34, 102)], radius=14, fill=accent)

    f_title = _load_font(34)
    f_body = _load_font(44)
    f_foot = _load_font(24)

    draw.text((w // 2, 68), _fix_ar(title), font=f_title, fill=(255, 255, 255), anchor="mm")

    lines = body.splitlines()[:4] or [body]
    step = 54
    start_y = (h // 2) - ((len(lines) - 1) * step) // 2 + 10
    for idx, line in enumerate(lines):
        draw.text((w // 2, start_y + idx * step), _fix_ar(line), font=f_body, fill=(245, 247, 250), anchor="mm")

    if footer:
        draw.text((w // 2, h - 42), _fix_ar(footer), font=f_foot, fill=(175, 182, 196), anchor="mm")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return discord.File(buf, filename="question_card.png")