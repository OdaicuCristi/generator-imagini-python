"""Interfața grafică (Tkinter).

Fereastra are patru zone:
  - sus: titlul și acțiunile principale (Exemplu, Deschide, Salvează, Anulează, Refă, Generează);
  - stânga: un panou cu 4 file, în ordinea pașilor: 1 Date, 2 Template, 3 Elemente, 4 Export;
  - dreapta: previzualizarea. Elementele se mută cu mouse-ul, imaginile se redimensionează
    din colțul dreapta-jos, iar deasupra se alege rândul din CSV care se vede;
  - jos: bara de stare, cu mesaje scurte („CSV încărcat: 5 rânduri”).

Interfața nu desenează nimic singură: cere imaginea de la `Renderer` (render.py),
același motor folosit și la export, deci ce vezi e exact ce se generează.
"""
from __future__ import annotations

import math
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from . import fonts, sabloane, theme
from .csvdata import read_csv, write_csv
from .demo import demo_project
from .export import FORMATS, export_all, file_name_for, render_row
from .history import History, capture, restore
from .model import Adjust, DrawLayer, ImageLayer, Project, TextLayer, copy_layer, open_image
from .render import Renderer, photo_report
from .theme import ACCENT, BORDER, FIELD, GUIDE, MUTED, PANEL, STAGE, STAGE_SHADOW, STAGE_TEXT, TEXT

# (cheie din model, eticheta din interfață, minim, maxim, unitate)
ADJUST_DEFS = [
    ("brightness", "Luminozitate", 0, 200, "%"),
    ("contrast", "Contrast", 0, 200, "%"),
    ("saturation", "Saturație", 0, 200, "%"),
    ("grayscale", "Alb-negru", 0, 100, "%"),
    ("blur", "Estompare", 0, 20, "px"),
]
# (valoarea din model, eticheta din listă)
ALIGN = [("left", "Stânga"), ("center", "Centru"), ("right", "Dreapta")]
OVERFLOW = [("shrink", "Micșorează"), ("wrap", "Rând nou"), ("none", "Nimic")]
FIT = [("cover", "Umple"), ("contain", "Încape"), ("stretch", "Întinde")]
SHAPE = [("rect", "Dreptunghi"), ("rounded", "Rotunjit"), ("circle", "Cerc")]
SOURCE = [("fixed", "Fixă"), ("column", "Din CSV")]
FORMAT_LABELS = [("png", "PNG"), ("jpeg", "JPG"), ("webp", "WEBP")]
SCALES = [(0.5, "50%"), (1.0, "100%"), (1.5, "150%"), (2.0, "200%")]
IMAGE_TYPES = [("Imagini", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff"), ("Toate fișierele", "*.*")]

# biții din `event.state` pentru tastele Shift și Alt
SHIFT = 0x0001
ALT = 0x20000 if sys.platform.startswith("win") else 0x0008

CHECKPOINT_DELAY = 400  # ms după ultima modificare până se salvează un pas în istoric
# culorile rapide ale pensulei
BRUSH_COLORS = ["#111827", "#ffffff", "#e11d48", "#f59e0b", "#16a34a", "#2563eb", "#7c3aed", "#9a3412"]


# ---------------------------------------------------------------- widget-uri ajutătoare
class ScrollFrame(ttk.Frame):
    """Un cadru cu bară de derulare verticală (conținutul fiecărei file din stânga)."""

    def __init__(self, master):
        super().__init__(master, style="Page.TFrame")
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, bg=theme.BG)
        # bara de derulare are mereu locul ei rezervat (o fâșie îngustă în dreapta). Dacă ar ocupa loc doar
        # când apare, conținutul s-ar îngusta, textele s-ar rupe altfel pe rânduri, înălțimea s-ar schimba
        # și bara ar apărea și dispărea la nesfârșit.
        self.gutter = ttk.Frame(self, style="Page.TFrame", width=theme.font_px())
        self.gutter.pack(side="right", fill="y")
        self.gutter.pack_propagate(False)
        self.vbar = ttk.Scrollbar(self.gutter, orient="vertical", command=self.canvas.yview,
                                  style="Page.Vertical.TScrollbar")
        self.inner = ttk.Frame(self.canvas, style="Page.TFrame")
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        # rotița derulează doar cât timp mouse-ul e deasupra acestui panou
        self.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._on_wheel))
        self.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _on_inner(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._toggle_bar()

    def _on_canvas(self, e):
        self.canvas.itemconfigure(self.window, width=e.width)
        self._toggle_bar()

    def _toggle_bar(self):
        """Bara de derulare apare doar când conținutul nu încape."""
        needed = self.inner.winfo_reqheight() > self.canvas.winfo_height() > 1
        if needed and not self.vbar.winfo_ismapped():
            self.vbar.pack(fill="both", expand=True)
        elif not needed and self.vbar.winfo_ismapped():
            self.vbar.pack_forget()
            self.canvas.yview_moveto(0)

    def _on_wheel(self, e):
        w = e.widget
        if isinstance(w, str) or isinstance(w, (ttk.Treeview, tk.Text, tk.Listbox)):
            return  # tabelul, lista și câmpul de text se derulează singure
        if self.inner.winfo_reqheight() <= self.canvas.winfo_height():
            return  # conținutul încape, nu are ce derula
        self.canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")


class Tooltip:
    """Un mesaj mic care apare când ții mouse-ul deasupra unui buton."""

    def __init__(self, widget, text: str):
        self.widget, self.text = widget, text
        self.tip = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e):
        self._cancel()
        self.job = self.widget.after(450, self._show)

    def _cancel(self):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None

    def _show(self):
        self.job = None
        if self.tip or not self.widget.winfo_exists():
            return
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)  # fără bara de titlu
        tk.Label(tw, text=self.text, bg=TEXT, fg="white", padx=8, pady=4, font=theme.font("small")).pack()
        tw.update_idletasks()
        x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2 - tw.winfo_width() // 2
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        tw.geometry(f"+{x}+{y}")

    def _hide(self, _e=None):
        self._cancel()
        if self.tip:
            self.tip.destroy()
            self.tip = None


class ColorButton(tk.Frame):
    """Un pătrat colorat, cu un chenar gri subțire (ca să se vadă și albul); la click se alege culoarea."""

    def __init__(self, master, color: str, on_change):
        super().__init__(master, bg="#c5cad4", padx=1, pady=1)
        self.swatch = tk.Button(self, width=4, height=1, relief="flat", bd=0, cursor="hand2", command=self._pick)
        self.swatch.pack(fill="both", expand=True)
        self.on_change = on_change
        self.color = "#000000"
        self.set(color)

    def set(self, color: str) -> None:
        try:
            self.swatch.configure(bg=color, activebackground=color)
            self.color = color
        except tk.TclError:  # culoare invalidă (ex. dintr-un proiect stricat)
            self.swatch.configure(bg="#000000", activebackground="#000000")

    def _pick(self):
        _rgb, hexcolor = colorchooser.askcolor(color=self.color, parent=self, title="Alege culoarea")
        if hexcolor:
            self.set(hexcolor)
            self.on_change(hexcolor)


class BlankDialog(simpledialog.Dialog):
    """Fereastra pentru crearea unei pânze goale (lățime, înălțime, culoare)."""

    def body(self, master):
        self.result = None
        ttk.Label(master, text="Lățime (px)").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Label(master, text="Înălțime (px)").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Label(master, text="Culoare").grid(row=2, column=0, sticky="w", pady=3)
        self.w = tk.StringVar(value="1200")
        self.h = tk.StringVar(value="800")
        e = ttk.Spinbox(master, from_=16, to=8000, textvariable=self.w, width=8)
        e.grid(row=0, column=1, padx=6)
        ttk.Spinbox(master, from_=16, to=8000, textvariable=self.h, width=8).grid(row=1, column=1, padx=6)
        self.color = ColorButton(master, "#ffffff", lambda c: None)
        self.color.grid(row=2, column=1, sticky="w", padx=6)
        return e

    def validate(self):
        try:
            w, h = int(self.w.get()), int(self.h.get())
        except ValueError:
            messagebox.showerror("Pânză goală", "Lățimea și înălțimea trebuie să fie numere.", parent=self)
            return False
        if not (16 <= w <= 8000 and 16 <= h <= 8000):
            messagebox.showerror("Pânză goală", "Dimensiunile trebuie să fie între 16 și 8000 px.", parent=self)
            return False
        self._values = (w, h, self.color.color)
        return True

    def apply(self):
        self.result = self._values


def hint(parent, text: str = "", style: str = "Hint.TLabel") -> ttk.Label:
    """O etichetă gri, mică, al cărei text se rupe pe rânduri după lățimea panoului."""
    lbl = ttk.Label(parent, text=text, style=style, justify="left")

    lbl.bind("<Map>", lambda e: _rewrap(lbl), add="+")
    if not hasattr(parent, "_hints"):  # o singură legătură pe părinte, oricâte indicii conține
        parent._hints = []
        parent.bind("<Configure>", lambda e: [_rewrap(h) for h in parent._hints], add="+")
    parent._hints = [h for h in parent._hints if h.winfo_exists()] + [lbl]
    return lbl


def _rewrap(lbl) -> None:
    """Stabilește unde se rupe textul unei indicații pe rânduri.

    Lățimea se ia de la pagina din stânga (ScrollFrame), care nu depinde de conținut. Dacă s-ar lua de la
    etichetă sau de la cadrul ei, ruperea ar schimba lățimea cadrului, care ar schimba ruperea… și
    interfața ar intra într-o buclă. Marginile din dreapta sunt egale cu cele din stânga (cardurile
    au aceeași distanță pe ambele părți), deci lățimea = pagina − 2 × distanța de la marginea paginii."""
    if not lbl.winfo_exists():
        return
    page = lbl.master
    while page is not None and not isinstance(page, ScrollFrame):
        page = page.master
    if page is not None:
        left = lbl.winfo_rootx() - page.canvas.winfo_rootx()
        w = page.canvas.winfo_width() - 2 * left - 4
    else:
        w = lbl.master.winfo_width() - 2 * lbl.winfo_x() - 4
    w = max(50, w)
    if int(str(lbl.cget("wraplength")) or 0) != w:
        lbl.configure(wraplength=w)


def fmt_num(v) -> str:
    """12.0 -> "12", 12.5 -> "12.5" (fără zerouri inutile)."""
    v = float(v)
    return str(int(v)) if v.is_integer() else f"{v:.2f}".rstrip("0").rstrip(".")


def open_path(path: Path) -> None:
    """Deschide un folder în Explorer / Finder / managerul de fișiere."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError:
        pass


def rounded_rect(cv: tk.Canvas, x0, y0, x1, y1, r, **kw):
    """Dreptunghi cu colțuri rotunjite pe un Canvas (poligon „netezit”)."""
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


# ---------------------------------------------------------------- aplicația
class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.project = Project()
        self.renderer = Renderer()
        self.history = History()
        self.selected_id = None        # id-ul elementului selectat
        self.current = 0               # rândul din CSV afișat în previzualizare
        self.boxes = {}                # id element -> Box (unde e desenat, pentru click-uri)
        self.preview_scale = 1.0       # cât de mică e previzualizarea față de template
        self.offset = (0.0, 0.0)       # colțul imaginii pe Canvas
        self.photo = None              # PhotoImage-ul afișat (trebuie păstrat, altfel dispare)
        self.drag = None               # ce se trage cu mouse-ul acum (mutare / redimensionare)
        self.guides = []               # liniile de aliniere la centru afișate în timpul tragerii
        self._preview_pending = False
        self._checkpoint_job = None
        self._syncing = False          # True cât timp interfața e actualizată din cod (nu de utilizator)
        self.prop_vars = {}
        self.list_ids = []
        self.export_cancel = threading.Event()
        self.export_queue: queue.Queue = queue.Queue()
        self.exporting = False
        # pensula: modul („pen” = desenează, „eraser” = șterge linii, „move” = mută tot desenul), culoarea, grosimea
        self.brush_mode = "pen"
        self.brush_color = "#e11d48"
        self.brush_size = 8

        self._setup_window()
        self._build_ui()
        self._bind_keys()
        self.refresh_all()
        self.reset_history()

    # ------------------------------------------------------------ fereastra și stilurile
    def _setup_window(self):
        r = self.root
        r.title("Generator de imagini")
        # Tk raportează scalarea în pixeli pe punct (1.333 la 100%); o transformăm în 1.0 / 1.25 / 1.5…
        self.ui_scale = max(1.0, float(r.tk.call("tk", "scaling")) / (96 / 72))
        s = self.ui_scale
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        w, h = int(1400 * s), int(880 * s)
        r.minsize(min(int(1000 * s), sw - 80), min(int(620 * s), sh - 160))
        if w >= sw - 80 or h >= sh - 160:
            r.geometry(f"{sw - 80}x{sh - 160}+20+20")
            try:
                r.state("zoomed")  # ecranul e prea mic pentru mărimea dorită: fereastra se maximizează
            except tk.TclError:
                pass
        else:
            r.geometry(f"{w}x{h}+40+30")
        theme.setup(r, s)
        r.configure(bg=theme.BG)

    def px(self, n: float) -> int:
        """Transformă o distanță gândită la 100% în pixeli reali (ecranele cu scalare 125%, 150%…)."""
        return max(1, int(round(n * self.ui_scale)))

    # ------------------------------------------------------------ construirea interfeței
    def _build_ui(self):
        self._build_header()
        ttk.Separator(self.root).pack(fill="x")
        self.status = ttk.Label(self.root, text="", style="Status.TLabel", anchor="w")
        self.status.pack(side="bottom", fill="x")
        ttk.Separator(self.root).pack(side="bottom", fill="x")

        paned = ttk.PanedWindow(self.root, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ttk.Frame(paned, style="Page.TFrame")
        self.tabs = ttk.Notebook(left)
        self.tabs.pack(fill="both", expand=True)
        self.pages = {}
        for key, title in (("data", "1 · Date"), ("template", "2 · Template"),
                           ("layers", "3 · Elemente"), ("export", "4 · Export")):
            page = ScrollFrame(self.tabs)
            page.canvas.configure(width=self.px(430))
            self.tabs.add(page, text=title)
            self.pages[key] = page
        right = ttk.Frame(paned)
        paned.add(left, weight=0)
        paned.add(right, weight=1)

        self._build_data(self.pages["data"].inner)
        self._build_template(self.pages["template"].inner)
        self._build_layers(self.pages["layers"].inner)
        self._build_export(self.pages["export"].inner)
        self._build_stage(right)

    def _build_header(self):
        px = self.px
        h = ttk.Frame(self.root, style="Header.TFrame", padding=(px(14), px(8)))
        h.pack(fill="x")
        size = px(30)
        logo = tk.Canvas(h, width=size, height=size, bg=PANEL, highlightthickness=0)
        rounded_rect(logo, 0, 0, size, size, px(8), fill=ACCENT, outline="")
        # două „cartonașe” suprapuse: o imagine repetată
        logo.create_rectangle(size * .34, size * .22, size * .80, size * .60, outline="white", width=max(1, px(2)))
        logo.create_rectangle(size * .20, size * .40, size * .66, size * .78, fill="white", outline="white")
        logo.pack(side="left")
        ttk.Label(h, text="Generator de imagini", style="Title.TLabel").pack(side="left", padx=(px(10), 0))

        # butoanele din dreapta (se pun de la dreapta spre stânga)
        ttk.Button(h, text="Generează imaginile", style="Accent.TButton", command=self.export_zip).pack(side="right")
        ttk.Separator(h, orient="vertical").pack(side="right", fill="y", padx=px(8), pady=px(4))
        self.btn_redo = ttk.Button(h, text="↷", width=2, style="ToolIcon.TButton", command=self.redo)
        self.btn_redo.pack(side="right")
        self.btn_undo = ttk.Button(h, text="↶", width=2, style="ToolIcon.TButton", command=self.undo)
        self.btn_undo.pack(side="right")
        Tooltip(self.btn_undo, "Anulează (Ctrl+Z)")
        Tooltip(self.btn_redo, "Refă (Ctrl+Y)")
        ttk.Separator(h, orient="vertical").pack(side="right", fill="y", padx=px(8), pady=px(4))
        for text, cmd, tip in (("Salvează", self.save_project, "Salvează proiectul (Ctrl+S)"),
                               ("Deschide", self.open_project, "Deschide un proiect (Ctrl+O)"),
                               ("Șabloane ▾", None, "Diplomă, ecuson, invitație, certificat…")):
            b = ttk.Button(h, text=text, style="Tool.TButton", command=cmd)
            if cmd is None:  # butonul de șabloane deschide un meniu chiar sub el
                b.configure(command=lambda b=b: self.show_templates_menu(b))
            b.pack(side="right")
            Tooltip(b, tip)

    def _section(self, parent, title: str, first: bool = False, action=None):
        """Un bloc din panoul din stânga: titlu (+ un link opțional în dreapta) și conținutul lui."""
        px = self.px
        card = ttk.Frame(parent, style="Card.TFrame", padding=(px(16), px(13), px(16), px(16)))
        card.pack(fill="x", padx=px(12), pady=(px(4) if first else px(6), px(6)))
        head = ttk.Frame(card)
        head.pack(fill="x", pady=(0, px(10)))
        title_label = ttk.Label(head, text=title, style="Section.TLabel")
        title_label.pack(side="left")
        if action:
            text, cmd = action
            ttk.Button(head, text=text, style="Link.TButton", command=cmd).pack(side="right")
        body = ttk.Frame(card)
        body.pack(fill="x")
        body.columnconfigure(0, weight=1)
        body.title_label = title_label
        body.card = card
        return body

    # ------------------------------------------------ fila 1: Date
    def _build_data(self, page):
        px = self.px
        f = self._section(page, "Fișierul CSV", first=True)
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Button(row, text="Alege CSV…", style="Accent.TButton", command=self.choose_csv).pack(
            side="left", fill="x", expand=True)
        ttk.Button(row, text="Tabel nou…", command=self.new_table).pack(side="left", padx=(px(6), 0))
        self.csv_info = hint(f)
        self.csv_info.pack(fill="x", pady=(px(6), 0))

        f = self._section(page, "Tabel")
        border = ttk.Frame(f, style="Box.TFrame", padding=px(4))
        border.pack(fill="x")
        self.tree = ttk.Treeview(border, show="headings", height=9, selectmode="browse")
        ys = ttk.Scrollbar(border, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(border, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        border.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", self._on_tree_double)

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(px(8), 0))
        self.btn_add_row = ttk.Button(row, text="+ Rând", command=self.add_row)
        self.btn_add_row.pack(side="left")
        self.btn_del_row = ttk.Button(row, text="− Rând", command=self.delete_row)
        self.btn_del_row.pack(side="left", padx=px(6))
        self.btn_save_csv = ttk.Button(row, text="Salvează CSV…", command=self.save_csv)
        self.btn_save_csv.pack(side="right")
        hint(f, "Dublu-click pe o celulă ca s-o modifici.").pack(fill="x", pady=(px(6), 0))

    # ------------------------------------------------ fila 2: Template
    def _build_template(self, page):
        px = self.px
        f = self._section(page, "Imagine", first=True)
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Button(row, text="Alege imaginea…", style="Accent.TButton", command=self.choose_template).pack(
            side="left", fill="x", expand=True)
        ttk.Button(row, text="Pânză goală…", command=self.blank_template).pack(side="left", padx=(px(6), 0))
        self.tpl_info = hint(f)
        self.tpl_info.pack(fill="x", pady=(px(6), 0))

        f = self._section(page, "Ajustări", action=("Resetează", self.reset_adjust))
        f.columnconfigure(0, weight=0)  # etichetele cât e nevoie, glisoarele restul
        f.columnconfigure(1, weight=1)
        self.adjust_widgets = {}
        for i, (key, label, lo, hi, unit) in enumerate(ADJUST_DEFS):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", padx=(0, px(10)), pady=px(2))
            val = ttk.Label(f, width=6, anchor="e", style="Muted.TLabel")
            sc = ttk.Scale(f, from_=lo, to=hi, orient="horizontal",
                           command=lambda v, k=key, u=unit, lbl=val: self._on_adjust(k, v, u, lbl))
            sc.grid(row=i, column=1, sticky="ew", pady=px(2))
            val.grid(row=i, column=2, sticky="e")
            self.adjust_widgets[key] = (sc, val, unit)

        f = self._section(page, "Chenar")
        b = ttk.Frame(f)
        b.pack(fill="x")
        ttk.Label(b, text="Grosime (px)").pack(side="left")
        self.border_var = tk.StringVar(value="0")
        ttk.Spinbox(b, from_=0, to=500, textvariable=self.border_var, width=6).pack(side="left", padx=px(8))
        self.border_var.trace_add("write", self._on_border)
        ttk.Label(b, text="Culoare").pack(side="left", padx=(px(8), px(8)))
        self.border_color = ColorButton(b, "#1f2937", self._on_border_color)
        self.border_color.pack(side="left", ipady=px(2))
        ttk.Frame(page, height=px(14), style="Page.TFrame").pack()

    # ------------------------------------------------ fila 3: Elemente
    def _build_layers(self, page):
        px = self.px
        f = self._section(page, "Adaugă", first=True)
        rows = [ttk.Frame(f), ttk.Frame(f)]
        rows[0].pack(fill="x")
        rows[1].pack(fill="x", pady=(px(6), 0))
        for i, (text, cmd) in enumerate((("+ Text", self.add_text), ("+ Imagine", self.add_fixed_image),
                                         ("+ Poză din CSV", self.add_column_photo), ("✎ Desen", self.add_drawing))):
            ttk.Button(rows[i // 2], text=text, command=cmd).pack(
                side="left", fill="x", expand=True, padx=(0, px(3)) if i % 2 == 0 else (px(3), 0))

        f = self._section(page, "Elemente")
        lf = ttk.Frame(f)
        lf.pack(fill="x")
        border = ttk.Frame(lf, style="Box.TFrame", padding=px(4))
        border.pack(side="left", fill="both", expand=True)
        # lista e un Treeview cu o singură coloană: permite iconițe și rânduri mai înalte decât un Listbox
        self.layer_list = ttk.Treeview(border, show="tree", height=6, selectmode="browse", style="Layers.Treeview")
        self.layer_list.column("#0", stretch=True, width=px(200))
        self.layer_list.tag_configure("hidden", foreground="#9ca3af")
        self.layer_list.pack(fill="both", expand=True)
        self.layer_list.bind("<<TreeviewSelect>>", self._on_list_select)
        self.layer_icons = {k: theme.layer_icon(self.root, k, px(20)) for k in ("text", "image", "photo", "draw")}
        bf = ttk.Frame(lf)
        bf.pack(side="left", fill="y", padx=(px(4), 0))
        for text, tip, cmd in (("↑", "Mută deasupra", lambda: self.move_layer(1)),
                               ("↓", "Mută dedesubt", lambda: self.move_layer(-1)),
                               ("⧉", "Duplică (Ctrl+D)", self.duplicate_layer),
                               ("◐", "Ascunde / arată", self.toggle_layer),
                               ("✕", "Șterge (Delete)", self.delete_layer)):
            b = ttk.Button(bf, text=text, width=3, style="Icon.TButton", command=cmd)
            b.pack()
            Tooltip(b, tip)

        self.props_section = self._section(page, "Proprietăți")
        self.props = ttk.Frame(self.props_section)
        self.props.pack(fill="x")
        for c in (1, 3):
            self.props.columnconfigure(c, weight=1)
        ttk.Frame(page, height=px(14), style="Page.TFrame").pack()

    # ------------------------------------------------ fila 4: Export
    def _build_export(self, page):
        px = self.px
        f = self._section(page, "Nume fișiere", first=True)
        self.pattern_var = tk.StringVar(value=self.project.export.pattern)
        self.pattern_entry = ttk.Entry(f, textvariable=self.pattern_var)
        self.pattern_entry.pack(fill="x")
        self.name_chips = ttk.Frame(f)
        self.name_chips.pack(fill="x", pady=(px(6), 0))
        self.name_example = hint(f)
        self.name_example.pack(fill="x", pady=(px(6), 0))
        self.pattern_var.trace_add("write", self._on_pattern)

        f = self._section(page, "Format")
        g = ttk.Frame(f)
        g.pack(fill="x")
        for c, text in enumerate(("Tip", "Calitate", "Mărime")):
            ttk.Label(g, text=text, style="Muted.TLabel").grid(row=0, column=c, sticky="w", padx=(0 if c == 0 else px(6), 0))
            g.columnconfigure(c, weight=1, uniform="fmt")
        self.format_cb = ttk.Combobox(g, state="readonly", width=8, values=[l for _, l in FORMAT_LABELS])
        self.format_cb.grid(row=1, column=0, sticky="ew")
        self.format_cb.bind("<<ComboboxSelected>>", self._on_format)
        self.quality_var = tk.StringVar(value="92")
        ttk.Spinbox(g, from_=10, to=100, textvariable=self.quality_var, width=6).grid(
            row=1, column=1, sticky="ew", padx=(px(6), 0))
        self.quality_var.trace_add("write", self._on_quality)
        self.scale_cb = ttk.Combobox(g, state="readonly", width=8, values=[l for _, l in SCALES])
        self.scale_cb.grid(row=1, column=2, sticky="ew", padx=(px(6), 0))
        self.scale_cb.bind("<<ComboboxSelected>>", self._on_scale)
        hint(f, "Calitatea contează doar la JPG și WEBP.").pack(fill="x", pady=(px(6), 0))

        f = self._section(page, "Generează")
        ttk.Button(f, text="Generează ZIP…", style="Accent.TButton", command=self.export_zip).pack(fill="x")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(px(6), 0))
        ttk.Button(row, text="În folder…", command=self.export_folder).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Doar imaginea curentă…", command=self.export_current).pack(
            side="left", fill="x", expand=True, padx=(px(6), 0))

        self.export_box = ttk.Frame(f)
        self.progress = ttk.Progressbar(self.export_box, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True)
        self.progress_label = ttk.Label(self.export_box, width=9, anchor="e", style="Muted.TLabel")
        self.progress_label.pack(side="left", padx=px(6))
        ttk.Button(self.export_box, text="Anulează", command=self.export_cancel.set).pack(side="left")
        ttk.Frame(page, height=px(14), style="Page.TFrame").pack()

    # ------------------------------------------------ previzualizarea (dreapta)
    def _build_stage(self, parent):
        px = self.px
        bar = ttk.Frame(parent, style="Toolbar.TFrame", padding=(px(10), px(6)))
        bar.pack(fill="x")
        self.btn_prev = ttk.Button(bar, text="◀", width=3, style="Icon.TButton",
                                   command=lambda: self.set_current(self.current - 1))
        self.btn_prev.pack(side="left")
        self.row_label = ttk.Label(bar, text="", style="Section.TLabel")
        self.row_label.pack(side="left", padx=px(6))
        self.btn_next = ttk.Button(bar, text="▶", width=3, style="Icon.TButton",
                                   command=lambda: self.set_current(self.current + 1))
        self.btn_next.pack(side="left")
        Tooltip(self.btn_prev, "Rândul anterior (PageUp)")
        Tooltip(self.btn_next, "Rândul următor (PageDown)")
        self.row_name = ttk.Label(bar, text="", style="Muted.TLabel")
        self.row_name.pack(side="left", padx=px(10))
        self.zoom_label = ttk.Label(bar, text="", style="Muted.TLabel")
        self.zoom_label.pack(side="right")
        ttk.Separator(parent).pack(fill="x")

        self.cv = tk.Canvas(parent, bg=STAGE, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Configure>", lambda e: self.schedule_preview())
        self.cv.bind("<ButtonPress-1>", self._on_press)
        self.cv.bind("<B1-Motion>", self._on_drag)
        self.cv.bind("<ButtonRelease-1>", self._on_release)
        self.cv.bind("<Motion>", self._on_hover)

        # ce se vede când nu există încă un template
        self.empty = tk.Frame(self.cv, bg=STAGE)
        tk.Label(self.empty, text="Începe cu o imagine template", bg=STAGE, fg="white",
                 font=theme.font("big")).pack()
        tk.Label(self.empty, text="sau pornește de la un șablon gata făcut (diplomă, ecuson, invitație…)", bg=STAGE, fg=STAGE_TEXT,
                 font=theme.font("base")).pack(pady=(px(4), px(14)))
        row = tk.Frame(self.empty, bg=STAGE)
        row.pack()
        ttk.Button(row, text="Alege imaginea…", style="Stage.Accent.TButton", command=self.choose_template).pack(side="left")
        tb = ttk.Button(row, text="Alege un șablon ▾", style="Stage.TButton")
        tb.configure(command=lambda: self.show_templates_menu(tb))
        tb.pack(side="left", padx=(px(8), 0))

    def _bind_keys(self):
        r = self.root
        r.bind_all("<Control-o>", lambda e: self.open_project())
        r.bind_all("<Control-s>", lambda e: self.save_project())
        for seq in ("<Control-z>", "<Control-Z>"):
            r.bind_all(seq, lambda e: self._shortcut(self.undo))
        for seq in ("<Control-y>", "<Control-Y>"):
            r.bind_all(seq, lambda e: self._shortcut(self.redo))
        for seq in ("<Control-d>", "<Control-D>"):
            r.bind_all(seq, lambda e: self._shortcut(self.duplicate_layer, inputs_too=False))
        r.bind_all("<KeyPress>", self._on_key)

    def _typing(self) -> bool:
        """True dacă utilizatorul scrie acum într-un câmp (atunci tastele nu mută elementele)."""
        focus = self.root.focus_get()
        return isinstance(focus, (tk.Entry, ttk.Entry, tk.Text, tk.Listbox, tk.Spinbox, ttk.Treeview, ttk.Notebook))

    def _shortcut(self, action, inputs_too=True):
        focus = self.root.focus_get()
        if isinstance(focus, tk.Text):
            return None  # câmpul de text are propriul Ctrl+Z
        if not inputs_too and self._typing():
            return None
        action()
        return "break"

    # ------------------------------------------------------------ utilitare
    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def selected(self):
        return self.project.find(self.selected_id)

    def current_row(self):
        rows = self.project.rows
        return rows[self.current] if 0 <= self.current < len(rows) else None

    def error(self, title: str, exc) -> None:
        messagebox.showerror(title, str(exc), parent=self.root)

    # ------------------------------------------------------------ istoricul (Anulează / Refă)
    def reset_history(self):
        """Pornește istoricul de la starea curentă (după deschiderea unui proiect, CSV sau template)."""
        if self._checkpoint_job:
            self.root.after_cancel(self._checkpoint_job)
            self._checkpoint_job = None
        self.history.reset(capture(self.project))
        self._refresh_history_buttons()

    def _queue_checkpoint(self):
        """Salvează un pas în istoric la scurt timp după ultima modificare."""
        if self._checkpoint_job:
            self.root.after_cancel(self._checkpoint_job)
        self._checkpoint_job = self.root.after(CHECKPOINT_DELAY, self._checkpoint)

    def _checkpoint(self):
        self._checkpoint_job = None
        if self.drag:  # în timpul tragerii nu salvăm fiecare pixel; se salvează la eliberarea mouse-ului
            return
        if self.history.push(capture(self.project)):
            self._refresh_history_buttons()

    def _flush_checkpoint(self):
        if self._checkpoint_job:
            self.root.after_cancel(self._checkpoint_job)
            self._checkpoint_job = None
        self.history.push(capture(self.project))

    def undo(self):
        self._flush_checkpoint()  # o modificare foarte recentă trebuie să intre în istoric înainte de anulare
        state = self.history.undo()
        if state is not None:
            self._apply_state(state)
            self.set_status("Anulat.")

    def redo(self):
        self._flush_checkpoint()
        state = self.history.redo()
        if state is not None:
            self._apply_state(state)
            self.set_status("Refăcut.")

    def _apply_state(self, state):
        p = self.project
        rows_changed = state.rows != p.rows or state.headers != p.headers
        restore(p, state)
        if p.find(self.selected_id) is None:
            self.selected_id = None
        if rows_changed:
            self.current = min(self.current, max(0, len(p.rows) - 1))
            self.refresh_csv()
            self.refresh_name_chips()
        self.sync_template_controls()
        self.refresh_layers()
        self.build_props()
        self.refresh_nav()
        self.schedule_preview()
        self._refresh_history_buttons()

    def _refresh_history_buttons(self):
        self.btn_undo.state(["!disabled"] if self.history.can_undo else ["disabled"])
        self.btn_redo.state(["!disabled"] if self.history.can_redo else ["disabled"])

    # ------------------------------------------------------------ previzualizare
    def schedule_preview(self) -> None:
        """Cere o redesenare. Mai multe cereri la rând (ex. în timpul tragerii) devin una singură."""
        if not self._preview_pending:
            self._preview_pending = True
            self.root.after(10, self._render_preview)

    def _render_preview(self) -> None:
        self._preview_pending = False
        if not self.drag:
            self._queue_checkpoint()
        cv = self.cv
        cw, ch = max(1, cv.winfo_width()), max(1, cv.winfo_height())
        cv.delete("all")
        p = self.project
        if p.template is None:
            cv.create_window(cw / 2, ch / 2, window=self.empty)
            self.zoom_label.configure(text="")
            return
        margin = self.px(28)
        s = max(0.02, min((cw - 2 * margin) / p.width, (ch - 2 * margin) / p.height, 1.0))
        try:
            img, self.boxes = self.renderer.render(p, self.current_row(), scale=s, preview=True)
        except Exception as exc:  # o eroare de desenare nu trebuie să blocheze interfața
            cv.create_text(cw / 2, ch / 2, text=f"Eroare la desenare:\n{exc}", fill="#fca5a5")
            return
        self.preview_scale = s
        ox, oy = (cw - img.width) / 2, (ch - img.height) / 2
        self.offset = (ox, oy)
        self.photo = ImageTk.PhotoImage(img)
        cv.create_image(0, 0, image=self._stage_background(cw, ch, round(ox), round(oy), img.width, img.height),
                        anchor="nw")
        cv.create_image(ox, oy, image=self.photo, anchor="nw")
        self.zoom_label.configure(text=f"{p.width} × {p.height} px · {round(s * 100)}%")
        self._draw_overlay()

    def _stage_background(self, cw, ch, ox, oy, iw, ih):
        """Fundalul previzualizării: puncte fine și o umbră moale sub imagine.
        Se desenează doar când se schimbă mărimea sau poziția (la tragerea elementelor rămâne aceeași)."""
        key = (cw, ch, ox, oy, iw, ih)
        if getattr(self, "_bg_key", None) != key:
            bg = Image.new("RGB", (cw, ch), STAGE)
            d = ImageDraw.Draw(bg)
            step, r = self.px(22), max(1, self.px(1))
            for y in range(step // 2, ch, step):
                for x in range(step // 2, cw, step):
                    d.ellipse((x - r, y - r, x + r, y + r), fill=theme.STAGE_DOT)
            blur = self.px(14)
            shadow = Image.new("L", (iw + 4 * blur, ih + 4 * blur), 0)
            ImageDraw.Draw(shadow).rectangle((2 * blur, 2 * blur, 2 * blur + iw, 2 * blur + ih), fill=150)
            shadow = shadow.filter(ImageFilter.GaussianBlur(blur / 2))
            bg.paste(Image.new("RGB", shadow.size, STAGE_SHADOW), (ox - 2 * blur, oy - 2 * blur + self.px(6)), shadow)
            self._bg_key, self._bg_photo = key, ImageTk.PhotoImage(bg)
        return self._bg_photo

    def _to_screen(self, x, y):
        """Din pixeli de template în pixeli de Canvas."""
        return self.offset[0] + x * self.preview_scale, self.offset[1] + y * self.preview_scale

    def _draw_overlay(self) -> None:
        """Liniile de aliniere și conturul elementului selectat, peste imagine."""
        cv, p = self.cv, self.project
        for g in self.guides:
            if g == "v":
                (x0, y0), (x1, y1) = self._to_screen(p.width / 2, 0), self._to_screen(p.width / 2, p.height)
            else:
                (x0, y0), (x1, y1) = self._to_screen(0, p.height / 2), self._to_screen(p.width, p.height / 2)
            cv.create_line(x0, y0, x1, y1, fill=GUIDE, dash=(6, 4), width=self.px(1.5))
        if self.drag and self.drag["mode"] == "paint":
            self.drag["item"] = None
            self._show_stroke()
        layer = self.selected()
        if not layer or layer.hidden or layer.id not in self.boxes:
            return
        b = self.boxes[layer.id]
        if self._brush_active():  # cât timp desenezi, desenul are doar un contur punctat, fără mânere
            pts = [c for pt in b.corners(4 / self.preview_scale) for c in self._to_screen(*pt)]
            cv.create_polygon(pts, outline="#9ca3af", fill="", dash=(4, 4), width=self.px(1))
            return
        pts = [c for pt in b.corners(4 / self.preview_scale) for c in self._to_screen(*pt)]
        cv.create_polygon(pts, outline="white", fill="", width=self.px(3.5))
        cv.create_polygon(pts, outline=ACCENT, fill="", width=self.px(1.5))
        r = self.px(4)
        for i in range(0, 8, 2):
            hx, hy = pts[i], pts[i + 1]
            cv.create_rectangle(hx - r, hy - r, hx + r, hy + r, fill="white", outline=ACCENT, width=self.px(1.5))
        if isinstance(layer, ImageLayer):  # colțul dreapta-jos e „mânerul” de redimensionare
            hx, hy, r = pts[4], pts[5], self.px(6)
            cv.create_rectangle(hx - r, hy - r, hx + r, hy + r, fill=ACCENT, outline="white", width=self.px(1.5))

    def _show_stroke(self):
        """Linia trasă acum, desenată direct pe Canvas (rapid), până la eliberarea mouse-ului."""
        cv, d = self.cv, self.drag
        pts = d["pts"]
        screen = [c for i in range(0, len(pts), 2) for c in self._to_screen(pts[i], pts[i + 1])]
        width = max(1.0, self.brush_size * self.preview_scale)
        if len(screen) == 2:  # un singur punct: o linie de lungime 0 nu se vede, deci desenăm un cerc
            x0, y0 = screen
            screen = [x0, y0, x0 + 0.01, y0]
        if d["item"] is None:
            d["item"] = cv.create_line(*screen, fill=self.brush_color, width=width, capstyle="round",
                                       joinstyle="round", smooth=False)
        else:
            cv.coords(d["item"], *screen)

    def _show_brush_cursor(self, e):
        """Un cerc de mărimea pensulei, care urmărește mouse-ul (roșu la radieră)."""
        self.cv.delete("brush")
        r = max(2.0, self.brush_size * self.preview_scale / 2)
        if self.brush_mode == "eraser":
            r = max(r, self.px(8))
        color = "#ef4444" if self.brush_mode == "eraser" else "white"
        self.cv.create_oval(e.x - r, e.y - r, e.x + r, e.y + r, outline="#111827", width=self.px(3), tags="brush")
        self.cv.create_oval(e.x - r, e.y - r, e.x + r, e.y + r, outline=color, width=self.px(1.2), tags="brush")

    def _erase_at(self, layer, x, y):
        """Radiera șterge liniile întregi pe care le atinge (nu bucăți din ele)."""
        reach = max(self.brush_size / 2, 8 / self.preview_scale)
        lx, ly = x - layer.x, y - layer.y

        def touched(st):
            p, lim = st["points"], reach + st["width"] / 2
            return any(math.hypot(p[i] - lx, p[i + 1] - ly) <= lim for i in range(0, len(p) - 1, 2))
        kept = [st for st in layer.strokes if not touched(st)]
        if len(kept) != len(layer.strokes):
            layer.strokes = kept
            self.layer_changed()

    # ------------------------------------------------------------ mouse și tastatură
    def _point(self, e):
        """Din pixeli de Canvas (unde a dat click) în pixeli de template."""
        s = self.preview_scale
        return (e.x - self.offset[0]) / s, (e.y - self.offset[1]) / s

    def _hit(self, x, y):
        """Elementul de deasupra aflat în punctul (x, y), sau None."""
        pad = 4 / self.preview_scale
        for layer in reversed(self.project.layers):
            b = self.boxes.get(layer.id)
            if not layer.hidden and b and b.contains(x, y, pad):
                return layer
        return None

    def _on_handle(self, layer, x, y) -> bool:
        """True dacă (x, y) e pe colțul dreapta-jos al unei imagini selectate."""
        if not isinstance(layer, ImageLayer) or layer.hidden or layer.id not in self.boxes:
            return False
        b = self.boxes[layer.id]
        lx, ly = b.to_local(x, y)
        r = 10 / self.preview_scale
        return abs(lx - (b.left + b.w)) <= r and abs(ly - (b.top + b.h)) <= r

    def _brush_active(self) -> bool:
        """True când e selectat un desen și pensula sau radiera e aleasă (atunci mouse-ul desenează)."""
        return isinstance(self.selected(), DrawLayer) and self.brush_mode in ("pen", "eraser")

    def _on_press(self, e):
        self.cv.focus_set()
        if self.project.template is None:
            return
        x, y = self._point(e)
        sel = self.selected()
        if self._brush_active():
            if sel.hidden:
                sel.hidden = False
                self.refresh_layers()
            if self.brush_mode == "pen":
                # linia nouă se arată direct pe Canvas cât timp e trasă; în desen intră la eliberarea mouse-ului
                self.drag = {"mode": "paint", "id": sel.id, "pts": [x, y], "item": None}
                self._show_stroke()
            else:
                self.drag = {"mode": "erase", "id": sel.id}
                self._erase_at(sel, x, y)
            return
        if self._on_handle(sel, x, y):
            self.drag = {"mode": "resize", "id": sel.id, "aspect": sel.w / max(1, sel.h)}
            return
        hit = self._hit(x, y)
        self.select(hit.id if hit else None)
        if hit:
            self.tabs.select(self.pages["layers"])  # arată proprietățile elementului
            self.drag = {"mode": "move", "id": hit.id, "dx": x - hit.x, "dy": y - hit.y}

    def _on_drag(self, e):
        if not self.drag:
            return
        layer = self.project.find(self.drag["id"])
        if layer is None:
            return
        x, y = self._point(e)
        p = self.project
        if self.drag["mode"] == "paint":
            pts = self.drag["pts"]
            # un punct nou doar dacă mouse-ul s-a mișcat măcar 1,5 pixeli pe ecran (linii mai ușoare)
            if math.hypot(x - pts[-2], y - pts[-1]) * self.preview_scale >= 1.5:
                pts += [x, y]
                self._show_stroke()
            self._show_brush_cursor(e)
            return
        if self.drag["mode"] == "erase":
            self._erase_at(layer, x, y)
            self._show_brush_cursor(e)
            return
        if self.drag["mode"] == "move":
            nx, ny = x - self.drag["dx"], y - self.drag["dy"]
            snap = 8 / self.preview_scale  # 8 pixeli de ecran
            self.guides = []
            if not e.state & ALT:  # cu Alt apăsat nu se aliniază la centru
                if abs(nx - p.width / 2) < snap:
                    nx = p.width / 2
                    self.guides.append("v")
                if abs(ny - p.height / 2) < snap:
                    ny = p.height / 2
                    self.guides.append("h")
            layer.x, layer.y = round(nx), round(ny)
        else:
            b = self.boxes.get(layer.id)
            lx, ly = b.to_local(x, y) if b else (x - layer.x, y - layer.y)
            w = max(8, abs(lx) * 2)  # imaginea e centrată în (x, y), deci lățimea = 2 × distanța
            h = max(8, abs(ly) * 2)
            if not e.state & SHIFT:  # fără Shift se păstrează proporțiile
                h = w / self.drag["aspect"]
            layer.w, layer.h = round(w), round(h)
        self.schedule_preview()

    def _on_release(self, _e):
        if self.drag and self.drag["mode"] == "paint":
            layer = self.project.find(self.drag["id"])
            if layer is not None:
                pts = self.drag["pts"]
                rel = [round(v - (layer.x if i % 2 == 0 else layer.y), 1) for i, v in enumerate(pts)]
                layer.strokes = layer.strokes + [{"color": self.brush_color, "width": self.brush_size, "points": rel}]
                self.layer_changed()
        if self.drag:
            self.drag = None
            self.guides = []
            self._sync_prop_vars()
            self.schedule_preview()

    def _on_hover(self, e):
        """Schimbă cursorul: săgeți în cruce peste un element, colț peste mânerul de redimensionare."""
        if self.drag or self.project.template is None:
            return
        x, y = self._point(e)
        if self._brush_active():
            self._show_brush_cursor(e)
            if self.cv.cget("cursor") != "crosshair":
                self.cv.configure(cursor="crosshair")
            return
        self.cv.delete("brush")
        if self._on_handle(self.selected(), x, y):
            cursor = "bottom_right_corner"
        elif self._hit(x, y):
            cursor = "fleur"
        else:
            cursor = ""
        if self.cv.cget("cursor") != cursor:
            self.cv.configure(cursor=cursor)

    def _on_key(self, e):
        if self._typing():
            return None
        if e.keysym == "Next":
            self.set_current(self.current + 1)
            return None
        if e.keysym == "Prior":
            self.set_current(self.current - 1)
            return None
        layer = self.selected()
        if not layer:
            return None
        step = 10 if e.state & SHIFT else 1
        moves = {"Left": (-step, 0), "Right": (step, 0), "Up": (0, -step), "Down": (0, step)}
        if e.keysym in moves:
            dx, dy = moves[e.keysym]
            layer.x += dx
            layer.y += dy
            self._sync_prop_vars()
            self.schedule_preview()
            return "break"
        if e.keysym == "Delete":
            self.delete_layer()
        elif e.keysym == "Escape" and self._brush_active():
            self.set_brush_mode("move")  # prima apăsare pe Esc oprește pensula, a doua deselectează
        elif e.keysym == "Escape":
            self.select(None)
        return None

    # ------------------------------------------------------------ date (CSV)
    def choose_csv(self):
        path = filedialog.askopenfilename(parent=self.root, title="Alege fișierul CSV",
                                          filetypes=[("Fișiere CSV", "*.csv *.txt"), ("Toate fișierele", "*.*")])
        if not path:
            return
        try:
            data = read_csv(path)
        except Exception as exc:
            return self.error("CSV", exc)
        if not data.headers:
            return self.error("CSV", "Fișierul CSV este gol.")
        self.apply_csv(data.headers, data.rows, data.delimiter, Path(path).name)
        if not data.rows:
            messagebox.showwarning("CSV", "CSV-ul are doar capul de tabel, fără rânduri de date.", parent=self.root)

    def new_table(self):
        names = simpledialog.askstring("Tabel nou", "Numele coloanelor, separate prin virgulă:",
                                       initialvalue="NUME, NOTA", parent=self.root)
        if not names:
            return
        headers = []
        for name in names.split(","):
            name = name.strip()
            if name and name not in headers:
                headers.append(name)
        if not headers:
            return
        self.apply_csv(headers, [{h: "" for h in headers}], ";", "tabel nou")
        self.root.after(50, lambda: self._edit_cell("0", 1))

    def apply_csv(self, headers, rows, delimiter, name):
        p = self.project
        p.headers, p.rows, p.delimiter, p.csv_name = list(headers), list(rows), delimiter, name
        self.current = 0
        # dacă tiparul numelor de fișier folosește coloane care nu există, trecem pe prima coloană
        keys = [k.strip().lower() for k in re.findall(r"\{([^{}]+)\}", p.export.pattern)]
        lower = [h.lower() for h in headers]
        if headers and (not keys or any(k not in lower for k in keys)):
            p.export.pattern = "{" + headers[0] + "}"
            self.pattern_var.set(p.export.pattern)
        self.refresh_csv()
        self.refresh_name_chips()
        self.refresh_nav()
        self.build_props()
        self.schedule_preview()
        self.reset_history()
        self.set_status(f"CSV încărcat: {len(rows)} rânduri.")

    def refresh_csv(self):
        """Reconstruiește tabelul din stânga după datele din proiect."""
        p = self.project
        tree = self.tree
        tree.delete(*tree.get_children())
        cols = ["#"] + list(p.headers)
        ids = [f"c{i}" for i in range(len(cols))]
        tree.configure(columns=ids)
        for cid, text in zip(ids, cols):
            tree.heading(cid, text=text, anchor="w")
            tree.column(cid, width=self.px(34) if cid == "c0" else self.px(130), minwidth=30, stretch=False, anchor="w")
        limit = 1000  # un tabel foarte mare ar încetini interfața; exportul folosește oricum toate rândurile
        for i, r in enumerate(p.rows[:limit]):
            tree.insert("", "end", iid=str(i), values=[i + 1] + [r.get(h, "") for h in p.headers])
        self.refresh_data_info()
        if p.rows and tree.exists(str(self.current)):
            tree.selection_set(str(self.current))
            tree.see(str(self.current))

    def refresh_data_info(self):
        p = self.project
        if p.headers:
            name = f"{p.csv_name} · " if p.csv_name else ""
            self.csv_info.configure(text=f"{name}{len(p.rows)} rânduri · {len(p.headers)} coloane")
        else:
            self.csv_info.configure(text="Prima linie din fișier trebuie să conțină numele coloanelor.")
        state = ["!disabled"] if p.headers else ["disabled"]
        for b in (self.btn_add_row, self.btn_save_csv):
            b.state(state)
        self.btn_del_row.state(["!disabled"] if p.rows else ["disabled"])

    def _on_tree_select(self, _e):
        sel = self.tree.selection()
        if sel:
            i = int(sel[0])
            if i != self.current:
                self.current = i
                self.refresh_nav()
                self.schedule_preview()

    def _on_tree_double(self, e):
        if self.tree.identify_region(e.x, e.y) != "cell":
            return
        item = self.tree.identify_row(e.y)
        col = int(self.tree.identify_column(e.x)[1:]) - 1  # "#1" = prima coloană (cea cu numărul rândului)
        if item and col >= 1:
            self._edit_cell(item, col)

    def _edit_cell(self, item: str, col: int):
        """Pune un câmp de text peste celula (item, col) din tabel. Enter salvează, Esc renunță."""
        tree, p = self.tree, self.project
        if not tree.exists(item) or not 1 <= col <= len(p.headers):
            return
        tree.see(item)
        tree.update_idletasks()
        bbox = tree.bbox(item, f"#{col + 1}")
        if not bbox:
            return
        header = p.headers[col - 1]
        row = p.rows[int(item)]
        var = tk.StringVar(value=row.get(header, ""))
        entry = ttk.Entry(tree, textvariable=var)
        x, y, w, h = bbox
        entry.place(x=x, y=y, width=w, height=h)
        entry.focus_set()
        entry.select_range(0, "end")
        finished = False

        def finish(save=True, move=0):
            nonlocal finished
            if finished:
                return
            finished = True
            if save and var.get() != row.get(header, ""):
                row[header] = var.get()
                tree.set(item, f"c{col}", var.get())
                self.refresh_nav()
                self.schedule_preview()
            entry.destroy()
            if move:  # Tab / Shift+Tab: următoarea / precedenta celulă din rând
                nxt = col + move
                if 1 <= nxt <= len(p.headers):
                    self._edit_cell(item, nxt)
                    return
            tree.focus_set()

        entry.bind("<Return>", lambda e: finish())
        entry.bind("<KP_Enter>", lambda e: finish())
        entry.bind("<Escape>", lambda e: finish(save=False))
        entry.bind("<Tab>", lambda e: (finish(move=1), "break")[1])
        entry.bind("<Shift-Tab>", lambda e: (finish(move=-1), "break")[1])
        entry.bind("<FocusOut>", lambda e: finish())

    def add_row(self):
        p = self.project
        if not p.headers:
            return
        p.rows.append({h: "" for h in p.headers})
        self.current = len(p.rows) - 1
        self.refresh_csv()
        self.refresh_nav()
        self.schedule_preview()
        self.root.after(50, lambda: self._edit_cell(str(self.current), 1))

    def delete_row(self):
        p = self.project
        if not p.rows:
            return
        del p.rows[self.current]
        self.current = max(0, min(self.current, len(p.rows) - 1))
        self.refresh_csv()
        self.refresh_nav()
        self.schedule_preview()
        self.set_status("Rând șters (Ctrl+Z îl aduce înapoi).")

    def save_csv(self):
        p = self.project
        if not p.headers:
            return
        name = p.csv_name if p.csv_name.lower().endswith(".csv") else "date.csv"
        path = filedialog.asksaveasfilename(parent=self.root, title="Salvează tabelul", initialfile=name,
                                            defaultextension=".csv", filetypes=[("Fișiere CSV", "*.csv")])
        if not path:
            return
        try:
            write_csv(path, p.headers, p.rows, p.delimiter or ";")
        except Exception as exc:
            return self.error("Salvează CSV", exc)
        p.csv_name = Path(path).name
        self.refresh_data_info()
        self.set_status(f"Tabel salvat: {path}")

    def set_current(self, i: int):
        n = len(self.project.rows)
        if not n:
            return
        i = max(0, min(n - 1, i))
        self.current = i
        if self.tree.exists(str(i)):
            self.tree.selection_set(str(i))
            self.tree.see(str(i))
        self.refresh_nav()
        self.schedule_preview()

    def refresh_nav(self):
        """Bara de deasupra previzualizării: „Rândul 2 din 5 · Ionescu Mihai”."""
        p = self.project
        n = len(p.rows)
        if n:
            self.row_label.configure(text=f"Rândul {self.current + 1} din {n}")
            row = self.current_row() or {}
            first = str(row.get(p.headers[0], "")) if p.headers else ""
            self.row_name.configure(text=first.split("\n")[0][:60])
        else:
            self.row_label.configure(text="Fără date")
            self.row_name.configure(text="câmpurile {…} apar așa cum sunt scrise")
        self.btn_prev.state(["!disabled"] if n and self.current > 0 else ["disabled"])
        self.btn_next.state(["!disabled"] if n and self.current < n - 1 else ["disabled"])
        self.refresh_name_example()

    def refresh_name_chips(self):
        for w in self.name_chips.winfo_children():
            w.destroy()
        self._chips(self.name_chips, lambda h: self.pattern_entry.insert("insert", "{" + h + "}"))

    def _chips(self, parent, on_pick, per_row=3):
        """Câte un buton {COLOANA} pentru fiecare coloană; click = se inserează în text."""
        for i, h in enumerate(self.project.headers):
            ttk.Button(parent, text="{" + h + "}", style="Chip.TButton", command=lambda h=h: on_pick(h)).grid(
                row=i // per_row, column=i % per_row, sticky="ew", padx=self.px(2), pady=self.px(2))
        for c in range(per_row):
            parent.columnconfigure(c, weight=1, uniform="chips")

    # ------------------------------------------------------------ template
    def choose_template(self):
        path = filedialog.askopenfilename(parent=self.root, title="Alege imaginea template", filetypes=IMAGE_TYPES)
        if not path:
            return
        try:
            img = open_image(path)
        except Exception as exc:
            return self.error("Template", f"Imaginea nu a putut fi deschisă:\n{exc}")
        self.set_template(img, Path(path).name)

    def blank_template(self):
        d = BlankDialog(self.root, title="Pânză goală")
        if d.result:
            w, h, color = d.result
            self.set_template(Image.new("RGBA", (w, h), color), "pânză goală")

    def set_template(self, img, name):
        p = self.project
        old = p.template
        if old is not None and old.size != img.size and p.layers:
            # elementele își păstrează poziția relativă (ex. centrul rămâne centru)
            sx, sy = img.width / old.width, img.height / old.height
            for layer in p.layers:
                layer.x, layer.y = round(layer.x * sx), round(layer.y * sy)
        p.template, p.template_name = img, name
        self.refresh_template_info()
        self.build_props()
        self.schedule_preview()
        self.reset_history()

    def refresh_template_info(self):
        p = self.project
        self.tpl_info.configure(text=f"{p.template_name} · {p.width} × {p.height} px" if p.template
                                else "PNG, JPG, WEBP… sau o pânză goală de culoarea dorită.")

    def _on_adjust(self, key, value, unit, label):
        v = round(float(value))
        label.configure(text=f"{v}{unit}")
        if self._syncing:
            return
        setattr(self.project.adjust, key, v)
        self.schedule_preview()

    def _on_border(self, *_):
        if self._syncing:
            return
        try:
            self.project.border_width = max(0.0, float(self.border_var.get()))
        except ValueError:
            return
        self.schedule_preview()

    def _on_border_color(self, color):
        self.project.border_color = color
        self.schedule_preview()

    def reset_adjust(self):
        self.project.adjust = Adjust()
        self.project.border_width = 0
        self.sync_template_controls()
        self.schedule_preview()

    def sync_template_controls(self):
        """Pune valorile din proiect în glisoare (fără să declanșeze modificări)."""
        self._syncing = True
        try:
            for key, (sc, lbl, unit) in self.adjust_widgets.items():
                v = getattr(self.project.adjust, key)
                sc.set(v)
                lbl.configure(text=f"{fmt_num(v)}{unit}")
            self.border_var.set(fmt_num(self.project.border_width))
            self.border_color.set(self.project.border_color)
        finally:
            self._syncing = False

    # ------------------------------------------------------------ elemente (straturi)
    def add_layer(self, layer):
        self.project.layers.append(layer)
        self.selected_id = layer.id
        self.refresh_layers()
        self.build_props()
        self.schedule_preview()
        self.tabs.select(self.pages["layers"])

    def add_text(self):
        p = self.project
        text = "{" + p.headers[0] + "}" if p.headers else "Text nou"
        self.add_layer(TextLayer(text=text, x=round(p.width / 2), y=round(p.height / 2),
                                 size=max(12, round(p.height / 14)), font=fonts.default_family()))

    def add_fixed_image(self):
        path = filedialog.askopenfilename(parent=self.root, title="Alege imaginea (logo, semnătură…)", filetypes=IMAGE_TYPES)
        if not path:
            return
        try:
            img = open_image(path)
        except Exception as exc:
            return self.error("Imagine", exc)
        p = self.project
        w = round(min(img.width, p.width / 3))
        h = round(w * img.height / img.width)
        self.add_layer(ImageLayer(source="fixed", image=img, name=Path(path).name, x=round(p.width / 2),
                                  y=round(p.height / 2), w=w, h=h, fit="contain"))

    def add_column_photo(self):
        p = self.project
        # ghicim coloana cu pozele după nume (FOTO, POZA, IMAGINE, PHOTO…)
        guess = next((h for h in p.headers if re.search(r"foto|poz|imag|photo|pic|avatar", h, re.I)),
                     p.headers[0] if p.headers else "")
        side = round(min(p.width, p.height) / 4)
        self.add_layer(ImageLayer(source="column", column=guess, shape="circle", border_width=6,
                                  x=round(p.width / 2), y=round(p.height / 2), w=side, h=side))

    def add_drawing(self):
        """Un desen nou, gol; pensula pornește imediat, ca să poți desena direct pe imagine."""
        p = self.project
        self.brush_size = max(2, round(min(p.width, p.height) / 140))
        self.brush_mode = "pen"
        n = sum(isinstance(l, DrawLayer) for l in p.layers) + 1
        self.add_layer(DrawLayer(name="Desen" if n == 1 else f"Desen {n}"))
        self.set_status("Desenează cu mouse-ul pe imagine. Esc = gata cu desenul.")

    def set_brush_mode(self, mode: str):
        self.brush_mode = mode
        self.cv.delete("brush")
        self.cv.configure(cursor="")
        if isinstance(self.selected(), DrawLayer):
            self.build_props()
        self.schedule_preview()

    def undo_stroke(self, layer):
        if layer.strokes:
            layer.strokes = layer.strokes[:-1]
            self.layer_changed()

    def clear_drawing(self, layer):
        if layer.strokes and messagebox.askyesno("Desen", "Ștergi toate liniile din acest desen?", parent=self.root):
            layer.strokes = []
            self.layer_changed()

    def _selected_index(self):
        layer = self.selected()
        return self.project.layers.index(layer) if layer else -1

    def move_layer(self, delta):
        """delta = +1: elementul urcă (se desenează mai târziu, deci deasupra celorlalte)."""
        i = self._selected_index()
        j = i + delta
        layers = self.project.layers
        if i < 0 or not 0 <= j < len(layers):
            return
        layers[i], layers[j] = layers[j], layers[i]
        self.refresh_layers()
        self.schedule_preview()

    def duplicate_layer(self):
        layer = self.selected()
        if not layer:
            return
        copy = copy_layer(layer)
        copy.x += 20
        copy.y += 20
        self.project.layers.insert(self._selected_index() + 1, copy)
        self.selected_id = copy.id
        self.refresh_layers()
        self.build_props()
        self.schedule_preview()

    def toggle_layer(self):
        layer = self.selected()
        if layer:
            layer.hidden = not layer.hidden
            self.refresh_layers()
            self.schedule_preview()

    def delete_layer(self):
        layer = self.selected()
        if not layer:
            return
        self.project.layers.remove(layer)
        self.selected_id = None
        self.refresh_layers()
        self.build_props()
        self.schedule_preview()

    def select(self, layer_id):
        if layer_id == self.selected_id:
            return
        self.selected_id = layer_id
        self.refresh_layers()
        self.build_props()
        self.schedule_preview()

    @staticmethod
    def _icon_kind(layer) -> str:
        if isinstance(layer, TextLayer):
            return "text"
        if isinstance(layer, ImageLayer):
            return "photo" if layer.source == "column" else "image"
        return "draw"

    def _list_text(self, layer) -> str:
        return "  " + layer.title() + ("   · ascuns" if layer.hidden else "")

    def refresh_layers(self):
        """Lista de elemente: primul din listă e cel desenat deasupra. Fiecare rând are ca id id-ul elementului."""
        tv = self.layer_list
        self._syncing_list = True
        try:
            tv.delete(*tv.get_children())
            self.list_ids = []
            for layer in reversed(self.project.layers):
                tv.insert("", "end", iid=layer.id, text=self._list_text(layer),
                          image=self.layer_icons[self._icon_kind(layer)], tags=("hidden",) if layer.hidden else ())
                self.list_ids.append(layer.id)
            if self.selected_id in self.list_ids:
                tv.selection_set(self.selected_id)
                tv.see(self.selected_id)
        finally:
            self._syncing_list = False

    def _on_list_select(self, _e):
        if getattr(self, "_syncing_list", False):
            return
        sel = self.layer_list.selection()
        if sel:
            self.select(sel[0])

    def load_assets(self):
        paths = filedialog.askopenfilenames(parent=self.root, title="Alege pozele (numele fișierelor trebuie să apară în CSV)",
                                            filetypes=IMAGE_TYPES)
        if not paths:
            return
        ok = 0
        for path in paths:
            try:
                self.project.add_asset(path)
                ok += 1
            except Exception:
                pass
        self.build_props()
        self.schedule_preview()
        self.set_status(f"{ok} poze încărcate.")

    # ------------------------------------------------------------ panoul de proprietăți
    def layer_changed(self):
        """Apelat după orice modificare din panou: redesenează și actualizează numele din listă."""
        self.schedule_preview()
        layer = self.selected()
        if layer and layer.id in self.list_ids:
            self.layer_list.item(layer.id, text=self._list_text(layer),
                                 image=self.layer_icons[self._icon_kind(layer)])

    # Funcțiile de mai jos creează câte un câmp legat de un atribut al elementului:
    # când se schimbă câmpul, se schimbă atributul (și invers, prin _sync_prop_vars).
    def _num(self, parent, layer, attr, lo=-100000, hi=100000, inc=1.0):
        var = tk.StringVar(value=fmt_num(getattr(layer, attr)))
        sb = ttk.Spinbox(parent, from_=lo, to=hi, increment=inc, textvariable=var, width=7)

        def changed(*_):
            if self._syncing:
                return
            try:
                v = float(var.get().replace(",", "."))
            except ValueError:
                return  # câmp gol sau „-” în timpul scrierii: așteptăm un număr valid
            setattr(layer, attr, max(lo, min(hi, v)))
            self.layer_changed()
        var.trace_add("write", changed)
        self.prop_vars[attr] = var
        return sb

    def _pct(self, parent, layer, attr):
        """Ca _num, dar valoarea din model e între 0 și 1, iar în interfață între 0 și 100%."""
        var = tk.StringVar(value=fmt_num(round(getattr(layer, attr) * 100)))
        sb = ttk.Spinbox(parent, from_=0, to=100, increment=5, textvariable=var, width=7)

        def changed(*_):
            try:
                v = float(var.get().replace(",", "."))
            except ValueError:
                return
            setattr(layer, attr, max(0.0, min(100.0, v)) / 100)
            self.layer_changed()
        var.trace_add("write", changed)
        return sb

    def _check(self, parent, layer, attr, text, rebuild=False):
        var = tk.BooleanVar(value=bool(getattr(layer, attr)))

        def changed():
            setattr(layer, attr, var.get())
            self.layer_changed()
            if rebuild:  # unele bife arată câmpuri noi (ex. Umbră -> blur, deplasare, culoare)
                self.build_props()
        return ttk.Checkbutton(parent, text=text, variable=var, command=changed)

    def _choice(self, parent, layer, attr, options, rebuild=False, width=12):
        labels = [l for _, l in options]
        values = [v for v, _ in options]
        cb = ttk.Combobox(parent, state="readonly", values=labels, width=width)
        cur = getattr(layer, attr)
        if cur in values:
            cb.current(values.index(cur))
        else:
            cb.set(str(cur))

        def changed(_e):
            setattr(layer, attr, values[cb.current()])
            self.layer_changed()
            if rebuild:
                self.build_props()
        cb.bind("<<ComboboxSelected>>", changed)
        return cb

    def _color(self, parent, layer, attr):
        def changed(c):
            setattr(layer, attr, c)
            self.layer_changed()
        return ColorButton(parent, getattr(layer, attr), changed)

    def _pairs(self, parent, row, *pairs):
        """Pune pe un rând perechi (etichetă, câmp): „X [800]   Y [500]”."""
        px = self.px
        for k, (label, widget) in enumerate(pairs):
            ttk.Label(parent, text=label).grid(row=row, column=2 * k, sticky="w",
                                               padx=(0 if k == 0 else px(12), px(6)), pady=px(3))
            # culorile rămân pătrățele, restul câmpurilor ocupă toată lățimea coloanei
            widget.grid(row=row, column=2 * k + 1, sticky="w" if isinstance(widget, ColorButton) else "ew", pady=px(3))
        return row + 1

    def build_props(self):
        """Reconstruiește panoul de proprietăți pentru elementul selectat."""
        for w in self.props.winfo_children():
            w.destroy()
        self.prop_vars = {}
        layer = self.selected()
        if layer is None:
            self.props_section.title_label.configure(text="Proprietăți")
            hint(self.props, "Selectează un element din listă sau dă click pe el în imagine.").grid(
                row=0, column=0, columnspan=4, sticky="ew")
            return
        if isinstance(layer, TextLayer):
            self.props_section.title_label.configure(text="Proprietăți · text")
            self._text_props(layer)
        elif isinstance(layer, DrawLayer):
            self.props_section.title_label.configure(text="Proprietăți · desen")
            self._draw_props(layer)
        else:
            self.props_section.title_label.configure(text="Proprietăți · imagine")
            self._image_props(layer)

    def _text_props(self, layer: TextLayer):
        f = self.props
        px = self.px
        box = ttk.Frame(f, style="Box.TFrame", padding=px(5))
        box.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, px(6)))
        txt = tk.Text(box, height=2, wrap="word", font=theme.font("base"), undo=True, relief="flat", bd=0,
                      highlightthickness=0, padx=px(4), pady=px(2), bg=FIELD, fg=TEXT, insertbackground=TEXT)
        txt.insert("1.0", layer.text)
        txt.pack(fill="both", expand=True)
        txt.bind("<FocusIn>", lambda e: box.configure(style="BoxFocus.TFrame"), add="+")
        txt.bind("<FocusOut>", lambda e: box.configure(style="Box.TFrame"), add="+")

        def on_text(_e=None):
            new = txt.get("1.0", "end-1c")
            if new != layer.text:
                layer.text = new
                self.layer_changed()
        txt.bind("<KeyRelease>", on_text)
        txt.bind("<<Paste>>", lambda e: self.root.after(1, on_text))
        chips = ttk.Frame(f)
        chips.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(0, px(6)))
        self._chips(chips, lambda h: (txt.insert("insert", "{" + h + "}"), on_text(), txt.focus_set()))

        ff = ttk.Frame(f)
        font_cb = ttk.Combobox(ff, state="readonly", values=fonts.available_families(), width=10)
        font_cb.set(layer.font)

        def font_changed(_e):
            layer.font = font_cb.get()
            layer.font_file = ""
            self.layer_changed()
            self.build_props()
        font_cb.bind("<<ComboboxSelected>>", font_changed)

        font_cb.pack(side="left", fill="x", expand=True)
        b = ttk.Button(ff, text="…", width=3, style="Icon.TButton", command=lambda: self._choose_font(layer))
        b.pack(side="left", padx=(px(2), 0))
        Tooltip(b, "Font din fișier (.ttf / .otf)")
        if layer.font_file:
            ttk.Button(ff, text="✕", width=2, style="Icon.TButton",
                       command=lambda: (setattr(layer, "font_file", ""), self.layer_changed(),
                                        self.build_props())).pack(side="left")
            font_cb.set(Path(layer.font_file).stem)
        r = self._pairs(f, 3, ("Font", ff), ("Mărime", self._num(f, layer, "size", 1, 2000)))
        r = self._pairs(f, r, ("Culoare", self._color(f, layer, "color")),
                        ("Aliniere", self._choice(f, layer, "align", ALIGN)))
        checks = ttk.Frame(f)
        checks.grid(row=r, column=0, columnspan=4, sticky="w", pady=px(4))
        self._check(checks, layer, "bold", "Bold").pack(side="left")
        self._check(checks, layer, "italic", "Italic").pack(side="left", padx=px(10))
        self._check(checks, layer, "uppercase", "MAJUSCULE").pack(side="left")
        self._check(checks, layer, "shadow", "Umbră", rebuild=True).pack(side="left", padx=px(10))
        r += 1
        r = self._pairs(f, r, ("X", self._num(f, layer, "x")), ("Y", self._num(f, layer, "y")))
        r = self._pairs(f, r, ("Lățime max.", self._num(f, layer, "max_width", 0)),
                        ("Prea lung", self._choice(f, layer, "overflow", OVERFLOW)))
        r = self._pairs(f, r, ("Rotație °", self._num(f, layer, "rotation", -360, 360)),
                        ("Opacitate %", self._pct(f, layer, "opacity")))
        r = self._pairs(f, r, ("Contur px", self._num(f, layer, "stroke_width", 0, 100)),
                        ("Culoare", self._color(f, layer, "stroke_color")))
        if layer.shadow:
            r = self._pairs(f, r, ("Umbră: blur", self._num(f, layer, "shadow_blur", 0, 200)),
                            ("Deplasare", self._num(f, layer, "shadow_offset", -200, 200)))
            r = self._pairs(f, r, ("Culoare umbră", self._color(f, layer, "shadow_color")))

    def _choose_font(self, layer: TextLayer):
        path = filedialog.askopenfilename(parent=self.root, title="Alege un fișier de font",
                                          filetypes=[("Fonturi", "*.ttf *.otf *.ttc"), ("Toate fișierele", "*.*")])
        if not path:
            return
        try:
            fonts.get_font("", 20, font_file=path).getlength("Test")
        except Exception as exc:
            return self.error("Font", f"Fontul nu a putut fi citit:\n{exc}")
        layer.font_file = path
        self.layer_changed()
        self.build_props()

    def _image_props(self, layer: ImageLayer):
        f = self.props
        r = self._pairs(f, 0, ("Sursă", self._choice(f, layer, "source", SOURCE, rebuild=True)))
        if layer.source == "fixed":
            bf = ttk.Frame(f)
            bf.grid(row=r, column=0, columnspan=4, sticky="w", pady=self.px(3))
            ttk.Button(bf, text="Schimbă imaginea…", command=lambda: self._replace_image(layer)).pack(side="left")
            ttk.Button(bf, text="Proporții originale", command=lambda: self._original_ratio(layer)).pack(
                side="left", padx=self.px(6))
            r += 1
        else:
            headers = list(self.project.headers)
            if layer.column and layer.column not in headers:
                headers.insert(0, layer.column)
            options = [(h, h) for h in headers] or [("", "—")]
            r = self._pairs(f, r, ("Coloana", self._choice(f, layer, "column", options, rebuild=True)))
            r = self._photo_help(f, r, layer)
        r = self._pairs(f, r, ("X", self._num(f, layer, "x")), ("Y", self._num(f, layer, "y")))
        r = self._pairs(f, r, ("Lățime", self._num(f, layer, "w", 1)), ("Înălțime", self._num(f, layer, "h", 1)))
        r = self._pairs(f, r, ("Încadrare", self._choice(f, layer, "fit", FIT)),
                        ("Formă", self._choice(f, layer, "shape", SHAPE, rebuild=True)))
        if layer.shape == "rounded":
            r = self._pairs(f, r, ("Rază colțuri", self._num(f, layer, "radius", 0)))
        r = self._pairs(f, r, ("Chenar px", self._num(f, layer, "border_width", 0, 500)),
                        ("Culoare", self._color(f, layer, "border_color")))
        r = self._pairs(f, r, ("Opacitate %", self._pct(f, layer, "opacity")),
                        ("Rotație °", self._num(f, layer, "rotation", -360, 360)))

    def _draw_props(self, layer: DrawLayer):
        f = self.props
        px = self.px
        tools = ttk.Frame(f)
        tools.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, px(8)))
        for i, (mode, text, tip) in enumerate((("pen", "✎ Pensulă", "Desenează cu mouse-ul pe imagine"),
                                               ("eraser", "⌫ Radieră", "Șterge liniile pe care treci"),
                                               ("move", "✥ Mută", "Mută tot desenul (sau oprește pensula: Esc)"))):
            tools.columnconfigure(i, weight=1, uniform="tools")
            b = ttk.Button(tools, text=text, style="On.TButton" if self.brush_mode == mode else "TButton",
                           command=lambda m=mode: self.set_brush_mode(m))
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(3), 0 if i == 2 else px(3)))
            Tooltip(b, tip)

        size_var = tk.StringVar(value=fmt_num(self.brush_size))

        def size_changed(*_):
            try:
                self.brush_size = max(1.0, min(500.0, float(size_var.get().replace(",", "."))))
            except ValueError:
                pass
        size_var.trace_add("write", size_changed)
        size = ttk.Spinbox(f, from_=1, to=500, increment=1, textvariable=size_var, width=7)
        color = ColorButton(f, self.brush_color, lambda c: setattr(self, "brush_color", c))
        r = self._pairs(f, 1, ("Culoare", color), ("Grosime px", size))

        swatches = tk.Frame(f, bg=PANEL)
        swatches.grid(row=r, column=0, columnspan=4, sticky="w", pady=(px(2), px(6)))
        for c in BRUSH_COLORS:
            sw = tk.Frame(swatches, bg="#c5cad4", padx=1, pady=1)
            sw.pack(side="left", padx=(0, px(5)))
            tk.Button(sw, bg=c, activebackground=c, relief="flat", bd=0, width=2, cursor="hand2",
                      command=lambda c=c: (setattr(self, "brush_color", c), color.set(c))).pack()
        r += 1
        r = self._pairs(f, r, ("Opacitate %", self._pct(f, layer, "opacity")))
        bf = ttk.Frame(f)
        bf.grid(row=r, column=0, columnspan=4, sticky="ew", pady=(px(4), 0))
        ttk.Button(bf, text="Anulează ultima linie", command=lambda: self.undo_stroke(layer)).pack(side="left")
        ttk.Button(bf, text="Șterge tot desenul", command=lambda: self.clear_drawing(layer)).pack(
            side="left", padx=px(6))
        r += 1
        hint(f, "Desenezi direct pe imagine, cu mouse-ul. Desenul apare la fel pe toate imaginile generate. "
                "Esc oprește pensula.").grid(row=r, column=0, columnspan=4, sticky="ew", pady=(px(8), 0))

    def _photo_help(self, f, r, layer: ImageLayer) -> int:
        """Caseta „Cum funcționează” a pozelor din CSV, cu butonul de încărcare și ce s-a găsit."""
        px = self.px
        note = ttk.Frame(f, style="Note.TFrame", padding=(px(12), px(10)))
        note.grid(row=r, column=0, columnspan=4, sticky="ew", pady=(px(6), px(8)))
        ttk.Label(note, text="Cum funcționează", style="NoteTitle.TLabel").pack(anchor="w")
        col = layer.column or "?"
        for text in (f"1. Coloana {col} spune ce poză are fiecare rând (ex. ana.jpg). "
                     "Poate fi și numele persoanei, dacă pozele se numesc așa (Popescu Ana.jpg).",
                     "2. Încarci toate pozele deodată, cu butonul de mai jos.",
                     "3. La fiecare imagine generată se pune poza cu numele din coloană. "
                     "Extensia și literele mari/mici nu contează."):
            hint(note, text, style="Note.TLabel").pack(fill="x", pady=(px(4), 0))
        row = ttk.Frame(note, style="NoteRow.TFrame")
        row.pack(fill="x", pady=(px(10), 0))
        ttk.Button(row, text="Încarcă pozele…", style="Note.Accent.TButton", command=self.load_assets).pack(side="left")
        n = self.project.asset_count()
        ttk.Label(row, text=f"{n} poze încărcate" if n else "nicio poză încărcată",
                  style="Note.TLabel").pack(side="left", padx=px(10))
        if self.project.rows and layer.column:
            found, total, missing = photo_report(self.project, layer.column)
            if not missing:
                text, style = f"✓ Toate cele {total} rânduri au poză.", "NoteGood.TLabel"
            else:
                more = f" și încă {len(missing) - 3}" if len(missing) > 3 else ""
                text = f"Găsite: {found} din {total}. Lipsesc: {', '.join(missing[:3])}{more}."
                style = "NoteBad.TLabel" if n else "Note.TLabel"
            hint(note, text, style=style).pack(fill="x", pady=(px(8), 0))
        return r + 1

    def _replace_image(self, layer: ImageLayer):
        path = filedialog.askopenfilename(parent=self.root, title="Alege imaginea", filetypes=IMAGE_TYPES)
        if not path:
            return
        try:
            layer.image = open_image(path)
        except Exception as exc:
            return self.error("Imagine", exc)
        layer.name = Path(path).name
        self._original_ratio(layer)

    def _original_ratio(self, layer: ImageLayer):
        if layer.image is None:
            return
        layer.h = round(layer.w * layer.image.height / layer.image.width)
        self.layer_changed()
        self.build_props()

    def _sync_prop_vars(self):
        """După tragerea cu mouse-ul, actualizează câmpurile X, Y, lățime, înălțime din panou."""
        layer = self.selected()
        if not layer:
            return
        self._syncing = True
        try:
            for attr in ("x", "y", "w", "h"):
                if attr in self.prop_vars and hasattr(layer, attr):
                    self.prop_vars[attr].set(fmt_num(getattr(layer, attr)))
        finally:
            self._syncing = False

    # ------------------------------------------------------------ export
    def _on_pattern(self, *_):
        self.project.export.pattern = self.pattern_var.get()
        self.refresh_name_example()

    def refresh_name_example(self):
        """Arată cum se va numi fișierul pentru rândul curent, ex. „diploma_Popescu Ana.png”."""
        e = self.project.export
        _pil, ext = FORMATS.get(e.format, FORMATS["png"])
        self.name_example.configure(text="Exemplu: " + file_name_for(e.pattern, self.current_row(), self.current) + ext)

    def _on_format(self, _e):
        self.project.export.format = FORMAT_LABELS[self.format_cb.current()][0]
        self.refresh_name_example()

    def _on_quality(self, *_):
        try:
            self.project.export.quality = max(10, min(100, int(float(self.quality_var.get()))))
        except ValueError:
            pass

    def _on_scale(self, _e):
        self.project.export.scale = SCALES[self.scale_cb.current()][0]

    def sync_export_controls(self):
        e = self.project.export
        self.pattern_var.set(e.pattern)
        fmts = [v for v, _ in FORMAT_LABELS]
        self.format_cb.current(fmts.index(e.format) if e.format in fmts else 0)
        self.quality_var.set(str(e.quality))
        scales = [v for v, _ in SCALES]
        self.scale_cb.current(scales.index(e.scale) if e.scale in scales else 1)

    def _check_ready(self, need_rows=True) -> bool:
        if self.project.template is None:
            messagebox.showwarning("Export", "Alege mai întâi un template (fila 2).", parent=self.root)
            self.tabs.select(self.pages["template"])
            return False
        if need_rows and not self.project.rows:
            messagebox.showwarning("Export", "Încarcă un fișier CSV cu date (fila 1).", parent=self.root)
            self.tabs.select(self.pages["data"])
            return False
        if self.exporting:
            messagebox.showinfo("Export", "Se generează deja imaginile. Așteaptă sau apasă „Anulează”.", parent=self.root)
            return False
        return True

    def export_current(self):
        if not self._check_ready(need_rows=False):
            return
        _pil, ext = FORMATS[self.project.export.format]
        name = file_name_for(self.project.export.pattern, self.current_row(), self.current) + ext
        path = filedialog.asksaveasfilename(parent=self.root, title="Salvează imaginea", initialfile=name,
                                            defaultextension=ext, filetypes=[(ext[1:].upper(), "*" + ext)])
        if not path:
            return
        try:
            Path(path).write_bytes(render_row(self.project, self.current))
        except Exception as exc:
            return self.error("Export", exc)
        self.set_status(f"Imagine salvată: {path}")

    def export_zip(self):
        if not self._check_ready():
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="Salvează arhiva", initialfile="imagini.zip",
                                            defaultextension=".zip", filetypes=[("Arhivă ZIP", "*.zip")])
        if path:
            self._start_export(Path(path))

    def export_folder(self):
        if not self._check_ready():
            return
        path = filedialog.askdirectory(parent=self.root, title="Alege folderul în care se salvează imaginile")
        if path:
            self._start_export(Path(path))

    def _start_export(self, dest: Path):
        """Generează imaginile într-un fir de execuție separat, ca fereastra să nu se blocheze."""
        snapshot = self.project.snapshot()  # o copie: utilizatorul poate modifica proiectul între timp
        self.export_cancel.clear()
        self.exporting = True
        self.progress.configure(maximum=len(snapshot.rows), value=0)
        self.progress_label.configure(text=f"0 / {len(snapshot.rows)}")
        self.export_box.pack(fill="x", pady=(self.px(10), 0))
        self.tabs.select(self.pages["export"])
        q = self.export_queue

        def worker():
            # firul de lucru nu are voie să atingă interfața: trimite mesaje printr-o coadă
            try:
                names = export_all(snapshot, dest, progress=lambda i, n: q.put(("progress", i, n)),
                                   cancelled=self.export_cancel.is_set)
                q.put(("done", names, dest))
            except Exception as exc:
                q.put(("error", exc))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self._poll_export)

    def _poll_export(self):
        """Citește din coadă mesajele firului de lucru (de 10 ori pe secundă)."""
        finished = False
        try:
            while True:
                msg = self.export_queue.get_nowait()
                if msg[0] == "progress":
                    _, i, n = msg
                    self.progress.configure(value=i)
                    self.progress_label.configure(text=f"{i} / {n}")
                elif msg[0] == "done":
                    finished = True
                    _, names, dest = msg
                    if self.export_cancel.is_set():
                        self.set_status("Generarea a fost anulată.")
                    else:
                        self.set_status(f"Gata: {len(names)} imagini → {dest}")
                        folder = dest.parent if dest.suffix.lower() == ".zip" else dest
                        if messagebox.askyesno("Export terminat", f"Am generat {len(names)} imagini în:\n{dest}\n\n"
                                                                  "Deschid folderul?", parent=self.root):
                            open_path(folder)
                elif msg[0] == "error":
                    finished = True
                    self.error("Eroare la generare", msg[1])
        except queue.Empty:
            pass
        if finished:
            self.exporting = False
            self.export_box.pack_forget()
        else:
            self.root.after(100, self._poll_export)

    # ------------------------------------------------------------ proiect
    def save_project(self):
        p = self.project
        if p.template is None and not p.layers:
            messagebox.showinfo("Salvează proiect", "Nu ai încă nimic de salvat.", parent=self.root)
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="Salvează proiectul", initialfile="proiect-imagini.json",
                                            defaultextension=".json", filetypes=[("Proiect", "*.json")])
        if not path:
            return
        try:
            p.save(path)
        except Exception as exc:
            return self.error("Salvează proiect", exc)
        self.set_status(f"Proiect salvat: {path}")

    def open_project(self):
        path = filedialog.askopenfilename(parent=self.root, title="Deschide un proiect",
                                          filetypes=[("Proiect", "*.json"), ("Toate fișierele", "*.*")])
        if not path:
            return
        try:
            project = Project.load(path)
        except Exception as exc:
            return self.error("Deschide proiect", exc)
        self.set_project(project)
        self.set_status(f"Proiect deschis: {path}")

    def show_templates_menu(self, widget):
        """Meniul cu șabloane gata făcute, deschis sub butonul apăsat."""
        m = tk.Menu(self.root, tearoff=0, font=theme.font("base"), bg=PANEL, fg=TEXT, bd=0, relief="flat",
                    activebackground=theme.ACCENT_LIGHT, activeforeground=ACCENT, activeborderwidth=self.px(4))
        for s in sabloane.SABLOANE:
            m.add_command(label=f"{s.title}   ·   {s.description}", command=lambda k=s.key: self.load_template(k))
        m.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

    def load_template(self, key: str):
        """Deschide un șablon: template-ul, tabelul și elementele lui (vezi sabloane.py)."""
        s = sabloane.get(key)
        if self.project.template is not None and not messagebox.askyesno(
                "Șablon", f"Deschizi șablonul „{s.title}”? Proiectul curent se înlocuiește.", parent=self.root):
            return
        self.set_project(s.make())
        self.selected_id = self.project.layers[0].id
        self.refresh_layers()
        self.build_props()
        self.set_status(f"Șablon deschis: {s.title}, {len(self.project.rows)} rânduri. "
                        "Schimbă tabelul (fila Date) sau imaginea (fila Template) cu ale tale.")

    def load_demo(self):
        """Exemplul principal (diploma), deschis fără întrebări."""
        self.set_project(demo_project())
        self.selected_id = self.project.layers[0].id
        self.refresh_layers()
        self.build_props()
        self.set_status("Exemplu încărcat: o diplomă și 5 studenți.")

    def set_project(self, project: Project):
        self.project = project
        self.renderer = Renderer()  # cache-ul vechi aparține altui template
        self.selected_id = None
        self.current = 0
        self.refresh_all()
        self.reset_history()

    def refresh_all(self):
        self.sync_template_controls()
        self.sync_export_controls()
        self.refresh_template_info()
        self.refresh_csv()
        self.refresh_name_chips()
        self.refresh_nav()
        self.refresh_layers()
        self.build_props()
        self.schedule_preview()


def run(demo: bool = False) -> None:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # text clar pe ecrane cu scalare (125%, 150%)
        except Exception:
            pass
    root = tk.Tk()
    app = App(root)
    if demo:
        app.load_demo()
    root.mainloop()
