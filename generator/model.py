"""Modelul de date: straturi (texte, imagini), ajustări, setări de export și proiectul întreg.

Un proiect se poate salva într-un fișier JSON. Template-ul și imaginile fixe sunt incluse
în fișier (PNG codat base64), ca proiectul să poată fi mutat pe alt calculator.
"""
from __future__ import annotations

import base64
import io
import json
import uuid
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Optional, Union

from PIL import Image, ImageOps


def open_image(path: Union[str, Path]) -> Image.Image:
    """Deschide o imagine, o rotește după EXIF (pozele de pe telefon) și o convertește în RGBA."""
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        img.load()
        return img.convert("RGBA")


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def image_to_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def b64_to_image(data: str) -> Image.Image:
    img = Image.open(io.BytesIO(base64.b64decode(data)))
    img.load()
    return img.convert("RGBA")


# ---------------------------------------------------------------- straturi
@dataclass
class TextLayer:
    text: str = "Text nou"
    x: float = 0
    y: float = 0
    font: str = "Arial"
    font_file: str = ""          # cale spre un font propriu (.ttf/.otf); are prioritate față de `font`
    size: float = 48
    color: str = "#111827"
    bold: bool = False
    italic: bool = False
    uppercase: bool = False
    align: str = "center"        # left / center / right
    max_width: float = 0         # 0 = fără limită
    overflow: str = "shrink"     # shrink (se micșorează) / wrap (trece pe rândul următor) / none
    line_height: float = 1.2
    rotation: float = 0          # grade, în sensul acelor de ceasornic
    opacity: float = 1.0
    stroke_width: float = 0
    stroke_color: str = "#ffffff"
    shadow: bool = False
    shadow_color: str = "#000000"
    shadow_blur: float = 8
    shadow_offset: float = 3
    hidden: bool = False
    id: str = field(default_factory=new_id)

    kind = "text"

    def title(self) -> str:
        """Numele din lista de elemente."""
        first = self.text.split("\n")[0].strip()
        return first or "(text gol)"

    def label(self) -> str:
        return "T  " + self.title()


@dataclass
class ImageLayer:
    source: str = "fixed"        # fixed = aceeași imagine pe toate; column = poza numită într-o coloană CSV
    name: str = "Imagine"
    column: str = ""
    x: float = 0
    y: float = 0
    w: float = 200
    h: float = 200
    fit: str = "cover"           # cover / contain / stretch
    shape: str = "rect"          # rect / rounded / circle
    radius: float = 24
    border_width: float = 0
    border_color: str = "#ffffff"
    opacity: float = 1.0
    rotation: float = 0
    hidden: bool = False
    id: str = field(default_factory=new_id)
    image: Optional[Image.Image] = field(default=None, repr=False, compare=False)

    kind = "image"

    def title(self) -> str:
        if self.source == "column":
            return "poză din {" + (self.column or "?") + "}"
        return self.name or "Imagine"

    def label(self) -> str:
        return "▣  " + self.title()


@dataclass
class DrawLayer:
    """Un desen făcut cu pensula, direct pe pânză. E la fel pe toate imaginile generate.

    Fiecare linie trasă cu mouse-ul e un dicționar {"color", "width", "points"}, unde `points` e o listă
    plată [x0, y0, x1, y1, …] în pixeli de template, relativ la (x, y). La început x = y = 0; când muți
    tot desenul se schimbă doar x și y, nu fiecare punct.
    Lista `strokes` nu se modifică pe loc, ci se înlocuiește (strokes = strokes + [linie nouă]):
    așa copiile din istoric (Anulează) nu se schimbă odată cu desenul.
    """
    name: str = "Desen"
    x: float = 0
    y: float = 0
    strokes: list = field(default_factory=list)
    opacity: float = 1.0
    hidden: bool = False
    id: str = field(default_factory=new_id)

    kind = "draw"

    def title(self) -> str:
        n = len(self.strokes)
        return f"{self.name or 'Desen'} · {n} {'linie' if n == 1 else 'linii'}"

    def label(self) -> str:
        return "✎  " + self.title()

    def bounds(self):
        """(stânga, sus, dreapta, jos) ale tuturor liniilor, relativ la (x, y), sau None dacă e gol."""
        box = None
        for st in self.strokes:
            pts, r = st["points"], st["width"] / 2
            xs, ys = pts[0::2], pts[1::2]
            b = (min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r)
            box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
        return box


Layer = Union[TextLayer, ImageLayer, DrawLayer]
LAYER_TYPES = {"text": TextLayer, "image": ImageLayer, "draw": DrawLayer}


def layer_to_dict(layer: Layer) -> dict:
    d = {"type": layer.kind}
    for f in fields(layer):
        if f.name in ("id", "image"):
            continue
        d[f.name] = getattr(layer, f.name)
    if isinstance(layer, ImageLayer) and layer.image is not None and layer.source == "fixed":
        d["image_data"] = image_to_b64(layer.image)
    return d


def layer_from_dict(d: dict) -> Layer:
    kind = d.get("type")
    cls = LAYER_TYPES.get(kind)
    if cls is None:
        raise ValueError(f"Tip de element necunoscut: {kind!r}")
    allowed = {f.name for f in fields(cls)} - {"id", "image"}
    layer = cls(**{k: v for k, v in d.items() if k in allowed})
    if isinstance(layer, ImageLayer) and d.get("image_data"):
        layer.image = b64_to_image(d["image_data"])
    return layer


def copy_layer(layer: Layer) -> Layer:
    if isinstance(layer, DrawLayer):  # liniile se copiază și ele, ca cele două desene să fie independente
        return replace(layer, id=new_id(), strokes=[dict(st, points=list(st["points"])) for st in layer.strokes])
    return replace(layer, id=new_id())


# ---------------------------------------------------------------- setări
@dataclass
class Adjust:
    brightness: float = 100
    contrast: float = 100
    saturation: float = 100
    grayscale: float = 0
    blur: float = 0

    def is_default(self) -> bool:
        return self == Adjust()

    def key(self) -> tuple:
        return tuple(getattr(self, f.name) for f in fields(self))


@dataclass
class ExportCfg:
    pattern: str = "{NUME}"
    format: str = "png"          # png / jpeg / webp
    quality: int = 92
    scale: float = 1.0


# ---------------------------------------------------------------- proiect
@dataclass
class Project:
    template: Optional[Image.Image] = None
    template_name: str = ""
    adjust: Adjust = field(default_factory=Adjust)
    border_width: float = 0
    border_color: str = "#1f2937"
    layers: list = field(default_factory=list)
    export: ExportCfg = field(default_factory=ExportCfg)
    headers: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    delimiter: str = ","
    csv_name: str = ""
    assets: dict = field(default_factory=dict)        # nume fișier (lowercase) -> Image
    asset_paths: list = field(default_factory=list)   # căile pozelor, ca să le putem reîncărca

    @property
    def width(self) -> int:
        return self.template.width if self.template else 1200

    @property
    def height(self) -> int:
        return self.template.height if self.template else 800

    def find(self, layer_id: Optional[str]) -> Optional[Layer]:
        return next((l for l in self.layers if l.id == layer_id), None)

    # ------------------------------------------------ poze pentru coloane
    @staticmethod
    def asset_keys(name: str) -> list:
        base = Path(str(name).strip().replace("\\", "/")).name.lower()
        stem = base.rsplit(".", 1)[0] if "." in base else base
        return [base, stem]

    def add_asset(self, path: Union[str, Path]) -> None:
        img = open_image(path)
        for k in self.asset_keys(Path(path).name):
            self.assets[k] = img
        p = str(Path(path).resolve())
        if p not in self.asset_paths:
            self.asset_paths.append(p)

    def asset_count(self) -> int:
        return len(self.asset_paths)

    # ------------------------------------------------ copie pentru export în fundal
    def snapshot(self) -> "Project":
        return replace(
            self,
            adjust=replace(self.adjust),
            export=replace(self.export),
            layers=[replace(l) for l in self.layers],
            headers=list(self.headers),
            rows=[dict(r) for r in self.rows],
            assets=dict(self.assets),
            asset_paths=list(self.asset_paths),
        )

    # ------------------------------------------------ salvare / deschidere
    def to_dict(self) -> dict:
        return {
            "app": "generator-imagini",
            "version": 1,
            "template_name": self.template_name,
            "template": image_to_b64(self.template) if self.template else None,
            "adjust": {f.name: getattr(self.adjust, f.name) for f in fields(self.adjust)},
            "border_width": self.border_width,
            "border_color": self.border_color,
            "export": {f.name: getattr(self.export, f.name) for f in fields(self.export)},
            "data": {"headers": self.headers, "rows": self.rows, "delimiter": self.delimiter, "name": self.csv_name},
            "asset_paths": self.asset_paths,
            "layers": [layer_to_dict(l) for l in self.layers],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        if not isinstance(d, dict) or not isinstance(d.get("layers"), list):
            raise ValueError("Fișierul nu este un proiect valid.")
        adjust_fields = {f.name for f in fields(Adjust)}
        export_fields = {f.name for f in fields(ExportCfg)}
        p = cls(
            template=b64_to_image(d["template"]) if d.get("template") else None,
            template_name=d.get("template_name", ""),
            adjust=Adjust(**{k: v for k, v in (d.get("adjust") or {}).items() if k in adjust_fields}),
            border_width=d.get("border_width", 0),
            border_color=d.get("border_color", "#1f2937"),
            export=ExportCfg(**{k: v for k, v in (d.get("export") or {}).items() if k in export_fields}),
            layers=[layer_from_dict(x) for x in d["layers"]],
        )
        data = d.get("data") or {}
        p.headers = list(data.get("headers") or [])
        p.rows = [dict(r) for r in (data.get("rows") or [])]
        p.delimiter = data.get("delimiter", ",")
        p.csv_name = data.get("name", "")
        for path in d.get("asset_paths") or []:
            try:
                p.add_asset(path)
            except OSError:
                pass  # poza nu mai există la calea salvată: o reîncarcă utilizatorul
        return p

    def save(self, path: Union[str, Path]) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Union[str, Path]) -> "Project":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
