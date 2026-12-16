"""Aspectul interfeței: culori, fonturi și stilurile widget-urilor ttk.

Pornim de la tema „clam” din ttk și o refacem. Tk nu știe să deseneze colțuri rotunjite,
așa că butoanele, câmpurile, cardurile, filele, bifele și glisoarele sunt desenate ca imagini
cu Pillow (la începutul programului) și date lui ttk ca „elemente imagine”.

O imagine de buton are 4 colțuri rotunjite și o margine (border). Când butonul e mai mare
decât imaginea, ttk păstrează colțurile neschimbate și întinde doar mijlocul și laturile
(tehnica se numește „9-slice”), deci aceeași imagine merge pentru butoane de orice mărime.
"""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

# ---------------------------------------------------------------- paleta
BG = "#f2f3f7"            # fundalul ferestrei și al panoului din stânga (în jurul cardurilor)
PANEL = "#ffffff"         # cardurile și bara de sus
BORDER = "#e4e7ee"        # liniile subțiri dintre zone
FIELD_BORDER = "#d7dbe4"  # conturul câmpurilor
TEXT = "#1f2430"          # textul normal
MUTED = "#6b7280"         # textul secundar (informații, indicii)
ACCENT = "#5b5bd6"        # culoarea principală (butoane importante, selecție)
ACCENT_DARK = "#4848c0"   # ACCENT când e sub mouse
ACCENT_PRESSED = "#3d3db0"
ACCENT_LIGHT = "#ecebfc"  # fundal deschis pentru elementele selectate
BUTTON = "#eef0f5"        # butoanele obișnuite
BUTTON_HOVER = "#e3e6ee"
BUTTON_PRESSED = "#d6dae4"
FIELD = "#ffffff"         # câmpurile de text
STAGE = "#262a33"         # fundalul închis al previzualizării
STAGE_DOT = "#353a46"     # punctele de pe fundalul previzualizării
STAGE_SHADOW = "#1b1e25"
STAGE_TEXT = "#c9ced8"
GUIDE = "#f472b6"         # liniile de aliniere la centru

_fonts: dict = {}
_images: list = []        # PhotoImage-urile trebuie păstrate, altfel Tk le șterge


def font_px() -> int:
    """Lățimea barelor de derulare, în pixeli (setată de `setup`, după scalarea ecranului)."""
    return _fonts.get("scrollbar_px", 10)


def font(kind: str = "base"):
    """Fonturile folosite în interfață: base, small, bold, section, title, big."""
    return _fonts[kind]


# ---------------------------------------------------------------- desenarea imaginilor
K = 4  # desenăm de 4 ori mai mare și micșorăm: așa marginile ies netede (antialiasing)


def _canvas(w: int, h: int):
    img = Image.new("RGBA", (w * K, h * K), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def _done(root, img: Image.Image, w: int, h: int) -> ImageTk.PhotoImage:
    photo = ImageTk.PhotoImage(img.resize((w, h), Image.Resampling.LANCZOS), master=root)
    _images.append(photo)
    return photo


def rounded(root, w, h, r, fill=None, outline=None, width=1.0, inset=0.0):
    """Un dreptunghi rotunjit, ca PhotoImage. `inset` lasă un spațiu transparent pe margini."""
    img, d = _canvas(w, h)
    i = inset * K
    d.rounded_rectangle((i, i, w * K - 1 - i, h * K - 1 - i), radius=r * K, fill=fill,
                        outline=outline, width=int(round(width * K)) if outline else 0)
    return _done(root, img, w, h)


def chevron(root, size, color, direction="down", thickness=1.6):
    """O săgeată subțire „v” (folosită la liste derulante și la câmpurile cu numere)."""
    w, h = size
    img, d = _canvas(w, h)
    cx, cy, a = w * K / 2, h * K / 2, min(w, h) * K * 0.28
    dy = a / 2 if direction == "down" else -a / 2
    d.line([(cx - a, cy - dy), (cx, cy + dy), (cx + a, cy - dy)], fill=color,
           width=int(thickness * K), joint="curve")
    return _done(root, img, w, h)


def checkbox(root, size, checked, hover=False, disabled=False):
    img, d = _canvas(size, size)
    s = size * K
    r = s * 0.28
    if checked:
        d.rounded_rectangle((0, 0, s - 1, s - 1), radius=r, fill="#b8b8ee" if disabled else
                            (ACCENT_DARK if hover else ACCENT))
        d.line([(s * .26, s * .52), (s * .43, s * .69), (s * .75, s * .34)], fill="white",
               width=int(s * .12), joint="curve")
    else:
        d.rounded_rectangle((0, 0, s - 1, s - 1), radius=r, fill="#f6f7f9" if disabled else FIELD,
                            outline=ACCENT if hover else "#c5cad4", width=int(K * 1.4))
    return _done(root, img, size, size)


def knob(root, size, hover=False):
    """Butonul rotund al glisoarelor: alb, cu un inel violet și o umbră fină."""
    img, d = _canvas(size, size)
    s = size * K
    d.ellipse((s * .06, s * .12, s * .94, s * 1.0 - 1), fill=(20, 24, 40, 40))       # umbra
    d.ellipse((s * .06, s * .04, s * .94, s * .92), fill="white",
              outline=ACCENT_DARK if hover else ACCENT, width=int(s * (.16 if hover else .13)))
    return _done(root, img, size, size)


# ---------------------------------------------------------------- stilurile
def setup(root: tk.Tk, ui_scale: float) -> None:
    """Configurează fonturile și stilurile. `ui_scale` = 1.0 la 100%, 1.5 la 150% etc."""

    def px(n: float) -> int:
        return max(1, int(round(n * ui_scale)))

    families = set(tkfont.families(root))
    family = next((f for f in ("Segoe UI", "Helvetica Neue", "DejaVu Sans") if f in families), "TkDefaultFont")
    semibold = "Segoe UI Semibold" if "Segoe UI Semibold" in families else None

    # fonturile implicite ale Tk (folosite de Entry, Listbox, meniuri…)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            tkfont.nametofont(name).configure(family=family, size=10)
        except tk.TclError:
            pass
    _fonts.update(
        base=(family, 10),
        small=(family, 9),
        bold=(semibold, 10) if semibold else (family, 10, "bold"),
        section=(semibold, 11) if semibold else (family, 11, "bold"),
        title=(family, 13, "bold"),
        big=(family, 16, "bold"),
    )

    s = ttk.Style(root)
    s.theme_use("clam")

    def element(name, normal, *states, border, sticky="nsew", padding=None):
        """Înregistrează un element imagine; `states` = perechi (stare, imagine), prima potrivită câștigă."""
        opts = dict(border=border, sticky=sticky)
        if padding is not None:
            opts["padding"] = padding
        s.element_create(name, "image", normal, *states, **opts)

    def surface(name, r, normal, *states, border=None):
        """Un element „suprafață” rotunjită: (umplere, contur, grosime) pentru starea normală și pentru `states`.

        ttk umple mijlocul repetând (nu întinzând) zona din centrul imaginii, deci imaginea are un centru
        mare (60 px), ca să fie nevoie de puține repetări. Mărimea minimă e dată separat (width/height),
        altfel ttk n-ar lăsa elementul să fie mai mic decât imaginea."""
        b = border if border is not None else r + 1
        big = 2 * b + 60

        def img(spec):
            return rounded(root, big, big, r, *spec)
        s.element_create(name, "image", img(normal), *[(st, img(spec)) for st, spec in states],
                         border=b, sticky="nsew", width=2 * b + 2, height=2 * b + 2)

    # ------------------------------------------------ bază
    s.configure(".", background=PANEL, foreground=TEXT, font=_fonts["base"], bordercolor=BORDER,
                lightcolor=PANEL, darkcolor=PANEL, troughcolor="#e4e6ef", focuscolor=ACCENT,
                selectbackground=ACCENT, selectforeground="white", fieldbackground=FIELD, insertcolor=TEXT)
    s.configure("TFrame", background=PANEL)
    s.configure("Page.TFrame", background=BG)            # fundalul gri din jurul cardurilor
    s.configure("Header.TFrame", background=PANEL)
    s.configure("Toolbar.TFrame", background=PANEL)
    s.configure("TLabel", background=PANEL, foreground=TEXT)
    s.configure("Hint.TLabel", foreground=MUTED, font=_fonts["small"])
    s.configure("Section.TLabel", font=_fonts["section"])
    s.configure("Title.TLabel", font=_fonts["title"])
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Good.TLabel", foreground="#15803d", font=_fonts["small"])
    s.configure("Bad.TLabel", foreground="#b91c1c", font=_fonts["small"])
    s.configure("Status.TLabel", background=BG, foreground=MUTED, padding=(px(14), px(5)), font=_fonts["small"])
    s.configure("TSeparator", background=BORDER)
    s.configure("TPanedwindow", background=BORDER)
    s.configure("Sash", sashthickness=px(1), gripcount=0, background=BORDER, lightcolor=BORDER, bordercolor=BORDER)

    # ------------------------------------------------ cardurile din panoul din stânga
    r = px(12)
    surface("Card.bg", r, (PANEL, BORDER, 1))
    s.layout("Card.TFrame", [("Card.bg", {"sticky": "nsew"})])
    s.configure("Card.TFrame", background=BG, padding=(px(16), px(14)))
    # o cutie albă cu contur, ca un câmp (în jurul tabelului și al listei de elemente)
    r = px(8)
    surface("Box.bg", r, (FIELD, FIELD_BORDER, 1))
    surface("BoxFocus.bg", r, (FIELD, ACCENT, 1.6))
    s.layout("BoxFocus.TFrame", [("BoxFocus.bg", {"sticky": "nsew"})])
    s.configure("BoxFocus.TFrame", background=PANEL)
    s.layout("Box.TFrame", [("Box.bg", {"sticky": "nsew"})])
    s.configure("Box.TFrame", background=PANEL, padding=px(3))
    # caseta de ajutor (fundal violet deschis), ex. „Cum funcționează pozele din CSV”
    surface("Note.bg", r, ("#f5f4ff", "#e1dffb", 1))
    s.layout("Note.TFrame", [("Note.bg", {"sticky": "nsew"})])
    s.configure("Note.TFrame", background=PANEL, padding=(px(12), px(10)))
    s.configure("Note.TLabel", background="#f5f4ff", foreground="#3f3f8f", font=_fonts["small"])
    s.configure("NoteTitle.TLabel", background="#f5f4ff", foreground="#3f3f8f", font=_fonts["bold"])
    s.configure("NoteGood.TLabel", background="#f5f4ff", foreground="#15803d", font=_fonts["small"])
    s.configure("NoteBad.TLabel", background="#f5f4ff", foreground="#b91c1c", font=_fonts["small"])
    s.configure("NoteRow.TFrame", background="#f5f4ff")

    # ------------------------------------------------ butoane
    r = px(7)

    def button_style(style, elem, normal, hover, pressed, disabled, fg, fg_disabled, fnt, pad):
        surface(elem, r, (normal,), ("disabled", (disabled,)), ("pressed", (pressed,)), ("active", (hover,)),
                border=r)
        s.layout(style, [(elem, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        s.configure(style, foreground=fg, font=fnt, padding=pad, anchor="center", relief="flat")
        s.map(style, foreground=[("disabled", fg_disabled)], background=[])

    clear = (0, 0, 0, 0)
    button_style("TButton", "Btn.bg", BUTTON, BUTTON_HOVER, BUTTON_PRESSED, "#f5f6f9",
                 TEXT, "#a6acb8", _fonts["base"], (px(12), px(5)))
    button_style("Accent.TButton", "Accent.bg", ACCENT, ACCENT_DARK, ACCENT_PRESSED, "#c4c4f0",
                 "white", "#f4f4ff", _fonts["bold"], (px(16), px(6)))
    # butoane „transparente” (bara de sus, iconițele de lângă lista de elemente)
    button_style("Tool.TButton", "Tool.bg", clear, BUTTON, BUTTON_PRESSED, clear,
                 TEXT, "#c0c4cd", _fonts["base"], (px(10), px(5)))
    symbols = "Segoe UI Symbol" if "Segoe UI Symbol" in families else family
    _fonts["icon"] = (symbols, 12)
    s.configure("ToolIcon.TButton", padding=(px(7), px(2)), font=(symbols, 15))
    s.configure("Icon.TButton", padding=(px(5), px(3)), font=_fonts["icon"])
    s.layout("ToolIcon.TButton", s.layout("Tool.TButton"))
    s.layout("Icon.TButton", s.layout("Tool.TButton"))
    for st in ("ToolIcon.TButton", "Icon.TButton"):
        s.map(st, foreground=[("disabled", "#c0c4cd")])
    # butonul selectat dintr-un grup (ex. Pensulă / Radieră)
    button_style("On.TButton", "On.bg", ACCENT_LIGHT, "#dedcfa", "#d2cff8", ACCENT_LIGHT,
                 ACCENT, ACCENT, _fonts["bold"], (px(12), px(5)))
    # „etichete” cu numele coloanelor ({NUME}), pe care dai click ca să le inserezi
    rr = px(7)
    surface("Chip.bg", rr, (ACCENT_LIGHT,), ("active", ("#dedcfa",)), border=rr)
    s.layout("Chip.TButton", [("Chip.bg", {"sticky": "nsew", "children": [
        ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
    s.configure("Chip.TButton", foreground=ACCENT, font=_fonts["small"], padding=(px(9), px(2)))
    # buton care arată ca un link („Resetează”)
    s.configure("Link.TButton", background=PANEL, foreground=ACCENT, bordercolor=PANEL, lightcolor=PANEL,
                darkcolor=PANEL, padding=(px(4), 0), font=_fonts["small"], relief="flat", focusthickness=0)
    s.layout("Link.TButton", [("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})])
    s.map("Link.TButton", foreground=[("active", ACCENT_DARK)], background=[])
    # clam dă butoanelor o lățime minimă de 11 litere; butoanele „transparente” au doar cât le trebuie
    for st in ("Tool.TButton", "ToolIcon.TButton", "Icon.TButton", "Chip.TButton", "Link.TButton"):
        s.configure(st, width=0)
    # butoanele de pe fundalul închis al previzualizării (colțurile trebuie să aibă culoarea fundalului)
    for st in ("Stage.TButton", "Stage.Accent.TButton"):
        s.configure(st, background=STAGE)
        s.map(st, background=[])
    s.configure("Note.Accent.TButton", background="#f5f4ff")
    s.map("Note.Accent.TButton", background=[])

    # ------------------------------------------------ filele din stânga (ca un comutator cu „pastile”)
    r = px(8)
    surface("Tab.bg", r, (clear,), ("selected", (PANEL, BORDER, 1)), ("active", ("#e7e9f0",)))
    s.layout("TNotebook.Tab", [("Tab.bg", {"sticky": "nsew", "children": [
        ("Notebook.padding", {"sticky": "nsew", "children": [("Notebook.label", {"sticky": ""})]})]})])
    s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(px(12), px(10), px(12), px(4)))
    s.layout("TNotebook", [("Notebook.client", {"sticky": "nsew"})])
    s.configure("TNotebook.Tab", background=BG, foreground=MUTED, padding=(px(11), px(6)), font=_fonts["bold"])
    s.map("TNotebook.Tab", foreground=[("selected", ACCENT), ("active", TEXT)],
          # tema clam mărește fila selectată; le vrem pe toate la fel
          expand=[("selected", (0, 0, 0, 0))], padding=[("selected", (px(11), px(6)))])

    # ------------------------------------------------ câmpuri (text, numere, liste derulante)
    r = px(6)
    surface("Field.bg", r, (FIELD, FIELD_BORDER, 1), ("disabled", ("#f6f7f9", BORDER, 1)),
            ("focus", (FIELD, ACCENT, 1.6)), ("hover", (FIELD, "#bfc5d1", 1)), border=r + 2)
    arrow = (px(16), px(16))
    element("Combo.downarrow", chevron(root, arrow, MUTED), ("hover", chevron(root, arrow, TEXT)),
            border=0, sticky="", padding=(0, 0, px(6), 0))
    small = (px(14), px(10))
    element("Spin.uparrow", chevron(root, small, MUTED, "up", 1.4), ("active", chevron(root, small, ACCENT, "up", 1.4)),
            border=0, sticky="")
    element("Spin.downarrow", chevron(root, small, MUTED, "down", 1.4),
            ("active", chevron(root, small, ACCENT, "down", 1.4)), border=0, sticky="")
    s.layout("TEntry", [("Field.bg", {"sticky": "nsew", "children": [
        ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
    s.layout("TCombobox", [("Field.bg", {"sticky": "nsew", "children": [
        ("Combo.downarrow", {"side": "right", "sticky": ""}),
        ("Combobox.padding", {"sticky": "nsew", "children": [("Combobox.textarea", {"sticky": "nsew"})]})]})])
    s.layout("TSpinbox", [("Field.bg", {"sticky": "nsew", "children": [
        ("null", {"side": "right", "sticky": "", "children": [
            ("Spin.uparrow", {"side": "top", "sticky": "e"}), ("Spin.downarrow", {"side": "bottom", "sticky": "e"})]}),
        ("Spinbox.padding", {"sticky": "nsew", "children": [("Spinbox.textarea", {"sticky": "nsew"})]})]})])
    for name in ("TEntry", "TSpinbox", "TCombobox"):
        s.configure(name, background=PANEL, fieldbackground=FIELD, padding=(px(9), px(4), px(4), px(4)))
        s.map(name, background=[])
    s.map("TCombobox", fieldbackground=[("readonly", FIELD)], selectbackground=[("readonly", FIELD)],
          selectforeground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_LIGHT)
    root.option_add("*TCombobox*Listbox.selectForeground", ACCENT)
    root.option_add("*TCombobox*Listbox.font", _fonts["base"])
    root.option_add("*TCombobox*Listbox.relief", "flat")
    root.option_add("*TCombobox*Listbox.borderWidth", 0)

    # ------------------------------------------------ bife
    c = px(17)
    element("Check.box", checkbox(root, c, False),
            ("disabled selected", checkbox(root, c, True, disabled=True)),
            ("disabled", checkbox(root, c, False, disabled=True)),
            ("selected active", checkbox(root, c, True, hover=True)),
            ("selected", checkbox(root, c, True)),
            ("active", checkbox(root, c, False, hover=True)), border=0, sticky="", padding=(0, 0, px(7), 0))
    s.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nsew", "children": [
        ("Check.box", {"side": "left", "sticky": ""}),
        ("Checkbutton.label", {"side": "left", "sticky": "nsew"})]})])
    s.configure("TCheckbutton", background=PANEL, foreground=TEXT, padding=(0, px(2)))
    s.map("TCheckbutton", background=[])

    # ------------------------------------------------ glisoare
    k = px(18)
    t = px(4)
    # bara are grosime t, centrată pe verticală
    img, d = _canvas(4 * t, k)
    d.rounded_rectangle((0, (k - t) / 2 * K, 4 * t * K - 1, (k + t) / 2 * K), radius=t / 2 * K, fill="#e2e5ee")
    trough = _done(root, img, 4 * t, k)
    s.element_create("Thin.trough", "image", trough, border=(t, 0), sticky="ew")
    element("Knob.slider", knob(root, k), ("active", knob(root, k, True)), ("pressed", knob(root, k, True)),
            border=0, sticky="")
    s.layout("Horizontal.TScale", [("Thin.trough", {"sticky": "ew", "children": [
        ("Knob.slider", {"side": "left", "sticky": ""})]})])
    s.configure("Horizontal.TScale", background=PANEL)
    s.map("Horizontal.TScale", background=[])

    # ------------------------------------------------ bara de progres
    t = px(8)
    element("Progress.trough", rounded(root, 4 * t, t, t / 2, "#e4e6ef"), border=(t // 2 + 1, 0), sticky="ew")
    element("Round.pbar", rounded(root, 4 * t, t, t / 2, ACCENT), border=(t // 2 + 1, 0), sticky="ns")
    s.layout("Horizontal.TProgressbar", [("Progress.trough", {"sticky": "ew", "children": [
        ("Round.pbar", {"side": "left", "sticky": "ns"})]})])
    s.configure("Horizontal.TProgressbar", background=PANEL)

    # ------------------------------------------------ barele de derulare: subțiri, fără săgeți
    w = px(10)
    _fonts["scrollbar_px"] = w
    thumb = rounded(root, w, 3 * w, w / 2 - px(2), "#cdd1da", inset=px(2))
    thumb_hover = rounded(root, w, 3 * w, w / 2 - px(2), "#aeb4c0", inset=px(2))
    s.element_create("V.thumb", "image", thumb, ("active", thumb_hover), ("pressed", thumb_hover),
                     border=(0, w), sticky="ns")
    thumb_h = rounded(root, 3 * w, w, w / 2 - px(2), "#cdd1da", inset=px(2))
    thumb_h_hover = rounded(root, 3 * w, w, w / 2 - px(2), "#aeb4c0", inset=px(2))
    s.element_create("H.thumb", "image", thumb_h, ("active", thumb_h_hover), ("pressed", thumb_h_hover),
                     border=(w, 0), sticky="ew")
    s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("V.thumb", {"expand": "1", "sticky": "nswe"})]})])
    s.layout("Horizontal.TScrollbar", [("Horizontal.Scrollbar.trough", {"sticky": "ew", "children": [
        ("H.thumb", {"expand": "1", "sticky": "nswe"})]})])
    for orient in ("Vertical", "Horizontal"):
        s.configure(f"{orient}.TScrollbar", troughcolor=PANEL, background=PANEL, bordercolor=PANEL,
                    lightcolor=PANEL, darkcolor=PANEL, arrowsize=w, width=w)
    s.configure("Page.Vertical.TScrollbar", troughcolor=BG, background=BG, bordercolor=BG, lightcolor=BG, darkcolor=BG)

    # ------------------------------------------------ tabelul CSV și lista de elemente
    linespace = tkfont.Font(root, font=_fonts["base"]).metrics("linespace")
    s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT, bordercolor=FIELD,
                lightcolor=FIELD, darkcolor=FIELD, rowheight=int(linespace * 1.6), borderwidth=0)
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.map("Treeview", background=[("selected", ACCENT_LIGHT)], foreground=[("selected", ACCENT)])
    s.configure("Treeview.Heading", background="#f7f8fb", foreground=MUTED, font=_fonts["small"], relief="flat",
                bordercolor=FIELD, lightcolor="#f7f8fb", darkcolor=BORDER, padding=(px(6), px(5)))
    s.map("Treeview.Heading", background=[("active", BUTTON)])
    s.configure("Layers.Treeview", rowheight=int(linespace * 2.0), indent=0)

    # rotița mouse-ului nu trebuie să schimbe valori când derulezi panoul
    for cls in ("TSpinbox", "TCombobox", "TScale"):
        root.unbind_class(cls, "<MouseWheel>")


# ---------------------------------------------------------------- iconițele din lista de elemente
def layer_icon(root, kind: str, size: int) -> ImageTk.PhotoImage:
    """O iconiță mică pentru fiecare tip de element: text, imagine, poză din CSV, desen."""
    colors = {"text": ("#ecebfc", ACCENT), "image": ("#e3f4ec", "#15803d"),
              "photo": ("#fdf0dc", "#b45309"), "draw": ("#fce7f3", "#be185d")}
    bg, fg = colors.get(kind, colors["text"])
    img, d = _canvas(size, size)
    s = size * K
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=s * .26, fill=bg)
    lw = int(s * .09)
    if kind == "text":                                         # litera T
        d.line([(s * .3, s * .3), (s * .7, s * .3)], fill=fg, width=lw)
        d.line([(s * .5, s * .3), (s * .5, s * .72)], fill=fg, width=lw)
    elif kind == "image":                                      # munte + soare
        d.polygon([(s * .2, s * .74), (s * .42, s * .44), (s * .58, s * .62), (s * .66, s * .54), (s * .8, s * .74)],
                  fill=fg)
        d.ellipse((s * .6, s * .22, s * .76, s * .38), fill=fg)
    elif kind == "photo":                                      # om (cap + umeri)
        d.ellipse((s * .38, s * .2, s * .62, s * .44), fill=fg)
        d.pieslice((s * .24, s * .5, s * .76, s * 1.0), 180, 360, fill=fg)
    else:                                                      # linie ondulată (pensulă)
        pts = [(s * (.2 + .6 * i / 12), s * (.55 - .18 * math.sin(i / 12 * 6.28))) for i in range(13)]
        d.line(pts, fill=fg, width=int(s * .1), joint="curve")
    return _done(root, img, size, size)
