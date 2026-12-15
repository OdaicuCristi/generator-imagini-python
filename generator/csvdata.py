"""Citirea fișierelor CSV.

- prima linie = numele coloanelor;
- separatorul (, ; tab |) este detectat automat din prima linie;
- ghilimele, ghilimele dublate și rânduri noi în interiorul valorilor sunt suportate (modulul csv);
- codificarea: UTF-8 (cu sau fără BOM), altfel Windows-1250 (Excel românesc), altfel Latin-1.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Union

CANDIDATES = [",", ";", "\t", "|"]
DELIMITER_NAMES = {",": "virgulă", ";": "punct și virgulă", "\t": "tab", "|": "bară"}


@dataclass
class CsvData:
    headers: list
    rows: list
    delimiter: str


def _first_line(text: str) -> str:
    in_quotes = False
    for i, c in enumerate(text):
        if c == '"':
            in_quotes = not in_quotes
        elif c in "\r\n" and not in_quotes:
            return text[:i]
    return text


def detect_delimiter(text: str) -> str:
    line = _first_line(text)
    best, best_count = ",", 0
    for d in CANDIDATES:
        count, in_quotes = 0, False
        for c in line:
            if c == '"':
                in_quotes = not in_quotes
            elif c == d and not in_quotes:
                count += 1
        if count > best_count:
            best, best_count = d, count
    return best


def parse_csv_text(text: str, delimiter: str = "") -> CsvData:
    if text.startswith("﻿"):
        text = text[1:]
    d = delimiter or detect_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=d)
    raw = [r for r in reader if any(v.strip() for v in r)]
    if not raw:
        return CsvData([], [], d)

    headers = [h.strip() or f"COL{i + 1}" for i, h in enumerate(raw[0])]
    seen: dict = {}
    for i, h in enumerate(headers):
        if h in seen:
            seen[h] += 1
            headers[i] = f"{h}_{seen[h]}"
        else:
            seen[h] = 1

    rows = []
    for r in raw[1:]:
        rows.append({h: (r[k].strip() if k < len(r) else "") for k, h in enumerate(headers)})
    return CsvData(headers, rows, d)


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1250"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def read_csv(path: Union[str, Path]) -> CsvData:
    return parse_csv_text(decode_bytes(Path(path).read_bytes()))


def write_csv(path: Union[str, Path], headers: list, rows: list, delimiter: str = ";") -> None:
    """Salvează tabelul în CSV. UTF-8 cu BOM, ca Excel să afișeze corect diacriticele."""
    if delimiter not in CANDIDATES:
        delimiter = ";"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(headers)
        for r in rows:
            writer.writerow([r.get(h, "") for h in headers])
