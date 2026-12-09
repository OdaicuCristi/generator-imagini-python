"""Generarea imaginilor pentru toate rândurile și salvarea lor într-o arhivă ZIP sau într-un folder."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Callable, Optional, Union

from PIL import Image

from .model import Project
from .render import Renderer, substitute

FORMATS = {
    "png": ("PNG", ".png"),
    "jpeg": ("JPEG", ".jpg"),
    "webp": ("WEBP", ".webp"),
}

_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def sanitize(name: str) -> str:
    clean = _BAD_CHARS.sub("_", str(name))
    clean = re.sub(r"\s+", " ", clean).strip().lstrip(".").rstrip(". ")
    return clean or "imagine"


def file_name_for(pattern: str, row: Optional[dict], index: int) -> str:
    """Numele fișierului (fără extensie) pentru rândul `index` (de la 0)."""
    s = substitute(pattern, row).replace("{", "").replace("}", "").strip()
    return sanitize(s) if s else f"imagine_{index + 1:03d}"


def unique_name(name: str, ext: str, used: set) -> str:
    candidate = name + ext
    n = 2
    while candidate.lower() in used:
        candidate = f"{name}_{n}{ext}"
        n += 1
    used.add(candidate.lower())
    return candidate


def encode(img: Image.Image, fmt: str, quality: int) -> bytes:
    pil_format, _ext = FORMATS.get(fmt, FORMATS["png"])
    buf = io.BytesIO()
    if pil_format == "JPEG":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.getchannel("A"))
        bg.save(buf, "JPEG", quality=int(quality), optimize=True)
    elif pil_format == "WEBP":
        img.save(buf, "WEBP", quality=int(quality))
    else:
        img.save(buf, "PNG", optimize=False)
    return buf.getvalue()


def render_row(project: Project, index: int, renderer: Optional[Renderer] = None) -> bytes:
    renderer = renderer or Renderer()
    row = project.rows[index] if project.rows else None
    img, _ = renderer.render(project, row, scale=project.export.scale)
    return encode(img, project.export.format, project.export.quality)


def export_all(
    project: Project,
    destination: Union[str, Path],
    progress: Optional[Callable[[int, int], None]] = None,
    cancelled: Optional[Callable[[], bool]] = None,
) -> list:
    """Generează câte o imagine pentru fiecare rând.

    Dacă `destination` se termină în .zip, imaginile ajung într-o arhivă; altfel, într-un folder.
    Întoarce lista numelor de fișiere scrise. Dacă `cancelled()` devine True, se oprește.
    """
    if project.template is None:
        raise ValueError("Încarcă mai întâi un template.")
    if not project.rows:
        raise ValueError("Încarcă un fișier CSV cu cel puțin un rând de date.")

    _pil, ext = FORMATS.get(project.export.format, FORMATS["png"])
    destination = Path(destination)
    as_zip = destination.suffix.lower() == ".zip"
    renderer = Renderer()
    used: set = set()
    written = []
    total = len(project.rows)

    if as_zip:
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_name(destination.name + ".partial")
        # imaginile sunt deja comprimate, deci le punem în arhivă fără o a doua compresie
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zf:
            for i in range(total):
                if cancelled and cancelled():
                    break
                name = unique_name(file_name_for(project.export.pattern, project.rows[i], i), ext, used)
                zf.writestr(name, render_row(project, i, renderer))
                written.append(name)
                if progress:
                    progress(i + 1, total)
        if cancelled and cancelled():
            tmp.unlink(missing_ok=True)
            return []
        tmp.replace(destination)
    else:
        destination.mkdir(parents=True, exist_ok=True)
        for i in range(total):
            if cancelled and cancelled():
                break
            name = unique_name(file_name_for(project.export.pattern, project.rows[i], i), ext, used)
            (destination / name).write_bytes(render_row(project, i, renderer))
            written.append(name)
            if progress:
                progress(i + 1, total)
    return written
