"""Interfața grafică (Tkinter).

Stânga: cei 4 pași (date CSV, template, elemente, export). Dreapta: previzualizarea,
pe care elementele se mută cu mouse-ul, iar imaginile se redimensionează din colțul dreapta-jos.
"""
from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont

from PIL import Image, ImageTk

from . import fonts
from .csvdata import read_csv
from .demo import demo_project
from .export import FORMATS, export_all, file_name_for, render_row
from .model import Adjust, ImageLayer, Project, TextLayer, copy_layer, open_image
from .render import Renderer

ADJUST_DEFS = [
    ("brightness", "Luminozitate", 0, 200, "%"),
    ("contrast", "Contrast", 0, 200, "%"),
    ("saturation", "Saturație", 0, 200, "%"),
    ("grayscale", "Alb-negru", 0, 100, "%"),
    ("sepia", "Sepia", 0, 100, "%"),
    ("hue", "Nuanță", -180, 180, "°"),
    ("blur", "Estompare", 0, 20, "px"),
]
ALIGN = [("left", "Stânga"), ("center", "Centru"), ("right", "Dreapta")]
OVERFLOW = [("shrink", "Micșorează"), ("wrap", "Rând nou"), ("none", "Nimic")]
FIT = [("cover", "Umple"), ("contain", "Încape"), ("stretch", "Întinde")]
SHAPE = [("rect", "Dreptunghi"), ("rounded", "Rotunjit"), ("circle", "Cerc")]
SOURCE = [("fixed", "Fixă"), ("column", "Din CSV")]
FORMAT_LABELS = [("png", "PNG"), ("jpeg", "JPG"), ("webp", "WEBP")]
SCALES = [(0.5, "50%"), (1.0, "100%"), (1.5, "150%"), (2.0, "200%")]
IMAGE_TYPES = [("Imagini", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff"), ("Toate fișierele", "*.*")]

SHIFT = 0x0001
ALT = 0x20000 if sys.platform.startswith("win") else 0x0008


# ---------------------------------------------------------------- widget-uri ajutătoare
class ScrollFrame(ttk.Frame):
    """Un cadru cu bară de derulare verticală (pentru coloana din stânga)."""

    def __init__(self, master):
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vbar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width))
        self.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._on_wheel))
        self.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _on_inner(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_wheel(self, e):
        w = e.widget
        if isinstance(w, str) or isinstance(w, (ttk.Treeview, tk.Text, tk.Listbox)):
            return
        self.canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")


class ColorButton(tk.Button):
    def __init__(self, master, color: str, on_change):
        super().__init__(master, width=5, relief="groove", bd=2, cursor="hand2", command=self._pick)
        self.on_change = on_change
        self.color = "#000000"
        self.set(color)

    def set(self, color: str) -> None:
        try:
            self.configure(bg=color, activebackground=color)
            self.color = color
        except tk.TclError:
            self.configure(bg="#000000", activebackground="#000000")

    def _pick(self):
        _rgb, hexcolor = colorchooser.askcolor(color=self.color, parent=self, title="Alege culoarea")
        if hexcolor:
            self.set(hexcolor)
            self.on_change(hexcolor)


class BlankDialog(simpledialog.Dialog):
    """Fereastră pentru crearea unei pânze goale."""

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


def hint(parent, text: str = "") -> ttk.Label:
    lbl = ttk.Label(parent, text=text, style="Hint.TLabel", justify="left")
    lbl.bind("<Configure>", lambda e: lbl.configure(wraplength=max(50, e.width - 4)))
    return lbl


def fmt_num(v) -> str:
    v = float(v)
    return str(int(v)) if v.is_integer() else f"{v:.2f}".rstrip("0").rstrip(".")


def open_path(path: Path) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # noqa: S606 - deschide folderul în Explorer
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError:
        pass


# ---------------------------------------------------------------- aplicația
class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.project = Project()
        self.renderer = Renderer()
        self.selected_id = None
        self.current = 0
        self.boxes = {}
        self.preview_scale = 1.0
        self.offset = (0.0, 0.0)
        self.photo = None
        self.drag = None
        self.guides = []
        self._preview_pending = False
        self._syncing = False
        self.prop_vars = {}
        self.list_ids = []
        self.export_cancel = threading.Event()
        self.export_queue: queue.Queue = queue.Queue()
        self.exporting = False

        self._setup_style()
        self._build_menu()
        self._build_ui()
        self._bind_keys()
        self.refresh_all()

    # ------------------------------------------------------------ construirea interfeței
    def _setup_style(self):
        r = self.root
        r.title("Generator de imagini repetitive")
        s = max(1.0, float(r.tk.call("tk", "scaling")) / (96 / 72))
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        w, h = int(1380 * s), int(880 * s)
        r.minsize(min(int(1000 * s), sw - 80), min(int(620 * s), sh - 160))
        if w >= sw - 80 or h >= sh - 160:
            r.geometry(f"{sw - 80}x{sh - 160}+20+20")
            try:
                r.state("zoomed")  # ecranul e prea mic pentru mărimea dorită: fereastra se maximizează
            except tk.TclError:
                pass
        else:
            r.geometry(f"{w}x{h}+40+30")
        style = ttk.Style(r)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Hint.TLabel", foreground="#6b7280")
        style.configure("Section.TLabelframe.Label", font=("Segoe UI", 10, "bold"), foreground="#0f6b79")
        style.configure("Sub.TLabel", font=("Segoe UI", 9, "bold"), foreground="#4b5563")
        style.configure("Accent.TButton", font=("Segoe UI", 9, "bold"))
        style.configure("Chip.TButton", padding=(4, 0))
        style.configure("Status.TLabel", padding=(10, 3), background="#eef2f5")
        # 96 dpi = scalare 1.0; Tk raportează scalarea în puncte pe pixel (1.333 la 96 dpi)
        self.ui_scale = max(1.0, float(r.tk.call("tk", "scaling")) / (96 / 72))
        linespace = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        style.configure("Treeview", rowheight=int(linespace * 1.35))
        # rotița mouse-ului nu trebuie să schimbe valori când derulezi panoul
        for cls in ("TSpinbox", "TCombobox", "TScale"):
            r.unbind_class(cls, "<MouseWheel>")

    def _build_menu(self):
        m = tk.Menu(self.root)
        f = tk.Menu(m, tearoff=False)
        f.add_command(label="Încarcă exemplu", command=self.load_demo)
        f.add_separator()
        f.add_command(label="Deschide proiect…", accelerator="Ctrl+O", command=self.open_project)
        f.add_command(label="Salvează proiect…", accelerator="Ctrl+S", command=self.save_project)
        f.add_separator()
        f.add_command(label="Ieșire", command=self.root.destroy)
        m.add_cascade(label="Fișier", menu=f)
        self.root.configure(menu=m)

    def _build_ui(self):
        self.status = ttk.Label(self.root, text="", style="Status.TLabel", anchor="w")
        self.status.pack(side="bottom", fill="x")
        paned = ttk.PanedWindow(self.root, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ScrollFrame(paned)
        # lățimea coloanei din stânga, crescută proporțional cu scalarea ecranului (100%, 125%, 150%…)
        left.canvas.configure(width=int(440 * self.ui_scale))
        self.sidebar = left
        right = ttk.Frame(paned)
        paned.add(left, weight=0)
        paned.add(right, weight=1)
        self._build_data(left.inner)
        self._build_template(left.inner)
        self._build_layers(left.inner)
        self._build_export(left.inner)
        self._build_stage(right)

    def _section(self, parent, title):
        f = ttk.LabelFrame(parent, text=f" {title} ", padding=8, style="Section.TLabelframe")
        f.pack(fill="x", padx=8, pady=(6, 0))
        f.columnconfigure(0, weight=1)
        return f

    def _build_data(self, parent):
        f = self._section(parent, "1. Date CSV")
        ttk.Button(f, text="Alege CSV…", command=self.choose_csv).pack(fill="x")
        self.csv_info = hint(f)
        self.csv_info.pack(fill="x", pady=(4, 2))
        tf = ttk.Frame(f)
        tf.pack(fill="x")
        self.tree = ttk.Treeview(tf, show="headings", height=5, selectmode="browse")
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(tf, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        tf.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

    def _build_template(self, parent):
        f = self._section(parent, "2. Template")
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Button(row, text="Alege imaginea…", command=self.choose_template).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Pânză goală…", command=self.blank_template).pack(side="left", padx=(6, 0))
        self.tpl_info = hint(f)
        self.tpl_info.pack(fill="x", pady=(4, 2))

        grid = ttk.Frame(f)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        self.adjust_widgets = {}
        for i, (key, label, lo, hi, unit) in enumerate(ADJUST_DEFS):
            ttk.Label(grid, text=label).grid(row=i, column=0, sticky="w", padx=(0, 8))
            val = ttk.Label(grid, width=6, anchor="e")
            sc = ttk.Scale(grid, from_=lo, to=hi, orient="horizontal",
                           command=lambda v, k=key, u=unit, lbl=val: self._on_adjust(k, v, u, lbl))
            sc.grid(row=i, column=1, sticky="ew", pady=1)
            val.grid(row=i, column=2, sticky="e")
            self.adjust_widgets[key] = (sc, val, unit)

        b = ttk.Frame(f)
        b.pack(fill="x", pady=(8, 0))
        ttk.Label(b, text="Chenar (px)").pack(side="left")
        self.border_var = tk.StringVar(value="0")
        ttk.Spinbox(b, from_=0, to=500, textvariable=self.border_var, width=6).pack(side="left", padx=6)
        self.border_var.trace_add("write", self._on_border)
        self.border_color = ColorButton(b, "#1f2937", self._on_border_color)
        self.border_color.pack(side="left")
        ttk.Button(b, text="Resetează", command=self.reset_adjust).pack(side="right")

    def _build_layers(self, parent):
        f = self._section(parent, "3. Elemente")
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Button(row, text="+ Text", command=self.add_text).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="+ Imagine", command=self.add_fixed_image).pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(row, text="+ Poză din CSV", command=self.add_column_photo).pack(side="left", fill="x", expand=True)
        self.btn_per_column = ttk.Button(f, text="Text pe fiecare coloană", command=self.add_text_per_column)

        lf = ttk.Frame(f)
        lf.pack(fill="x", pady=(6, 2))
        self.layer_list = tk.Listbox(lf, height=5, activestyle="none", exportselection=False,
                                     font=("Segoe UI", 10), selectbackground="#138496", relief="solid", bd=1)
        self.layer_list.pack(side="left", fill="both", expand=True)
        self.layer_list.bind("<<ListboxSelect>>", self._on_list_select)
        bf = ttk.Frame(lf)
        bf.pack(side="left", fill="y", padx=(4, 0))
        for text, tip, cmd in (("↑", "deasupra", lambda: self.move_layer(1)), ("↓", "dedesubt", lambda: self.move_layer(-1)),
                               ("⧉", "duplică", self.duplicate_layer), ("◐", "ascunde / arată", self.toggle_layer),
                               ("✕", "șterge", self.delete_layer)):
            ttk.Button(bf, text=text, width=3, command=cmd).pack(pady=1)

        self.props = ttk.Frame(f)
        self.props.pack(fill="x", pady=(6, 0))
        self.props.columnconfigure(1, weight=1)
        self.props.columnconfigure(3, weight=1)

        ttk.Separator(f).pack(fill="x", pady=6)
        ttk.Button(f, text="Încarcă pozele pentru CSV…", command=self.load_assets).pack(fill="x")
        self.assets_info = hint(f, "")
        self.assets_info.pack(fill="x")

    def _build_export(self, parent):
        f = self._section(parent, "4. Export")
        ttk.Label(f, text="Nume fișiere").pack(anchor="w")
        self.pattern_var = tk.StringVar(value=self.project.export.pattern)
        self.pattern_entry = ttk.Entry(f, textvariable=self.pattern_var)
        self.pattern_entry.pack(fill="x")
        self.pattern_var.trace_add("write", lambda *_: setattr(self.project.export, "pattern", self.pattern_var.get()))
        self.name_chips = ttk.Frame(f)
        self.name_chips.pack(fill="x", pady=(3, 6))

        g = ttk.Frame(f)
        g.pack(fill="x")
        ttk.Label(g, text="Format").grid(row=0, column=0, sticky="w")
        ttk.Label(g, text="Calitate").grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(g, text="Mărime").grid(row=0, column=2, sticky="w")
        self.format_cb = ttk.Combobox(g, state="readonly", width=8, values=[l for _, l in FORMAT_LABELS])
        self.format_cb.grid(row=1, column=0, sticky="ew")
        self.format_cb.bind("<<ComboboxSelected>>", self._on_format)
        self.quality_var = tk.StringVar(value="92")
        ttk.Spinbox(g, from_=10, to=100, textvariable=self.quality_var, width=6).grid(row=1, column=1, sticky="ew", padx=6)
        self.quality_var.trace_add("write", self._on_quality)
        self.scale_cb = ttk.Combobox(g, state="readonly", width=8, values=[l for _, l in SCALES])
        self.scale_cb.grid(row=1, column=2, sticky="ew")
        self.scale_cb.bind("<<ComboboxSelected>>", self._on_scale)
        for c in range(3):
            g.columnconfigure(c, weight=1)

        ttk.Button(f, text="Generează ZIP…", style="Accent.TButton", command=self.export_zip).pack(fill="x", pady=(8, 2))
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Button(row, text="În folder…", command=self.export_folder).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Doar imaginea curentă…", command=self.export_current).pack(side="left", fill="x", expand=True, padx=(4, 0))

        self.export_box = ttk.Frame(f)
        self.progress = ttk.Progressbar(self.export_box, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True)
        self.progress_label = ttk.Label(self.export_box, width=10, anchor="e")
        self.progress_label.pack(side="left", padx=6)
        ttk.Button(self.export_box, text="Anulează", command=self.export_cancel.set).pack(side="left")
        ttk.Frame(parent, height=10).pack()

    def _build_stage(self, parent):
        bar = ttk.Frame(parent, padding=(10, 6))
        bar.pack(fill="x")
        self.btn_prev = ttk.Button(bar, text="◀", width=3, command=lambda: self.set_current(self.current - 1))
        self.btn_prev.pack(side="left")
        self.row_label = ttk.Label(bar, text="Fără date", width=26, anchor="center")
        self.row_label.pack(side="left", padx=6)
        self.btn_next = ttk.Button(bar, text="▶", width=3, command=lambda: self.set_current(self.current + 1))
        self.btn_next.pack(side="left")
        self.cv = tk.Canvas(parent, bg="#e5e9ee", highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Configure>", lambda e: self.schedule_preview())
        self.cv.bind("<ButtonPress-1>", self._on_press)
        self.cv.bind("<B1-Motion>", self._on_drag)
        self.cv.bind("<ButtonRelease-1>", self._on_release)
        self.cv.bind("<Motion>", self._on_hover)

    def _bind_keys(self):
        self.root.bind_all("<Control-o>", lambda e: self.open_project())
        self.root.bind_all("<Control-s>", lambda e: self.save_project())
        self.root.bind_all("<KeyPress>", self._on_key)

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

    # ------------------------------------------------------------ previzualizare
    def schedule_preview(self) -> None:
        if not self._preview_pending:
            self._preview_pending = True
            self.root.after(10, self._render_preview)

    def _render_preview(self) -> None:
        self._preview_pending = False
        cv = self.cv
        cw, ch = max(1, cv.winfo_width()), max(1, cv.winfo_height())
        cv.delete("all")
        p = self.project
        if p.template is None:
            cv.create_text(cw / 2, ch / 2, justify="center", fill="#4b5563", font=("Segoe UI", 12),
                           text="Alege un template")
            return
        s = max(0.02, min((cw - 40) / p.width, (ch - 40) / p.height, 1.0))
        try:
            img, self.boxes = self.renderer.render(p, self.current_row(), scale=s, preview=True)
        except Exception as exc:  # o eroare de desenare nu trebuie să blocheze interfața
            cv.create_text(cw / 2, ch / 2, text=f"Eroare la desenare:\n{exc}", fill="#b91c1c")
            return
        self.preview_scale = s
        ox, oy = (cw - img.width) / 2, (ch - img.height) / 2
        self.offset = (ox, oy)
        self.photo = ImageTk.PhotoImage(img)
        cv.create_rectangle(ox + 5, oy + 5, ox + img.width + 5, oy + img.height + 5, fill="#c3cad3", outline="")
        cv.create_image(ox, oy, image=self.photo, anchor="nw")
        self._draw_overlay()

    def _to_screen(self, x, y):
        return self.offset[0] + x * self.preview_scale, self.offset[1] + y * self.preview_scale

    def _draw_overlay(self) -> None:
        cv, p = self.cv, self.project
        for g in self.guides:
            if g == "v":
                (x0, y0), (x1, y1) = self._to_screen(p.width / 2, 0), self._to_screen(p.width / 2, p.height)
            else:
                (x0, y0), (x1, y1) = self._to_screen(0, p.height / 2), self._to_screen(p.width, p.height / 2)
            cv.create_line(x0, y0, x1, y1, fill="#db2777", dash=(6, 4))
        layer = self.selected()
        if not layer or layer.hidden or layer.id not in self.boxes:
            return
        b = self.boxes[layer.id]
        pts = [c for pt in b.corners(4 / self.preview_scale) for c in self._to_screen(*pt)]
        cv.create_polygon(pts, outline="white", fill="", width=3)
        cv.create_polygon(pts, outline="#2563eb", fill="", width=1.5, dash=(6, 4))
        if isinstance(layer, ImageLayer):
            hx, hy = pts[4], pts[5]
            cv.create_rectangle(hx - 6, hy - 6, hx + 6, hy + 6, fill="white", outline="#2563eb", width=1.5)

    # ------------------------------------------------------------ mouse și tastatură
    def _point(self, e):
        s = self.preview_scale
        return (e.x - self.offset[0]) / s, (e.y - self.offset[1]) / s

    def _hit(self, x, y):
        pad = 4 / self.preview_scale
        for layer in reversed(self.project.layers):
            b = self.boxes.get(layer.id)
            if not layer.hidden and b and b.contains(x, y, pad):
                return layer
        return None

    def _on_handle(self, layer, x, y) -> bool:
        if not isinstance(layer, ImageLayer) or layer.hidden or layer.id not in self.boxes:
            return False
        b = self.boxes[layer.id]
        lx, ly = b.to_local(x, y)
        r = 10 / self.preview_scale
        return abs(lx - (b.left + b.w)) <= r and abs(ly - (b.top + b.h)) <= r

    def _on_press(self, e):
        self.cv.focus_set()
        if self.project.template is None:
            return
        x, y = self._point(e)
        sel = self.selected()
        if self._on_handle(sel, x, y):
            self.drag = {"mode": "resize", "id": sel.id, "aspect": sel.w / max(1, sel.h)}
            return
        hit = self._hit(x, y)
        self.select(hit.id if hit else None)
        if hit:
            self.drag = {"mode": "move", "id": hit.id, "dx": x - hit.x, "dy": y - hit.y}

    def _on_drag(self, e):
        if not self.drag:
            return
        layer = self.project.find(self.drag["id"])
        if layer is None:
            return
        x, y = self._point(e)
        p = self.project
        if self.drag["mode"] == "move":
            nx, ny = x - self.drag["dx"], y - self.drag["dy"]
            snap = 8 / self.preview_scale
            self.guides = []
            if not e.state & ALT:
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
            w = max(8, abs(lx) * 2)
            h = max(8, abs(ly) * 2)
            if not e.state & SHIFT:
                h = w / self.drag["aspect"]
            layer.w, layer.h = round(w), round(h)
        self.schedule_preview()

    def _on_release(self, _e):
        if self.drag:
            self.drag = None
            self.guides = []
            self._sync_prop_vars()
            self.schedule_preview()

    def _on_hover(self, e):
        if self.drag or self.project.template is None:
            return
        x, y = self._point(e)
        if self._on_handle(self.selected(), x, y):
            cursor = "bottom_right_corner"
        elif self._hit(x, y):
            cursor = "fleur"
        else:
            cursor = ""
        if self.cv.cget("cursor") != cursor:
            self.cv.configure(cursor=cursor)

    def _on_key(self, e):
        focus = self.root.focus_get()
        if isinstance(focus, (tk.Entry, ttk.Entry, tk.Text, tk.Listbox, tk.Spinbox, ttk.Treeview)):
            return
        if e.keysym == "Next":
            self.set_current(self.current + 1)
            return
        if e.keysym == "Prior":
            self.set_current(self.current - 1)
            return
        layer = self.selected()
        if not layer:
            return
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
        elif e.keysym == "Escape":
            self.select(None)

    # ------------------------------------------------------------ rânduri (CSV)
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

    def apply_csv(self, headers, rows, delimiter, name):
        p = self.project
        p.headers, p.rows, p.delimiter, p.csv_name = list(headers), list(rows), delimiter, name
        self.current = 0
        # dacă tiparul numelor folosește coloane inexistente, trecem pe prima coloană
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
        self.set_status(f"CSV încărcat: {len(rows)} rânduri.")

    def refresh_csv(self):
        p = self.project
        tree = self.tree
        tree.delete(*tree.get_children())
        cols = ["#"] + list(p.headers)
        ids = [f"c{i}" for i in range(len(cols))]
        tree.configure(columns=ids)
        for cid, text in zip(ids, cols):
            tree.heading(cid, text=text)
            tree.column(cid, width=36 if cid == "c0" else 120, minwidth=30, stretch=False, anchor="w")
        limit = 1000
        for i, r in enumerate(p.rows[:limit]):
            tree.insert("", "end", iid=str(i), values=[i + 1] + [r.get(h, "") for h in p.headers])
        if p.headers:
            self.csv_info.configure(text=f"{p.csv_name + ' · ' if p.csv_name else ''}{len(p.rows)} rânduri")
            self.btn_per_column.pack(fill="x", pady=(4, 0), after=self.btn_per_column.master.winfo_children()[0])
        else:
            self.csv_info.configure(text="")
            self.btn_per_column.pack_forget()
        if p.rows:
            tree.selection_set("0")

    def _on_tree_select(self, _e):
        sel = self.tree.selection()
        if sel:
            i = int(sel[0])
            if i != self.current:
                self.current = i
                self.refresh_nav()
                self.schedule_preview()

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
        n = len(self.project.rows)
        self.row_label.configure(text=f"Rândul {self.current + 1} din {n}" if n else "Fără date: se văd câmpurile {…}")
        self.btn_prev.state(["!disabled"] if n and self.current > 0 else ["disabled"])
        self.btn_next.state(["!disabled"] if n and self.current < n - 1 else ["disabled"])

    def refresh_name_chips(self):
        for w in self.name_chips.winfo_children():
            w.destroy()
        self._chips(self.name_chips, lambda h: self.pattern_entry.insert("insert", "{" + h + "}"))

    def _chips(self, parent, on_pick, per_row=3):
        for i, h in enumerate(self.project.headers):
            ttk.Button(parent, text="{" + h + "}", style="Chip.TButton",
                       command=lambda h=h: on_pick(h)).grid(row=i // per_row, column=i % per_row, sticky="ew", padx=1, pady=1)
        for c in range(per_row):
            parent.columnconfigure(c, weight=1)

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
            sx, sy = img.width / old.width, img.height / old.height
            for layer in p.layers:
                layer.x, layer.y = round(layer.x * sx), round(layer.y * sy)
        p.template, p.template_name = img, name
        self.refresh_template_info()
        self.build_props()
        self.schedule_preview()

    def refresh_template_info(self):
        p = self.project
        self.tpl_info.configure(text=f"{p.template_name} · {p.width} × {p.height} px" if p.template else "")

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

    # ------------------------------------------------------------ straturi
    def add_layer(self, layer):
        self.project.layers.append(layer)
        self.selected_id = layer.id
        self.refresh_layers()
        self.build_props()
        self.schedule_preview()

    def add_text(self):
        p = self.project
        text = "{" + p.headers[0] + "}" if p.headers else "Text nou"
        self.add_layer(TextLayer(text=text, x=round(p.width / 2), y=round(p.height / 2),
                                 size=max(12, round(p.height / 14)), font=fonts.default_family()))

    def add_text_per_column(self):
        p = self.project
        n = len(p.headers)
        if not n:
            return
        size = max(12, round(p.height / (n * 3 + 4)))
        for i, h in enumerate(p.headers):
            p.layers.append(TextLayer(text="{" + h + "}", x=round(p.width / 2), y=round(p.height * (i + 1) / (n + 1)),
                                      size=size, font=fonts.default_family()))
        self.selected_id = p.layers[-1].id
        self.refresh_layers()
        self.build_props()
        self.schedule_preview()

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
        guess = next((h for h in p.headers if re.search(r"foto|poz|imag|photo|pic|avatar", h, re.I)),
                     p.headers[0] if p.headers else "")
        side = round(min(p.width, p.height) / 4)
        self.add_layer(ImageLayer(source="column", column=guess, shape="circle", border_width=6,
                                  x=round(p.width / 2), y=round(p.height / 2), w=side, h=side))

    def _selected_index(self):
        layer = self.selected()
        return self.project.layers.index(layer) if layer else -1

    def move_layer(self, delta):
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

    def refresh_layers(self):
        lb = self.layer_list
        lb.delete(0, "end")
        self.list_ids = []
        for layer in reversed(self.project.layers):  # primul în listă = desenat deasupra
            lb.insert("end", layer.label() + ("   (ascuns)" if layer.hidden else ""))
            if layer.hidden:
                lb.itemconfigure("end", foreground="#9ca3af")
            self.list_ids.append(layer.id)
        if self.selected_id in self.list_ids:
            i = self.list_ids.index(self.selected_id)
            lb.selection_set(i)
            lb.see(i)

    def _on_list_select(self, _e):
        sel = self.layer_list.curselection()
        if sel:
            self.select(self.list_ids[sel[0]])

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
        self.refresh_assets_info()
        self.build_props()
        self.schedule_preview()
        self.set_status(f"{ok} poze încărcate.")

    def refresh_assets_info(self):
        n = self.project.asset_count()
        self.assets_info.configure(text=f"{n} poze încărcate" if n else "")

    # ------------------------------------------------------------ panoul de proprietăți
    def layer_changed(self):
        self.schedule_preview()
        layer = self.selected()
        if layer and layer.id in self.list_ids:
            i = self.list_ids.index(layer.id)
            label = layer.label() + ("   (ascuns)" if layer.hidden else "")
            if self.layer_list.get(i) != label:
                self.layer_list.delete(i)
                self.layer_list.insert(i, label)
                self.layer_list.selection_set(i)

    def _num(self, parent, layer, attr, lo=-100000, hi=100000, inc=1.0):
        var = tk.StringVar(value=fmt_num(getattr(layer, attr)))
        sb = ttk.Spinbox(parent, from_=lo, to=hi, increment=inc, textvariable=var, width=8)

        def changed(*_):
            if self._syncing:
                return
            try:
                v = float(var.get().replace(",", "."))
            except ValueError:
                return
            setattr(layer, attr, max(lo, min(hi, v)))
            self.layer_changed()
        var.trace_add("write", changed)
        self.prop_vars[attr] = var
        return sb

    def _pct(self, parent, layer, attr):
        var = tk.StringVar(value=fmt_num(round(getattr(layer, attr) * 100)))
        sb = ttk.Spinbox(parent, from_=0, to=100, increment=5, textvariable=var, width=8)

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
            if rebuild:
                self.build_props()
        return ttk.Checkbutton(parent, text=text, variable=var, command=changed)

    def _choice(self, parent, layer, attr, options, rebuild=False, width=18):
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
        """Pune pe un rând perechi (etichetă, widget)."""
        for k, (label, widget) in enumerate(pairs):
            ttk.Label(parent, text=label).grid(row=row, column=2 * k, sticky="w", padx=(0 if k == 0 else 10, 4), pady=2)
            widget.grid(row=row, column=2 * k + 1, sticky="ew", pady=2)
        return row + 1

    def build_props(self):
        for w in self.props.winfo_children():
            w.destroy()
        self.prop_vars = {}
        layer = self.selected()
        if layer is None:
            return
        if isinstance(layer, TextLayer):
            self._text_props(layer)
        else:
            self._image_props(layer)

    def _text_props(self, layer: TextLayer):
        f = self.props
        txt = tk.Text(f, height=2, wrap="word", font=("Segoe UI", 10), undo=True, relief="solid", bd=1)
        txt.insert("1.0", layer.text)
        txt.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, 2))

        def on_text(_e=None):
            new = txt.get("1.0", "end-1c")
            if new != layer.text:
                layer.text = new
                self.layer_changed()
        txt.bind("<KeyRelease>", on_text)
        txt.bind("<<Paste>>", lambda e: self.root.after(1, on_text))
        chips = ttk.Frame(f)
        chips.grid(row=2, column=0, columnspan=4, sticky="ew")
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

        r = 3
        font_cb.pack(side="left", fill="x", expand=True)
        ttk.Button(ff, text="…", width=3, command=lambda: self._choose_font(layer)).pack(side="left", padx=(2, 0))
        if layer.font_file:
            ttk.Button(ff, text="✕", width=3, command=lambda: (setattr(layer, "font_file", ""), self.layer_changed(),
                                                               self.build_props())).pack(side="left")
            font_cb.set(Path(layer.font_file).stem)
        r = self._pairs(f, r, ("Font", ff), ("Mărime", self._num(f, layer, "size", 1, 2000)))
        r = self._pairs(f, r, ("Culoare", self._color(f, layer, "color")), ("Aliniere", self._choice(f, layer, "align", ALIGN, width=10)))
        checks = ttk.Frame(f)
        checks.grid(row=r, column=0, columnspan=4, sticky="w", pady=2)
        self._check(checks, layer, "bold", "Bold").pack(side="left")
        self._check(checks, layer, "italic", "Italic").pack(side="left", padx=8)
        self._check(checks, layer, "uppercase", "MAJUSCULE").pack(side="left")
        self._check(checks, layer, "shadow", "Umbră", rebuild=True).pack(side="left", padx=8)
        r += 1
        r = self._pairs(f, r, ("X", self._num(f, layer, "x")), ("Y", self._num(f, layer, "y")))
        r = self._pairs(f, r, ("Lățime max.", self._num(f, layer, "max_width", 0)),
                        ("Prea lung", self._choice(f, layer, "overflow", OVERFLOW, width=10)))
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
        r = self._pairs(f, 0, ("Sursă", self._choice(f, layer, "source", SOURCE, rebuild=True, width=12)))
        if layer.source == "fixed":
            bf = ttk.Frame(f)
            bf.grid(row=r, column=0, columnspan=4, sticky="w", pady=2)
            ttk.Button(bf, text="Schimbă imaginea…", command=lambda: self._replace_image(layer)).pack(side="left")
            ttk.Button(bf, text="Proporții originale", command=lambda: self._original_ratio(layer)).pack(side="left", padx=6)
            r += 1
        else:
            headers = list(self.project.headers)
            if layer.column and layer.column not in headers:
                headers.insert(0, layer.column)
            options = [(h, h) for h in headers] or [("", "—")]
            r = self._pairs(f, r, ("Coloana", self._choice(f, layer, "column", options, width=12)))
        r = self._pairs(f, r, ("X", self._num(f, layer, "x")), ("Y", self._num(f, layer, "y")))
        r = self._pairs(f, r, ("Lățime", self._num(f, layer, "w", 1)), ("Înălțime", self._num(f, layer, "h", 1)))
        r = self._pairs(f, r, ("Încadrare", self._choice(f, layer, "fit", FIT, width=10)),
                        ("Formă", self._choice(f, layer, "shape", SHAPE, rebuild=True, width=10)))
        if layer.shape == "rounded":
            r = self._pairs(f, r, ("Rază colțuri", self._num(f, layer, "radius", 0)))
        r = self._pairs(f, r, ("Chenar px", self._num(f, layer, "border_width", 0, 500)),
                        ("Culoare", self._color(f, layer, "border_color")))
        r = self._pairs(f, r, ("Opacitate %", self._pct(f, layer, "opacity")),
                        ("Rotație °", self._num(f, layer, "rotation", -360, 360)))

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
    def _on_format(self, _e):
        self.project.export.format = FORMAT_LABELS[self.format_cb.current()][0]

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
            messagebox.showwarning("Export", "Încarcă mai întâi un template (pasul 2).", parent=self.root)
            return False
        if need_rows and not self.project.rows:
            messagebox.showwarning("Export", "Încarcă un fișier CSV cu date (pasul 1).", parent=self.root)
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
        snapshot = self.project.snapshot()
        self.export_cancel.clear()
        self.exporting = True
        self.progress.configure(maximum=len(snapshot.rows), value=0)
        self.progress_label.configure(text=f"0 / {len(snapshot.rows)}")
        self.export_box.pack(fill="x", pady=(6, 0))
        q = self.export_queue

        def worker():
            try:
                names = export_all(snapshot, dest, progress=lambda i, n: q.put(("progress", i, n)),
                                   cancelled=self.export_cancel.is_set)
                q.put(("done", names, dest))
            except Exception as exc:
                q.put(("error", exc))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self._poll_export)

    def _poll_export(self):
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

    def load_demo(self):
        self.set_project(demo_project())
        self.selected_id = self.project.layers[0].id
        self.refresh_layers()
        self.build_props()
        self.set_status("Exemplu încărcat")

    def set_project(self, project: Project):
        self.project = project
        self.renderer = Renderer()
        self.selected_id = None
        self.current = 0
        self.refresh_all()

    def refresh_all(self):
        self.sync_template_controls()
        self.sync_export_controls()
        self.refresh_template_info()
        self.refresh_csv()
        self.refresh_name_chips()
        self.refresh_nav()
        self.refresh_layers()
        self.refresh_assets_info()
        self.build_props()
        self.schedule_preview()


def run(demo: bool = False) -> None:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # text clar pe ecrane cu scalare
        except Exception:
            pass
    root = tk.Tk()
    app = App(root)
    if demo:
        app.load_demo()
    root.mainloop()
