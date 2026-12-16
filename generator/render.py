"""Motorul de desenare (Pillow).

Pentru un rând din CSV construiește imaginea finală:
  1. template-ul, cu ajustările aplicate (luminozitate, contrast, …);
  2. chenarul;
  3. straturile, în ordine (ultimul din listă e desenat deasupra).

Toate coordonatele din straturi sunt în pixeli ai template-ului. Parametrul `scale`
permite desenarea mai mică (previzualizare) sau mai mare (export la 200%).
"""
from __future__ import annotations

import math
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from . import fonts
from .model import Adjust, DrawLayer, ImageLayer, Project, TextLayer

LANCZOS = Image.Resampling.LANCZOS
BICUBIC = Image.Resampling.BICUBIC
PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
_RENDER_LOCK = threading.RLock()


# ---------------------------------------------------------------- câmpuri {COLOANA}
def lookup(row: Optional[dict], key: str):
    if not row:
        return None
    k = str(key).strip()
    if k in row:
        return row[k]
    lower = k.lower()
    for h, v in row.items():
        if h.lower() == lower:
            return v
    return None


def substitute(text: str, row: Optional[dict]) -> str:
    """Înlocuiește {COLOANA} cu valoarea din rând. Câmpurile necunoscute rămân scrise ca atare."""
    def repl(m):
        v = lookup(row, m.group(1))
        return m.group(0) if v is None else str(v)
    return PLACEHOLDER.sub(repl, str(text))


# ---------------------------------------------------------------- cutia unui strat (pentru selecție cu mouse-ul)
@dataclass
class Box:
    """Dreptunghiul unui strat, în pixeli de template, relativ la punctul (x, y) și înainte de rotație."""
    x: float
    y: float
    rot: float
    left: float
    top: float
    w: float
    h: float

    def to_local(self, px: float, py: float):
        dx, dy = px - self.x, py - self.y
        a = -math.radians(self.rot)
        return dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)

    def contains(self, px: float, py: float, pad: float = 0) -> bool:
        lx, ly = self.to_local(px, py)
        return (self.left - pad <= lx <= self.left + self.w + pad and
                self.top - pad <= ly <= self.top + self.h + pad)

    def corners(self, pad: float = 0) -> list:
        a = math.radians(self.rot)
        ca, sa = math.cos(a), math.sin(a)
        pts = [(self.left - pad, self.top - pad), (self.left + self.w + pad, self.top - pad),
               (self.left + self.w + pad, self.top + self.h + pad), (self.left - pad, self.top + self.h + pad)]
        return [(self.x + px * ca - py * sa, self.y + px * sa + py * ca) for px, py in pts]


# ---------------------------------------------------------------- utilitare
def rgba(color: str, alpha: float = 1.0) -> tuple:
    try:
        c = ImageColor.getrgb(color)
    except ValueError:
        c = (0, 0, 0)
    return (c[0], c[1], c[2], int(round(255 * max(0.0, min(1.0, alpha)))))


def paste(dst: Image.Image, src: Image.Image, x: float, y: float) -> None:
    """alpha_composite cu decupare: (x, y) poate fi negativ sau în afara imaginii."""
    x, y = int(round(x)), int(round(y))
    sx, sy = max(0, -x), max(0, -y)
    dx, dy = max(0, x), max(0, y)
    w = min(src.width - sx, dst.width - dx)
    h = min(src.height - sy, dst.height - dy)
    if w <= 0 or h <= 0:
        return
    dst.alpha_composite(src, dest=(dx, dy), source=(sx, sy, sx + w, sy + h))


def set_opacity(img: Image.Image, opacity: float) -> Image.Image:
    if opacity >= 1:
        return img
    a = img.getchannel("A").point(lambda v: int(v * max(0.0, opacity)))
    img.putalpha(a)
    return img


def place_rotated(dst: Image.Image, img: Image.Image, pivot: tuple, at: tuple, rotation: float) -> None:
    """Pune `img` pe `dst` astfel încât punctul `pivot` din img să ajungă în `at`, rotit cu `rotation` grade."""
    px, py = pivot
    if not rotation:
        paste(dst, img, at[0] - px, at[1] - py)
        return
    # mutăm pivotul în centrul unei imagini mai mari, ca rotația cu expand=True să-l păstreze în centru
    half_w = math.ceil(max(px, img.width - px))
    half_h = math.ceil(max(py, img.height - py))
    big = Image.new("RGBA", (2 * half_w, 2 * half_h), (0, 0, 0, 0))
    big.paste(img, (int(round(half_w - px)), int(round(half_h - py))))
    rot = big.rotate(-rotation, resample=BICUBIC, expand=True)
    paste(dst, rot, at[0] - rot.width / 2, at[1] - rot.height / 2)


def adjust_image(img: Image.Image, adj: Adjust, scale: float = 1.0) -> Image.Image:
    if adj.is_default():
        return img
    alpha = img.getchannel("A")
    rgb = img.convert("RGB")
    if adj.brightness != 100:
        rgb = ImageEnhance.Brightness(rgb).enhance(adj.brightness / 100)
    if adj.contrast != 100:
        rgb = ImageEnhance.Contrast(rgb).enhance(adj.contrast / 100)
    if adj.saturation != 100:
        rgb = ImageEnhance.Color(rgb).enhance(adj.saturation / 100)
    if adj.grayscale > 0:
        gray = ImageOps.grayscale(rgb).convert("RGB")
        rgb = Image.blend(rgb, gray, min(1.0, adj.grayscale / 100))
    if adj.blur > 0:
        rgb = rgb.filter(ImageFilter.GaussianBlur(adj.blur * scale))
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


def shape_mask(size: tuple, shape: str, radius: float) -> Image.Image:
    """Mască netedă (desenată de 4 ori mai mare și micșorată) pentru dreptunghi / colțuri rotunjite / cerc."""
    w, h = size
    if shape == "rect":
        return Image.new("L", size, 255)
    k = 4
    m = Image.new("L", (w * k, h * k), 0)
    d = ImageDraw.Draw(m)
    if shape == "circle":
        d.ellipse((0, 0, w * k - 1, h * k - 1), fill=255)
    else:
        r = max(0, min(radius, min(w, h) / 2)) * k
        d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r, fill=255)
    return m.resize(size, LANCZOS)


def shape_outline(size: tuple, shape: str, radius: float, width: float, color: str) -> Image.Image:
    """Chenarul formei, netezit, ca imagine RGBA transparentă."""
    w, h = size
    k = 4
    big = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    bw = max(1, int(round(width * k)))
    box = (0, 0, w * k - 1, h * k - 1)
    fill = rgba(color)
    if shape == "circle":
        d.ellipse(box, outline=fill, width=bw)
    elif shape == "rounded":
        r = max(0, min(radius, min(w, h) / 2)) * k
        d.rounded_rectangle(box, radius=r, outline=fill, width=bw)
    else:
        d.rectangle(box, outline=fill, width=bw)
    return big.resize(size, LANCZOS)


# ---------------------------------------------------------------- text
def wrap_lines(text: str, font, max_w: float) -> list:
    out = []
    for para in text.split("\n"):
        words = para.split()
        if not words:
            out.append("")
            continue
        line = ""
        for w in words:
            test = f"{line} {w}" if line else w
            if line and font.getlength(test) > max_w:
                out.append(line)
                line = w
            else:
                line = test
        out.append(line)
    return out


def layout_text(layer: TextLayer, row: Optional[dict], scale: float):
    text = substitute(layer.text, row)
    if layer.uppercase:
        text = text.upper()
    size = max(1.0, layer.size * scale)
    get = lambda s: fonts.get_font(layer.font, s, layer.bold, layer.italic, layer.font_file)
    font = get(size)
    max_w = layer.max_width * scale
    if max_w > 0 and layer.overflow == "wrap":
        lines = wrap_lines(text, font, max_w)
    else:
        lines = text.split("\n")
        if max_w > 0 and layer.overflow == "shrink":
            widest = lambda f: max((f.getlength(s) for s in lines), default=0)
            w = widest(font)
            if w > max_w:
                size = max(4.0, math.floor(size * max_w / w))
                font = get(size)
                while size > 4 and widest(font) > max_w:
                    size -= 1
                    font = get(size)
    widths = [font.getlength(s) for s in lines]
    return lines, widths, font, size, size * (layer.line_height or 1.2)


def draw_text_layer(canvas: Image.Image, layer: TextLayer, row: Optional[dict], scale: float) -> Box:
    lines, widths, font, size, lh = layout_text(layer, row, scale)
    n = len(lines)
    max_w = layer.max_width * scale
    block_w = max_w if (max_w > 0 and layer.overflow != "none") else max(1.0, max(widths, default=1.0))
    block_h = n * lh
    stroke = max(0, int(round(layer.stroke_width * scale)))
    shadow_off = layer.shadow_offset * scale if layer.shadow else 0
    shadow_blur = layer.shadow_blur * scale if layer.shadow else 0
    pad = math.ceil(stroke + 2 * shadow_blur + abs(shadow_off) + size * 0.6 + 2)

    # textul poate depăși cutia (nume lung fără lățime maximă), deci lățimea imaginii include rândurile reale
    real_w = max(block_w, max(widths, default=0))
    img_w = math.ceil(real_w + 2 * pad)
    img_h = math.ceil(block_h + 2 * pad)
    img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    extra = (real_w - block_w) / 2
    anchors = {"left": ("lm", pad + extra), "center": ("mm", pad + extra + block_w / 2), "right": ("rm", pad + extra + block_w)}
    anchor, ax = anchors.get(layer.align, anchors["center"])
    fill = rgba(layer.color)
    for i, line in enumerate(lines):
        cy = pad + (i + 0.5) * lh
        d.text((ax, cy), line, font=font, fill=fill, anchor=anchor,
               stroke_width=stroke, stroke_fill=rgba(layer.stroke_color) if stroke else None)

    if layer.shadow:
        alpha = img.getchannel("A")
        shadow = Image.new("RGBA", img.size, rgba(layer.shadow_color))
        shadow.putalpha(alpha)
        if shadow_blur > 0:
            shadow = shadow.filter(ImageFilter.GaussianBlur(shadow_blur / 2))
        combined = Image.new("RGBA", img.size, (0, 0, 0, 0))
        paste(combined, shadow, shadow_off, shadow_off)
        combined.alpha_composite(img)
        img = combined

    img = set_opacity(img, layer.opacity)
    pivot = (ax, pad + block_h / 2)
    place_rotated(canvas, img, pivot, (layer.x * scale, layer.y * scale), layer.rotation)

    left = {"left": 0.0, "right": -block_w}.get(layer.align, -block_w / 2)
    return Box(layer.x, layer.y, layer.rotation or 0, left / scale, -block_h / 2 / scale, block_w / scale, block_h / scale)


# ---------------------------------------------------------------- pozele din CSV
def find_photo(project: Project, value) -> Optional[Image.Image]:
    """Poza încărcată al cărei nume se potrivește cu valoarea din tabel.

    Se compară fără extensie și fără litere mari/mici, deci „ana.jpg”, „Ana.PNG” și „ana”
    găsesc toate fișierul ana.png. Poate fi și un nume întreg: „Popescu Ana” → „Popescu Ana.jpg”."""
    if not value:
        return None
    for k in project.asset_keys(value):
        if k in project.assets:
            return project.assets[k]
    return None


def photo_report(project: Project, column: str):
    """(câte rânduri au poza găsită, câte rânduri sunt, valorile pentru care lipsește poza)."""
    missing = []
    for row in project.rows:
        value = lookup(row, column)
        if find_photo(project, value) is None:
            missing.append(str(value or "(gol)"))
    return len(project.rows) - len(missing), len(project.rows), missing


# ---------------------------------------------------------------- desen cu pensula
def draw_strokes(canvas: Image.Image, layer: DrawLayer, scale: float) -> Optional[Box]:
    """Desenează liniile unui DrawLayer. Întoarce None dacă desenul e încă gol."""
    bounds = layer.bounds()
    if bounds is None:
        return None
    left, top, right, bottom = bounds
    w = max(1, math.ceil((right - left) * scale))
    h = max(1, math.ceil((bottom - top) * scale))
    # desenăm de k ori mai mare și micșorăm, ca marginile liniilor să fie netede (ImageDraw nu face antialiasing)
    k = 3
    while k > 1 and w * h * k * k > 36_000_000:
        k -= 1
    img = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = scale * k
    for st in layer.strokes:
        pts = st["points"]
        xy = [((pts[i] - left) * f, (pts[i + 1] - top) * f) for i in range(0, len(pts) - 1, 2)]
        width = max(1.0, st["width"] * f)
        color = rgba(st["color"])
        if len(xy) > 1:
            d.line(xy, fill=color, width=int(round(width)), joint="curve")  # joint="curve": colțuri rotunjite
        r = width / 2
        for cx, cy in (xy[0], xy[-1]):  # capete rotunde (și un punct, dacă linia are un singur punct)
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
    if k > 1:
        img = img.resize((w, h), LANCZOS)
    img = set_opacity(img, layer.opacity)
    paste(canvas, img, (layer.x + left) * scale, (layer.y + top) * scale)
    return Box(layer.x, layer.y, 0, left, top, right - left, bottom - top)


# ---------------------------------------------------------------- imagini
class Renderer:
    """Desenează proiectul. Păstrează în memorie (cache) template-ul ajustat și pozele redimensionate,
    ca previzualizarea să rămână rapidă când muți elementele cu mouse-ul."""

    def __init__(self):
        self._base_key = None
        self._base = None
        self._tiles: OrderedDict = OrderedDict()

    def base(self, project: Project, scale: float) -> Image.Image:
        tpl = project.template
        key = (id(tpl), tpl.size, project.adjust.key(), round(scale, 4), project.border_width, project.border_color)
        if key != self._base_key:
            w = max(1, int(round(tpl.width * scale)))
            h = max(1, int(round(tpl.height * scale)))
            img = tpl.convert("RGBA")
            if (w, h) != img.size:
                img = img.resize((w, h), LANCZOS)
            img = adjust_image(img, project.adjust, scale)
            if project.border_width > 0:
                bw = max(1, int(round(project.border_width * scale)))
                ImageDraw.Draw(img).rectangle((0, 0, w - 1, h - 1), outline=rgba(project.border_color), width=bw)
            self._base_key, self._base = key, img
        return self._base

    def _fitted(self, img: Image.Image, size: tuple, fit: str) -> Image.Image:
        key = (id(img), size, fit)
        tile = self._tiles.get(key)
        if tile is None:
            src = img.convert("RGBA")
            if fit == "contain":
                inner = ImageOps.contain(src, size, LANCZOS)
                tile = Image.new("RGBA", size, (0, 0, 0, 0))
                tile.paste(inner, ((size[0] - inner.width) // 2, (size[1] - inner.height) // 2))
            elif fit == "stretch":
                tile = src.resize(size, LANCZOS)
            else:
                tile = ImageOps.fit(src, size, LANCZOS)
            self._tiles[key] = tile
            if len(self._tiles) > 64:
                self._tiles.popitem(last=False)
        else:
            self._tiles.move_to_end(key)
        return tile.copy()

    @staticmethod
    def layer_source(project: Project, layer: ImageLayer, row: Optional[dict]) -> Optional[Image.Image]:
        if layer.source != "column":
            return layer.image
        return find_photo(project, lookup(row, layer.column))

    def draw_image_layer(self, canvas, project, layer: ImageLayer, row, scale, preview) -> Box:
        w = max(1, int(round(layer.w * scale)))
        h = max(1, int(round(layer.h * scale)))
        src = self.layer_source(project, layer, row)
        if src is not None:
            tile = self._fitted(src, (w, h), layer.fit)
        else:
            tile = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            if preview:
                d = ImageDraw.Draw(tile)
                d.rectangle((0, 0, w - 1, h - 1), fill=(226, 232, 240, 215))
                if layer.source == "column":
                    v = lookup(row, layer.column)
                    label = f"lipsește:\n{v}" if v else "{" + (layer.column or "?") + "}"
                else:
                    label = "imagine"
                # textul se micșorează până încape în element (în cerc, spațiul util e mai mic)
                room = (0.62 if layer.shape == "circle" else 0.85) * min(w, h * 2)
                size = max(6, min(w, h) / 9)
                font = fonts.get_font(fonts.default_family(), size)
                while size > 6 and max(font.getlength(s) for s in label.split("\n")) > room:
                    size -= 1
                    font = fonts.get_font(fonts.default_family(), size)
                d.multiline_text((w / 2, h / 2), label, font=font, fill=(71, 85, 105, 255),
                                 anchor="mm", align="center", spacing=size * 0.25)

        if layer.shape != "rect":
            mask = shape_mask((w, h), layer.shape, layer.radius * scale)
            tile.putalpha(ImageChops.multiply(tile.getchannel("A"), mask))
        if layer.border_width > 0:
            tile.alpha_composite(shape_outline((w, h), layer.shape, layer.radius * scale,
                                               layer.border_width * scale, layer.border_color))
        tile = set_opacity(tile, layer.opacity)
        place_rotated(canvas, tile, (w / 2, h / 2), (layer.x * scale, layer.y * scale), layer.rotation)
        return Box(layer.x, layer.y, layer.rotation or 0, -layer.w / 2, -layer.h / 2, layer.w, layer.h)

    def render(self, project: Project, row: Optional[dict], scale: float = 1.0, preview: bool = False):
        """Întoarce (imaginea RGBA, {id strat: Box})."""
        if project.template is None:
            raise ValueError("Nu există niciun template.")
        # fonturile FreeType sunt folosite în comun și de previzualizare, și de exportul din fundal
        with _RENDER_LOCK:
            return self._render(project, row, scale, preview)

    def _render(self, project: Project, row: Optional[dict], scale: float, preview: bool):
        canvas = self.base(project, scale).copy()
        boxes = {}
        for layer in project.layers:
            if layer.hidden:
                continue
            if isinstance(layer, TextLayer):
                boxes[layer.id] = draw_text_layer(canvas, layer, row, scale)
            elif isinstance(layer, DrawLayer):
                box = draw_strokes(canvas, layer, scale)
                if box is not None:  # un desen gol nu are cutie, deci nu poate fi selectat cu mouse-ul
                    boxes[layer.id] = box
            else:
                boxes[layer.id] = self.draw_image_layer(canvas, project, layer, row, scale, preview)
        return canvas, boxes
