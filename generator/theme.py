"""Aspectul interfeței: culori, fonturi și stilurile widget-urilor ttk.

Pornim de la tema „clam” din ttk (singura care permite schimbarea culorilor la butoane,
câmpuri, file etc.) și o recolorăm. Toate culorile sunt aici, ca să poată fi schimbate dintr-un loc.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

# ---------------------------------------------------------------- paleta
BG = "#f3f4f8"            # fundalul ferestrei (bara de stare)
PANEL = "#ffffff"         # panourile
BORDER = "#e3e6ed"        # liniile subțiri dintre zone
TEXT = "#1f2430"          # textul normal
MUTED = "#6b7280"         # textul secundar (informații, indicii)
ACCENT = "#5b5bd6"        # culoarea principală (butoane importante, selecție)
ACCENT_DARK = "#4848c0"   # ACCENT când e apăsat / sub mouse
ACCENT_LIGHT = "#ecebfc"  # fundal deschis pentru elementele selectate
BUTTON = "#f1f2f6"        # butoanele obișnuite
BUTTON_HOVER = "#e5e7ee"
FIELD = "#ffffff"         # câmpurile de text
STAGE = "#2a2e37"         # fundalul închis al previzualizării
STAGE_SHADOW = "#1d2027"
STAGE_TEXT = "#c9ced8"
GUIDE = "#f472b6"         # liniile de aliniere la centru

_fonts: dict = {}


def font(kind: str = "base"):
    """Fonturile folosite în interfață: base, small, bold, section, title, big."""
    return _fonts[kind]


def setup(root: tk.Tk, ui_scale: float) -> None:
    """Configurează fonturile și stilurile. `ui_scale` = 1.0 la 100%, 1.5 la 150% etc."""

    def px(n: float) -> int:
        return max(1, int(round(n * ui_scale)))

    families = set(tkfont.families(root))
    family = next((f for f in ("Segoe UI", "Helvetica Neue", "DejaVu Sans") if f in families), "TkDefaultFont")

    # fonturile implicite ale Tk (folosite de Entry, Listbox, meniuri…)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            tkfont.nametofont(name).configure(family=family, size=10)
        except tk.TclError:
            pass
    _fonts.update(
        base=(family, 10),
        small=(family, 9),
        bold=(family, 10, "bold"),
        section=(family, 10, "bold"),
        title=(family, 13, "bold"),
        big=(family, 15, "bold"),
    )

    s = ttk.Style(root)
    s.theme_use("clam")

    # ------------------------------------------------ bază: fundal alb, text închis, fără margini 3D
    s.configure(".", background=PANEL, foreground=TEXT, font=_fonts["base"], bordercolor=BORDER,
                lightcolor=PANEL, darkcolor=PANEL, troughcolor="#e4e6ef", focuscolor=ACCENT,
                selectbackground=ACCENT, selectforeground="white", fieldbackground=FIELD, insertcolor=TEXT)
    s.configure("TFrame", background=PANEL)
    s.configure("Header.TFrame", background=PANEL)
    s.configure("Toolbar.TFrame", background=PANEL)
    s.configure("Border.TFrame", background=BORDER)      # un cadru de 1 px în jurul tabelului / listei
    s.configure("TLabel", background=PANEL, foreground=TEXT)
    s.configure("Hint.TLabel", foreground=MUTED, font=_fonts["small"])
    s.configure("Section.TLabel", font=_fonts["section"])
    s.configure("Title.TLabel", font=_fonts["title"])
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Status.TLabel", background=BG, foreground=MUTED, padding=(px(12), px(4)), font=_fonts["small"])
    s.configure("TSeparator", background=BORDER)
    s.configure("TPanedwindow", background=BORDER)
    s.configure("Sash", sashthickness=px(4), gripcount=0, background=BORDER, lightcolor=BORDER, bordercolor=BORDER)

    # ------------------------------------------------ butoane
    flat = dict(relief="flat", focusthickness=0, anchor="center")
    s.configure("TButton", background=BUTTON, foreground=TEXT, bordercolor=BORDER, lightcolor=BUTTON,
                darkcolor=BUTTON, padding=(px(10), px(5)), **flat)
    s.map("TButton",
          background=[("disabled", "#f6f7f9"), ("pressed", "#dadde6"), ("active", BUTTON_HOVER)],
          lightcolor=[("pressed", "#dadde6"), ("active", BUTTON_HOVER)],
          darkcolor=[("pressed", "#dadde6"), ("active", BUTTON_HOVER)],
          foreground=[("disabled", "#a6acb8")])

    # butonul principal (violet)
    s.configure("Accent.TButton", background=ACCENT, foreground="white", bordercolor=ACCENT,
                lightcolor=ACCENT, darkcolor=ACCENT, font=_fonts["bold"], padding=(px(14), px(6)), **flat)
    s.map("Accent.TButton",
          background=[("disabled", "#b8b8ee"), ("pressed", "#3d3db0"), ("active", ACCENT_DARK)],
          bordercolor=[("pressed", "#3d3db0"), ("active", ACCENT_DARK)],
          lightcolor=[("pressed", "#3d3db0"), ("active", ACCENT_DARK)],
          darkcolor=[("pressed", "#3d3db0"), ("active", ACCENT_DARK)],
          foreground=[("disabled", "#eeeefe")])

    # butoane „transparente” (bara de sus, iconițele de lângă lista de elemente)
    symbols = "Segoe UI Symbol" if "Segoe UI Symbol" in families else family
    _fonts["icon"] = (symbols, 12)
    for name, pad, fnt in (("Tool.TButton", (px(10), px(5)), _fonts["base"]),
                           ("ToolIcon.TButton", (px(6), px(2)), (symbols, 15)),
                           ("Icon.TButton", (px(4), px(3)), _fonts["icon"])):
        s.configure(name, background=PANEL, foreground=TEXT, bordercolor=PANEL, lightcolor=PANEL,
                    darkcolor=PANEL, padding=pad, font=fnt, **flat)
        s.map(name,
              background=[("disabled", PANEL), ("pressed", "#dadde6"), ("active", BUTTON)],
              bordercolor=[("active", BUTTON)], lightcolor=[("active", BUTTON)], darkcolor=[("active", BUTTON)],
              foreground=[("disabled", "#c0c4cd")])

    # „etichete” cu numele coloanelor ({NUME}), pe care dai click ca să le inserezi
    s.configure("Chip.TButton", background=ACCENT_LIGHT, foreground=ACCENT, bordercolor=ACCENT_LIGHT,
                lightcolor=ACCENT_LIGHT, darkcolor=ACCENT_LIGHT, font=_fonts["small"], padding=(px(6), px(2)), **flat)
    s.map("Chip.TButton", background=[("active", "#dedcfa")], lightcolor=[("active", "#dedcfa")],
          darkcolor=[("active", "#dedcfa")], bordercolor=[("active", "#dedcfa")])

    # buton care arată ca un link („Resetează”)
    s.configure("Link.TButton", background=PANEL, foreground=ACCENT, bordercolor=PANEL, lightcolor=PANEL,
                darkcolor=PANEL, padding=(px(4), 0), font=_fonts["small"], **flat)
    s.map("Link.TButton", foreground=[("active", ACCENT_DARK)], background=[("active", PANEL)])

    # ------------------------------------------------ filele din stânga
    s.configure("TNotebook", background=PANEL, borderwidth=0, tabmargins=(px(8), px(8), px(8), 0))
    s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(px(12), px(6)),
                bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, borderwidth=0, font=_fonts["bold"])
    s.map("TNotebook.Tab",
          background=[("selected", ACCENT_LIGHT), ("active", BUTTON)],
          foreground=[("selected", ACCENT), ("active", TEXT)],
          lightcolor=[("selected", ACCENT_LIGHT)], bordercolor=[("selected", ACCENT_LIGHT)],
          # tema clam mărește și coboară fila selectată; le vrem pe toate la fel
          expand=[("selected", (0, 0, 0, 0))], padding=[("selected", (px(12), px(6)))])

    # ------------------------------------------------ câmpuri
    field = dict(fieldbackground=FIELD, bordercolor=BORDER, lightcolor=FIELD, darkcolor=FIELD,
                 padding=(px(6), px(3)), arrowcolor=MUTED, arrowsize=px(12))
    for name in ("TEntry", "TSpinbox", "TCombobox"):
        s.configure(name, background=BUTTON, **field)
        s.map(name, bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
              background=[("active", BUTTON_HOVER)])
    s.map("TCombobox", fieldbackground=[("readonly", FIELD)], selectbackground=[("readonly", FIELD)],
          selectforeground=[("readonly", TEXT)], bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "white")
    root.option_add("*TCombobox*Listbox.font", _fonts["base"])

    s.configure("TCheckbutton", background=PANEL, foreground=TEXT, indicatorbackground=FIELD,
                indicatorforeground="white", upperbordercolor="#c5cad4", lowerbordercolor="#c5cad4",
                indicatormargin=(0, 0, px(6), 0), indicatorsize=px(15), focusthickness=0)
    s.map("TCheckbutton", indicatorbackground=[("selected", ACCENT), ("pressed", ACCENT_LIGHT)],
          background=[("active", PANEL)])

    # ------------------------------------------------ glisoare, bare de progres și de derulare
    s.configure("Horizontal.TScale", background=ACCENT, troughcolor="#e4e6ef", bordercolor="#e4e6ef",
                lightcolor=ACCENT, darkcolor=ACCENT, sliderthickness=px(14), sliderlength=px(14), gripcount=0)
    s.map("Horizontal.TScale", background=[("active", ACCENT_DARK)])
    s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor="#e4e6ef", bordercolor="#e4e6ef",
                lightcolor=ACCENT, darkcolor=ACCENT, thickness=px(8))
    for orient in ("Vertical", "Horizontal"):
        s.configure(f"{orient}.TScrollbar", background="#d9dce4", troughcolor=PANEL, bordercolor=PANEL,
                    lightcolor="#d9dce4", darkcolor="#d9dce4", arrowcolor=MUTED, gripcount=0, arrowsize=px(12))
        s.map(f"{orient}.TScrollbar", background=[("active", "#c3c7d1")])

    # ------------------------------------------------ tabelul CSV
    linespace = tkfont.Font(root, font=_fonts["base"]).metrics("linespace")
    s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT, bordercolor=PANEL,
                lightcolor=PANEL, darkcolor=PANEL, rowheight=int(linespace * 1.5), borderwidth=0)
    s.map("Treeview", background=[("selected", ACCENT_LIGHT)], foreground=[("selected", ACCENT)])
    s.configure("Treeview.Heading", background="#f6f7fa", foreground=MUTED, font=_fonts["small"], relief="flat",
                bordercolor=BORDER, lightcolor="#f6f7fa", darkcolor=BORDER, padding=(px(6), px(4)))
    s.map("Treeview.Heading", background=[("active", BUTTON_HOVER)])

    # rotița mouse-ului nu trebuie să schimbe valori când derulezi panoul
    for cls in ("TSpinbox", "TCombobox", "TScale"):
        root.unbind_class(cls, "<MouseWheel>")
