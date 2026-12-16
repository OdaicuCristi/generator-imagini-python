"""Șabloane gata făcute: pentru fiecare, imaginea template, tabelul CSV și elementele așezate.

Toate imaginile sunt desenate aici, cu Pillow (nu sunt fișiere descărcate), iar datele din tabele
sunt inventate. Un șablon se deschide din aplicație (butonul „Exemplu”) sau se pot scrie
fișierele lui (template.png + date.csv) în folderul `sabloane/`:

    python -m generator.sabloane
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, ImageColor, ImageDraw

from . import fonts
from .csvdata import parse_csv_text, write_csv
from .demo import demo_project, ensure_demo_photos
from .model import ImageLayer, Project, TextLayer


# ---------------------------------------------------------------- utilitare de desen
def _family(*names: str) -> str:
    """Primul font din listă care există pe calculator."""
    fams = fonts.available_families()
    return next((n for n in names if n in fams), fonts.default_family())


def sans() -> str:
    return _family("Segoe UI", "Arial", "DejaVu Sans", "Liberation Sans")


def serif() -> str:
    return _family("Georgia", "Palatino Linotype", "Times New Roman", "DejaVu Serif", "Liberation Serif")


def font(family: str, size: float, bold=False, italic=False):
    return fonts.get_font(family, size, bold, italic)


def rgb(color: str) -> tuple:
    return ImageColor.getrgb(color)[:3]


def gradient(w: int, h: int, top: str, bottom: str, horizontal: bool = False) -> Image.Image:
    """Un degradeu între două culori (de sus în jos sau de la stânga la dreapta)."""
    mask = Image.linear_gradient("L").resize((w, h))
    if horizontal:
        mask = mask.transpose(Image.Transpose.ROTATE_90).resize((w, h))
    return Image.composite(Image.new("RGBA", (w, h), bottom), Image.new("RGBA", (w, h), top), mask)


def overlay(img: Image.Image, draw_fn) -> None:
    """Desenează forme semitransparente pe un strat separat, apoi le combină cu imaginea.
    (Desenate direct, culorile semitransparente ar înlocui pixelii în loc să se amestece.)"""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer))
    img.alpha_composite(layer)


def spaced(d: ImageDraw.ImageDraw, center: tuple, text: str, fnt, fill, spacing: float) -> None:
    """Text cu spațiu între litere (aspect de titlu), centrat în `center`."""
    widths = [fnt.getlength(c) for c in text]
    total = sum(widths) + spacing * (len(text) - 1)
    x = center[0] - total / 2
    for c, w in zip(text, widths):
        d.text((x, center[1]), c, font=fnt, fill=fill, anchor="lm")
        x += w + spacing


def project(template: Image.Image, name: str, csv_text: str, csv_name: str, pattern: str, layers: list) -> Project:
    data = parse_csv_text(csv_text)
    p = Project(template=template, template_name=name)
    p.headers, p.rows, p.delimiter, p.csv_name = data.headers, data.rows, data.delimiter, csv_name
    p.export.pattern = pattern
    p.layers = layers
    return p


# ---------------------------------------------------------------- 1. ecuson (badge) pentru un eveniment
ECUSON_CSV = """NUME;ROL;FACULTATE;FOTO
Popescu Ana;Participant;Facultatea de Informatică;ana.png
Ionescu Mihai;Voluntar;Facultatea de Matematică;mihai.png
Dumitrescu Ștefan-Alexandru;Speaker;Facultatea de Automatică și Calculatoare;stefan.png
Georgescu Ioana;Organizator;Facultatea de Informatică;ioana.png
Marinescu Radu;Participant;Facultatea de Electronică;radu.png
"""


def ecuson_template() -> Image.Image:
    W, H = 900, 1300
    img = Image.new("RGBA", (W, H), "#ffffff")
    img.paste(gradient(W, 380, "#4338ca", "#7c3aed", horizontal=True), (0, 0))
    overlay(img, lambda d: (d.ellipse((620, -160, 1060, 280), fill=(255, 255, 255, 28)),
                            d.ellipse((-140, 210, 200, 550), fill=(255, 255, 255, 20))))
    d = ImageDraw.Draw(img)
    f = sans()
    # orificiul pentru șnur
    d.rounded_rectangle((W / 2 - 70, 36, W / 2 + 70, 60), radius=12, fill=(255, 255, 255, 230))
    spaced(d, (W / 2, 125), "CONFERINȚA STUDENȚILOR", font(f, 40, bold=True), "white", 3)
    d.text((W / 2, 185), "ediția 2026", font=font(f, 30), fill=(224, 220, 255, 255), anchor="mm")
    # „pastila” pe care stă rolul
    d.rounded_rectangle((W / 2 - 210, 742, W / 2 + 210, 806), radius=32, fill="#ede9fe")
    # cod de bare decorativ (aceleași linii de fiecare dată, datorită seed-ului)
    d.text((W / 2, 1000), "15 – 17 mai 2026", font=font(f, 30, bold=True), fill="#6b7280", anchor="mm")
    rnd = random.Random(7)
    x = 250
    while x < W - 250:
        w = rnd.choice((3, 3, 5, 8))
        d.rectangle((x, 1060, x + w, 1170), fill="#1f2937")
        x += w + rnd.choice((4, 6, 9))
    d.rectangle((0, H - 40, W, H), fill="#4338ca")
    return img


def ecuson_project() -> Project:
    f = sans()
    p = project(ecuson_template(), "ecuson (șablon)", ECUSON_CSV, "ecusoane.csv", "ecuson_{NUME}", [
        ImageLayer(source="column", column="FOTO", x=450, y=440, w=300, h=300, shape="circle",
                   border_width=10, border_color="#ffffff"),
        TextLayer(text="{NUME}", x=450, y=670, font=f, size=58, bold=True, color="#111827",
                  max_width=780, overflow="shrink"),
        TextLayer(text="{ROL}", x=450, y=774, font=f, size=30, bold=True, uppercase=True, color="#5b21b6"),
        TextLayer(text="{FACULTATE}", x=450, y=880, font=f, size=30, color="#4b5563",
                  max_width=760, overflow="wrap", line_height=1.25),
    ])
    for path in ensure_demo_photos():
        p.add_asset(path)
    return p


# ---------------------------------------------------------------- 2. invitație
INVITATIE_CSV = """NUME;EVENIMENT;DATA;LOC
Ana;Balul Bobocilor;14 noiembrie 2026;Aula Magna
Mihai;Gala Absolvenților;3 iulie 2026;Sala Mare a Teatrului
Ioana;Seara de Jazz;20 martie 2026;Clubul Studenților
Radu;Concertul de Crăciun;18 decembrie 2026;Catedrala Mică
Elena;Târgul de Cariere;9 aprilie 2026;Pavilionul Central
"""

GOLD = "#e9c46a"


def invitatie_template() -> Image.Image:
    W, H = 1600, 1000
    img = gradient(W, H, "#0f172a", "#1e293b")
    rnd = random.Random(3)
    overlay(img, lambda d: [d.ellipse((x - r, y - r, x + r, y + r), fill=(233, 196, 106, a))
                            for x, y, r, a in ((rnd.randint(80, W - 80), rnd.randint(80, H - 80),
                                                rnd.choice((1, 2, 2, 3)), rnd.randint(60, 160)) for _ in range(140))])
    d = ImageDraw.Draw(img)
    gold = rgb(GOLD)
    d.rectangle((50, 50, W - 51, H - 51), outline=gold, width=3)
    overlay(img, lambda o: o.rectangle((66, 66, W - 67, H - 67), outline=gold + (120,), width=1))
    d = ImageDraw.Draw(img)
    for x, y in ((50, 50), (W - 51, 50), (50, H - 51), (W - 51, H - 51)):  # romburi în colțuri
        d.polygon([(x, y - 16), (x + 16, y), (x, y + 16), (x - 16, y)], fill=gold)
    sf = serif()
    spaced(d, (W / 2, 165), "INVITAȚIE", font(sf, 44, bold=True), gold, 14)
    d.line((W / 2 - 120, 215, W / 2 + 120, 215), fill=gold, width=2)
    d.text((W / 2, 425), "te invităm cu drag la", font=font(sf, 36, italic=True), fill="#cbd5e1", anchor="mm")
    d.text((W / 2, 850), "Te așteptăm!", font=font(sf, 38, italic=True), fill=gold, anchor="mm")
    return img


def invitatie_project() -> Project:
    sf = serif()
    return project(invitatie_template(), "invitație (șablon)", INVITATIE_CSV, "invitatii.csv", "invitatie_{NUME}", [
        TextLayer(text="Dragă {NUME},", x=800, y=320, font=sf, size=60, italic=True, color="#f8fafc"),
        TextLayer(text="{EVENIMENT}", x=800, y=540, font=sf, size=92, bold=True, color=GOLD,
                  max_width=1300, overflow="shrink"),
        TextLayer(text="{DATA}   ·   {LOC}", x=800, y=680, font=sf, size=40, color="#e2e8f0",
                  max_width=1300, overflow="shrink"),
    ])


# ---------------------------------------------------------------- 3. certificat de participare
CERTIFICAT_CSV = """NUME;ATELIER;ORE;DATA
Popescu Ana;Programare în Python;12;15 mai 2026
Ionescu Mihai;Design grafic pentru începători;8;22 mai 2026
Dumitrescu Ștefan-Alexandru;Robotică și Arduino;16;29 mai 2026
Georgescu Ioana;Fotografie digitală;6;5 iunie 2026
Marinescu Radu;Baze de date SQL;10;12 iunie 2026
"""
TEAL = "#0f766e"


def certificat_template() -> Image.Image:
    W, H = 1600, 1130
    img = Image.new("RGBA", (W, H), "#ffffff")
    img.paste(gradient(380, H, "#115e59", "#14b8a6"), (0, 0))
    overlay(img, lambda d: (d.ellipse((-160, 700, 380, 1240), fill=(255, 255, 255, 30)),
                            d.ellipse((150, 80, 470, 400), fill=(255, 255, 255, 22)),
                            d.ellipse((40, 420, 200, 580), outline=(255, 255, 255, 70), width=4),
                            # colțul din dreapta-sus, discret
                            d.polygon([(W, 0), (W - 260, 0), (W, 260)], fill=(20, 184, 166, 40))))
    d = ImageDraw.Draw(img)
    f = sans()
    d.text((190, 960), "2026", font=font(f, 64, bold=True), fill="white", anchor="mm")
    d.text((190, 1020), "ATELIERE PRACTICE", font=font(f, 22, bold=True), fill=(220, 255, 250, 255), anchor="mm")
    cx = 380 + (W - 380) / 2
    spaced(d, (cx, 220), "CERTIFICAT", font(f, 92, bold=True), "#0f172a", 10)
    spaced(d, (cx, 305), "DE PARTICIPARE", font(f, 32, bold=True), TEAL, 8)
    d.line((cx - 90, 350, cx + 90, 350), fill="#14b8a6", width=4)
    d.text((cx, 440), "Se certifică faptul că", font=font(f, 32), fill="#6b7280", anchor="mm")
    d.text((cx, 640), "a participat la atelierul", font=font(f, 32), fill="#6b7280", anchor="mm")
    d.line((cx - 210, 960, cx + 210, 960), fill="#9ca3af", width=2)
    d.text((cx, 995), "Coordonator", font=font(f, 28), fill="#6b7280", anchor="mm")
    return img


def certificat_project() -> Project:
    f = sans()
    return project(certificat_template(), "certificat (șablon)", CERTIFICAT_CSV, "certificate.csv",
                   "certificat_{NUME}", [
        TextLayer(text="{NUME}", x=990, y=540, font=f, size=76, bold=True, color="#0f172a",
                  max_width=960, overflow="shrink"),
        TextLayer(text="{ATELIER}", x=990, y=720, font=f, size=50, bold=True, color=TEAL,
                  max_width=960, overflow="shrink"),
        TextLayer(text="{ORE} ore  ·  {DATA}", x=990, y=800, font=f, size=34, color="#374151"),
    ])


# ---------------------------------------------------------------- 4. carte de vizită
VIZITA_CSV = """NUME;FUNCTIE;TELEFON;EMAIL;ORAS
Ana Popescu;Designer grafic;0712 345 001;ana.popescu@exemplu.ro;Iași
Mihai Ionescu;Programator;0712 345 002;mihai.ionescu@exemplu.ro;Cluj-Napoca
Ioana Georgescu;Manager de proiect;0712 345 003;ioana.georgescu@exemplu.ro;București
Radu Marinescu;Fotograf;0712 345 004;radu.marinescu@exemplu.ro;Timișoara
Elena Stan;Specialist marketing;0712 345 005;elena.stan@exemplu.ro;Brașov
"""
ORANGE = "#f97316"


def vizita_template() -> Image.Image:
    W, H = 1050, 600
    img = Image.new("RGBA", (W, H), "#ffffff")
    img.paste(gradient(360, H, "#111827", "#1f2937"), (0, 0))
    overlay(img, lambda d: (d.ellipse((70, 140, 250, 320), fill=(249, 115, 22, 255)),
                            d.ellipse((160, 200, 290, 330), fill=(251, 191, 36, 215)),
                            d.ellipse((92, 268, 142, 318), fill=(255, 255, 255, 235))))
    d = ImageDraw.Draw(img)
    f = sans()
    d.text((180, 450), "ATELIER DIGITAL", font=font(f, 24, bold=True), fill="white", anchor="mm")
    d.text((180, 486), "design · web · foto", font=font(f, 18), fill="#9ca3af", anchor="mm")
    d.rectangle((360, 0, 372, H), fill=ORANGE)
    d.line((430, 300, W - 60, 300), fill="#e5e7eb", width=2)
    for y in (370, 425, 480):  # punctele din dreptul telefonului, e-mailului și orașului
        d.ellipse((430, y - 7, 444, y + 7), fill=ORANGE)
    return img


def vizita_project() -> Project:
    f = sans()
    common = dict(font=f, align="left")
    return project(vizita_template(), "carte de vizită (șablon)", VIZITA_CSV, "carti_vizita.csv", "vizita_{NUME}", [
        TextLayer(text="{NUME}", x=430, y=185, size=54, bold=True, color="#111827",
                  max_width=560, overflow="shrink", **common),
        TextLayer(text="{FUNCTIE}", x=430, y=250, size=30, color=ORANGE, **common),
        TextLayer(text="{TELEFON}", x=465, y=370, size=26, color="#374151", **common),
        TextLayer(text="{EMAIL}", x=465, y=425, size=26, color="#374151", max_width=540, overflow="shrink", **common),
        TextLayer(text="{ORAS}", x=465, y=480, size=26, color="#374151", **common),
    ])


# ---------------------------------------------------------------- 5. felicitare de ziua de naștere
FELICITARE_CSV = """NUME;VARSTA;MESAJ
Ana;20;Un an plin de bucurii și examene luate din prima!
Mihai;21;Multă sănătate, prieteni buni și vacanțe lungi!
Ioana;19;Să râzi mult și să-ți îndeplinești toate visele!
Radu;22;Un an nou cu aventuri, succes și cafea bună!
Elena;20;Să fii mereu la fel de veselă și curajoasă!
"""
ROSE = "#be123c"


def felicitare_template() -> Image.Image:
    W, H = 1200, 1200
    img = gradient(W, H, "#fff1f2", "#ffe4e6")
    rnd = random.Random(11)
    colors = [(244, 63, 94), (251, 191, 36), (59, 130, 246), (16, 185, 129), (168, 85, 247)]

    def confetti(d):
        for _ in range(170):
            x, y = rnd.randint(0, W), rnd.randint(0, H)
            if 180 < y < 1100 and 150 < x < 1050:  # lăsăm mijlocul liber, pentru text
                continue
            c = rnd.choice(colors) + (rnd.randint(150, 230),)
            s = rnd.randint(6, 14)
            if rnd.random() < .5:
                d.ellipse((x - s / 2, y - s / 2, x + s / 2, y + s / 2), fill=c)
            else:
                a = rnd.uniform(0, math.pi)
                dx, dy = math.cos(a) * s, math.sin(a) * s
                d.line((x - dx, y - dy, x + dx, y + dy), fill=c, width=6)
    overlay(img, confetti)
    d = ImageDraw.Draw(img)
    sf = serif()
    d.text((W / 2, 300), "La mulți ani,", font=font(sf, 96, italic=True), fill=ROSE, anchor="mm")
    d.ellipse((W / 2 - 150, 620, W / 2 + 150, 920), fill="#fb7185")
    d.ellipse((W / 2 - 132, 638, W / 2 + 132, 902), outline="#fecdd3", width=3)
    d.text((W / 2, 848), "de ani", font=font(sans(), 34, bold=True), fill="white", anchor="mm")
    return img


def felicitare_project() -> Project:
    sf = serif()
    return project(felicitare_template(), "felicitare (șablon)", FELICITARE_CSV, "felicitari.csv",
                   "felicitare_{NUME}", [
        TextLayer(text="{NUME}!", x=600, y=455, font=sf, size=120, bold=True, color="#881337",
                  max_width=1000, overflow="shrink"),
        TextLayer(text="{VARSTA}", x=600, y=745, font=sans(), size=140, bold=True, color="#ffffff"),
        TextLayer(text="{MESAJ}", x=600, y=1015, font=sf, size=40, italic=True, color="#9f1239",
                  max_width=980, overflow="wrap", line_height=1.3),
    ])


# ---------------------------------------------------------------- lista șabloanelor
@dataclass
class Sablon:
    key: str            # numele folderului din sabloane/
    title: str          # numele din meniul „Exemplu”
    description: str
    make: Callable[[], Project]


SABLOANE = [
    Sablon("diploma", "Diplomă", "o diplomă pentru 5 studenți", demo_project),
    Sablon("ecuson", "Ecuson pentru eveniment", "nume, rol, facultate și poză din CSV", ecuson_project),
    Sablon("invitatie", "Invitație", "eveniment, dată și loc", invitatie_project),
    Sablon("certificat", "Certificat de participare", "atelier, număr de ore și dată", certificat_project),
    Sablon("carte_vizita", "Carte de vizită", "nume, funcție, telefon, e-mail, oraș", vizita_project),
    Sablon("felicitare", "Felicitare de ziua de naștere", "nume, vârstă și un mesaj", felicitare_project),
]


def get(key: str) -> Sablon:
    return next(s for s in SABLOANE if s.key == key)


def write_files(folder) -> list:
    """Scrie pentru fiecare șablon: <folder>/<key>/template.png și date.csv. Întoarce folderele create."""
    out = []
    for s in SABLOANE:
        p = s.make()
        d = Path(folder) / s.key
        d.mkdir(parents=True, exist_ok=True)
        p.template.save(d / "template.png", optimize=True)
        write_csv(d / "date.csv", p.headers, p.rows, ";")
        out.append(d)
    return out


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent / "sabloane"
    for d in write_files(root):
        print("scris:", d)
