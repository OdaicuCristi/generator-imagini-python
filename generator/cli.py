"""Linia de comandă: generează imaginile fără interfață grafică.

Exemple:
    python main.py                                   # pornește interfața grafică
    python main.py exemplu --iesire diplome.zip      # generează diplomele din exemplu
    python main.py genereaza --proiect proiect.json --iesire imagini.zip
    python main.py genereaza --proiect proiect.json --csv studenti.csv --iesire folder_imagini
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .csvdata import read_csv
from .demo import demo_project
from .export import FORMATS, export_all
from .model import Project, open_image


def _apply_options(project: Project, args) -> None:
    if getattr(args, "csv", None):
        data = read_csv(args.csv)
        project.headers, project.rows, project.delimiter = data.headers, data.rows, data.delimiter
        project.csv_name = Path(args.csv).name
    if getattr(args, "template", None):
        project.template = open_image(args.template)
        project.template_name = Path(args.template).name
    for path in getattr(args, "poze", None) or []:
        project.add_asset(path)
    if args.format:
        project.export.format = args.format
    if args.marime:
        project.export.scale = args.marime
    if args.calitate:
        project.export.quality = args.calitate
    if args.nume:
        project.export.pattern = args.nume


def _run_export(project: Project, destination: str, quiet: bool) -> int:
    def progress(i, n):
        if not quiet:
            print(f"\r  {i}/{n}", end="", flush=True)

    names = export_all(project, destination, progress=progress)
    if not quiet:
        print(f"\nGata: {len(names)} imagini în {destination}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="main.py", description="Generator de imagini repetitive (template + CSV).")
    sub = parser.add_subparsers(dest="comanda")

    sub.add_parser("gui", help="pornește interfața grafică (implicit)")

    def common(p):
        p.add_argument("--iesire", "-o", required=True, help="fișier .zip sau folder în care se salvează imaginile")
        p.add_argument("--format", choices=sorted(FORMATS), help="formatul imaginilor (implicit: cel din proiect)")
        p.add_argument("--marime", type=float, help="mărimea față de template, ex. 0.5, 1, 2")
        p.add_argument("--calitate", type=int, help="calitatea pentru JPG/WEBP (10–100)")
        p.add_argument("--nume", help='tiparul numelor de fișier, ex. "diploma_{NUME}"')
        p.add_argument("--liniste", "-q", action="store_true", help="fără mesaje de progres")

    g = sub.add_parser("genereaza", help="generează imaginile pe baza unui proiect salvat")
    g.add_argument("--proiect", "-p", required=True, help="fișierul de proiect (.json) salvat din interfață")
    g.add_argument("--csv", help="alt fișier CSV decât cel salvat în proiect")
    g.add_argument("--template", help="altă imagine template decât cea din proiect")
    g.add_argument("--poze", nargs="*", help="pozele pentru elementele „poză din coloană”")
    common(g)

    e = sub.add_parser("exemplu", help="generează diplomele din proiectul de exemplu")
    common(e)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.comanda in (None, "gui"):
        from .gui import run
        run()
        return 0
    try:
        if args.comanda == "exemplu":
            project = demo_project()
        else:
            project = Project.load(args.proiect)
        _apply_options(project, args)
        return _run_export(project, args.iesire, args.liniste)
    except (OSError, ValueError) as exc:
        print(f"Eroare: {exc}", file=sys.stderr)
        return 1
