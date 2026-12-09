"""Găsirea fișierelor de font pentru Pillow.

Pillow nu cunoaște numele fonturilor („Arial”), ci are nevoie de calea fișierului (.ttf).
Aici mapăm familiile uzuale la fișierele lor (normal, bold, italic, bold+italic)
și le căutăm în folderele de fonturi ale sistemului (Windows, Linux, macOS).
"""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Optional

from PIL import ImageFont

# familie -> (normal, bold, italic, bold+italic)
FAMILIES = {
    "Arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    "Georgia": ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf"),
    "Times New Roman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"),
    "Verdana": ("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf"),
    "Trebuchet MS": ("trebuc.ttf", "trebucbd.ttf", "trebucit.ttf", "trebucbi.ttf"),
    "Segoe UI": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
    "Calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
    "Tahoma": ("tahoma.ttf", "tahomabd.ttf", "tahoma.ttf", "tahomabd.ttf"),
    "Courier New": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf"),
    "Impact": ("impact.ttf",) * 4,
    "Palatino Linotype": ("pala.ttf", "palab.ttf", "palai.ttf", "palabi.ttf"),
    "Comic Sans MS": ("comic.ttf", "comicbd.ttf", "comici.ttf", "comicz.ttf"),
    "DejaVu Sans": ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
    "DejaVu Serif": ("DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf", "DejaVuSerif-Italic.ttf", "DejaVuSerif-BoldItalic.ttf"),
    "Liberation Sans": ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"),
    "Liberation Serif": ("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf", "LiberationSerif-Italic.ttf", "LiberationSerif-BoldItalic.ttf"),
}


def _font_dirs() -> list:
    dirs = []
    if sys.platform.startswith("win"):
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs.append(Path(windir) / "Fonts")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        dirs += [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library" / "Fonts",
                 Path("/System/Library/Fonts/Supplemental")]
    else:
        dirs += [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts",
                 Path.home() / ".local" / "share" / "fonts"]
    return [d for d in dirs if d.is_dir()]


@lru_cache(maxsize=1)
def _font_index() -> dict:
    """nume fișier (lowercase) -> cale completă, pentru toate fonturile găsite."""
    index = {}
    for d in _font_dirs():
        for root, _dirs, files in os.walk(d):
            for f in files:
                if f.lower().endswith((".ttf", ".otf", ".ttc")):
                    index.setdefault(f.lower(), os.path.join(root, f))
    return index


def find_font_file(family: str, bold: bool = False, italic: bool = False) -> Optional[str]:
    names = FAMILIES.get(family)
    if not names:
        return None
    variant = (1 if bold else 0) + (2 if italic else 0)
    index = _font_index()
    for name in (names[variant], names[0]):
        path = index.get(name.lower())
        if path:
            return path
    return None


@lru_cache(maxsize=1)
def available_families() -> list:
    found = [f for f in FAMILIES if find_font_file(f)]
    return found or ["(implicit)"]


def default_family() -> str:
    fams = available_families()
    for pref in ("Arial", "DejaVu Sans", "Liberation Sans"):
        if pref in fams:
            return pref
    return fams[0]


@lru_cache(maxsize=512)
def _load(path: Optional[str], size: int):
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow vechi, fără mărime pentru fontul implicit
        return ImageFont.load_default()


def get_font(family: str, size: float, bold: bool = False, italic: bool = False, font_file: str = ""):
    size = max(1, int(round(size)))
    path = font_file if font_file and os.path.isfile(font_file) else find_font_file(family, bold, italic)
    return _load(path, size)
