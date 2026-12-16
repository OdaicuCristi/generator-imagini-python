"""Proiectul de exemplu: o diplomă, 5 studenți și câte o poză pentru fiecare.

Pozele sunt în folderul `exemplu_poze` (de lângă `main.py`). Nu sunt fotografii reale, ci
„avatare” cu inițiale, desenate de `demo_photo`. Coloana FOTO din tabel spune ce poză are fiecare rând.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from . import fonts
from .csvdata import parse_csv_text
from .model import Project, TextLayer

DEMO_CSV = """NUME;NOTA;DISCIPLINA;FOTO
Popescu Ana;10;Introducere în programare;ana.png
Ionescu Mihai;9;Introducere în programare;mihai.png
Dumitrescu Ștefan-Alexandru;8;Introducere în programare;stefan.png
Georgescu Ioana;10;Introducere în programare;ioana.png
Marinescu Radu;7;Introducere în programare;radu.png
"""

PHOTOS_DIR = Path(__file__).resolve().parent.parent / "exemplu_poze"
# numele fișierului, inițialele și culoarea fiecărui avatar
PHOTOS = [("ana.png", "PA", "#e11d48"), ("mihai.png", "IM", "#2563eb"), ("stefan.png", "DȘ", "#16a34a"),
          ("ioana.png", "GI", "#9333ea"), ("radu.png", "MR", "#ea580c")]

SERIF = "Georgia"


def _serif() -> str:
    fams = fonts.available_families()
    for f in ("Georgia", "Times New Roman", "DejaVu Serif", "Liberation Serif"):
        if f in fams:
            return f
    return fonts.default_family()


def demo_template() -> Image.Image:
    W, H = 1600, 1130
    img = Image.new("RGBA", (W, H))
    # fundal în degradeu, de la crem deschis la bej
    top, bottom = (255, 250, 240), (241, 230, 207)
    grad = Image.linear_gradient("L").resize((W, H))
    img = Image.composite(Image.new("RGBA", (W, H), bottom + (255,)), Image.new("RGBA", (W, H), top + (255,)), grad)
    d = ImageDraw.Draw(img)
    gold, brown, dark = (176, 141, 87, 255), (122, 92, 46, 255), (91, 74, 51, 255)
    d.rectangle((40, 40, W - 41, H - 41), outline=gold, width=14)
    d.rectangle((72, 72, W - 73, H - 73), outline=gold, width=3)
    for x, y in ((72, 72), (W - 72, 72), (72, H - 72), (W - 72, H - 72)):
        d.ellipse((x - 16, y - 16, x + 16, y + 16), fill=gold)

    family = _serif()
    d.text((W / 2, 200), "DIPLOMĂ", font=fonts.get_font(family, 120, bold=True), fill=brown, anchor="mm")
    d.text((W / 2, 385), "se acordă", font=fonts.get_font(family, 40, italic=True), fill=dark, anchor="mm")
    d.line((380, 570, W - 380, 570), fill=gold, width=2)

    small = fonts.get_font(family, 30)
    for x, label in ((420, "Decan"), (W - 420, "Secretar")):
        d.line((x - 150, 950, x + 150, 950), fill=gold, width=2)
        d.text((x, 985), label, font=small, fill=dark, anchor="mm")

    # sigiliul: o culoare semitransparentă trebuie desenată pe un strat separat și apoi
    # combinată (alpha_composite); desenată direct, ar înlocui pixelii și ar face o „gaură” transparentă
    seal = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(seal).ellipse((W / 2 - 85, 865, W / 2 + 85, 1035), fill=(176, 141, 87, 46), outline=gold, width=4)
    img.alpha_composite(seal)
    d = ImageDraw.Draw(img)
    d.text((W / 2, 950), "2026", font=fonts.get_font(family, 26, bold=True), fill=brown, anchor="mm")
    return img


def demo_photo(initials: str, color: str, size: int = 400) -> Image.Image:
    """Un avatar: cerc de culoare în degradeu, cu inițialele în mijloc."""
    from PIL import ImageColor
    r, g, b = ImageColor.getrgb(color)
    light = tuple(min(255, int(c + (255 - c) * 0.45)) for c in (r, g, b))
    grad = Image.linear_gradient("L").resize((size, size))
    img = Image.composite(Image.new("RGBA", (size, size), (r, g, b, 255)),
                          Image.new("RGBA", (size, size), light + (255,)), grad)
    d = ImageDraw.Draw(img)
    font = fonts.get_font(fonts.default_family(), size * 0.36, bold=True)
    d.text((size / 2, size / 2), initials, font=font, fill="white", anchor="mm")
    return img


def ensure_demo_photos() -> list:
    """Creează pozele de exemplu dacă lipsesc și întoarce căile lor."""
    PHOTOS_DIR.mkdir(exist_ok=True)
    paths = []
    for name, initials, color in PHOTOS:
        path = PHOTOS_DIR / name
        if not path.exists():
            demo_photo(initials, color).save(path)
        paths.append(path)
    return paths


def demo_project() -> Project:
    family = _serif()
    data = parse_csv_text(DEMO_CSV)
    p = Project(template=demo_template(), template_name="diplomă (exemplu)")
    p.headers, p.rows, p.delimiter, p.csv_name = data.headers, data.rows, data.delimiter, "exemplu.csv"
    p.export.pattern = "diploma_{NUME}"
    try:  # pozele sunt doar pentru încercarea elementului „Poză din CSV”; fără ele exemplul merge oricum
        for path in ensure_demo_photos():
            p.add_asset(path)
    except OSError:
        pass
    p.layers = [
        TextLayer(text="{NUME}", x=800, y=500, font=family, size=88, bold=True, italic=True,
                  color="#2b2118", max_width=1000, overflow="shrink"),
        TextLayer(text="pentru rezultatele obținute la disciplina {DISCIPLINA}", x=800, y=700, font=family,
                  size=38, italic=True, color="#5b4a33", max_width=1300, overflow="shrink"),
        TextLayer(text="Nota {NOTA}", x=800, y=800, font=family, size=56, bold=True, color="#9a3412"),
    ]
    return p
