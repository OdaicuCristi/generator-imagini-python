"""Teste pentru partea fără interfață: CSV, câmpuri, desenare, export, proiect.

Rulare:  python -m unittest discover -s tests -v
"""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image, ImageChops

from generator.cli import main as cli_main
from generator.csvdata import decode_bytes, detect_delimiter, parse_csv_text, read_csv, write_csv
from generator.demo import demo_project
from generator.export import export_all, file_name_for, sanitize, unique_name
from generator import sabloane
from generator.history import History, capture, restore
from generator.model import DrawLayer, ImageLayer, Project, TextLayer, copy_layer
from generator.render import Box, Renderer, find_photo, layout_text, photo_report, substitute


class TestCsv(unittest.TestCase):
    def test_bom_and_crlf(self):
        d = parse_csv_text("﻿NUME,NOTA\r\nAna,10\r\nBogdan,9\r\n")
        self.assertEqual(d.headers, ["NUME", "NOTA"])
        self.assertEqual(d.rows, [{"NUME": "Ana", "NOTA": "10"}, {"NUME": "Bogdan", "NOTA": "9"}])

    def test_semicolon_and_quotes(self):
        d = parse_csv_text('NUME;NOTA\n"Pop, Ana";"9,50"\n"Zic ""X""";8')
        self.assertEqual(d.delimiter, ";")
        self.assertEqual(d.rows, [{"NUME": "Pop, Ana", "NOTA": "9,50"}, {"NUME": 'Zic "X"', "NOTA": "8"}])

    def test_tab_multiline_blank_short_rows(self):
        self.assertEqual(detect_delimiter("A\tB\n1\t2"), "\t")
        d = parse_csv_text('A,B\n"multi\nline",x\n\n,\n3')
        self.assertEqual(d.rows, [{"A": "multi\nline", "B": "x"}, {"A": "3", "B": ""}])

    def test_duplicate_and_empty_headers(self):
        self.assertEqual(parse_csv_text("A,A,\n1,2,3").headers, ["A", "A_2", "COL3"])

    def test_empty(self):
        self.assertEqual(parse_csv_text("").headers, [])

    def test_encodings(self):
        self.assertEqual(decode_bytes("Ștefan".encode("utf-8-sig")), "Ștefan")
        self.assertEqual(decode_bytes("Ştefan".encode("cp1250")), "Ştefan")

    def test_write_and_read_back(self):
        headers = ["NUME", "NOTA"]
        rows = [{"NUME": "Dumitrescu Ștefan", "NOTA": "10"}, {"NUME": 'Pop; "Ana"', "NOTA": "9,50"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "date.csv"
            write_csv(path, headers, rows, ";")
            self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))  # BOM pentru Excel
            d = read_csv(path)
        self.assertEqual(d.headers, headers)
        self.assertEqual(d.rows, rows)
        self.assertEqual(d.delimiter, ";")


class TestFields(unittest.TestCase):
    def test_substitute(self):
        row = {"NUME": "Ana", "Nota": "10"}
        self.assertEqual(substitute("{NUME} are {nota}", row), "Ana are 10")
        self.assertEqual(substitute("{ NUME }", row), "Ana")
        self.assertEqual(substitute("{LIPSA}", row), "{LIPSA}")
        self.assertEqual(substitute("{NUME}", None), "{NUME}")

    def test_file_names(self):
        self.assertEqual(file_name_for("diploma_{NUME}", {"NUME": "Pop/Ana?"}, 0), "diploma_Pop_Ana_")
        self.assertEqual(file_name_for("{X}", {"NUME": "a"}, 4), "X")
        self.assertEqual(file_name_for("", {}, 4), "imagine_005")
        self.assertEqual(sanitize("  ..ascuns "), "ascuns")
        used = set()
        self.assertEqual([unique_name("a", ".png", used) for _ in range(3)], ["a.png", "a_2.png", "a_3.png"])


class TestRender(unittest.TestCase):
    def setUp(self):
        self.p = Project(template=Image.new("RGBA", (800, 400), "white"))

    def test_size_and_scale(self):
        r = Renderer()
        img, _ = r.render(self.p, None)
        self.assertEqual(img.size, (800, 400))
        img, _ = r.render(self.p, None, scale=0.5)
        self.assertEqual(img.size, (400, 200))

    def test_shrink_fits_max_width(self):
        layer = TextLayer(text="{NUME}", size=120, max_width=300, overflow="shrink")
        lines, widths, _font, size, _lh = layout_text(layer, {"NUME": "Un nume foarte foarte lung"}, 1.0)
        self.assertLess(size, 120)
        self.assertLessEqual(max(widths), 300)

    def test_wrap(self):
        layer = TextLayer(text="unu doi trei patru cinci șase", size=40, max_width=200, overflow="wrap")
        lines, widths, *_ = layout_text(layer, None, 1.0)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(w <= 200 or " " not in l for l, w in zip(lines, widths)))

    def test_text_is_drawn_at_position(self):
        self.p.layers = [TextLayer(text="HHHH", x=200, y=100, size=60, color="#ff0000")]
        img, boxes = Renderer().render(self.p, None)
        white = Image.new("RGB", img.size, "white")
        bbox = ImageChops.difference(img.convert("RGB"), white).getbbox()
        self.assertIsNotNone(bbox)
        cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        self.assertAlmostEqual(cx, 200, delta=4)
        self.assertAlmostEqual(cy, 100, delta=6)
        self.assertTrue(boxes[self.p.layers[0].id].contains(200, 100))
        self.assertFalse(boxes[self.p.layers[0].id].contains(700, 350))

    def test_circle_photo_from_column(self):
        photo = Image.new("RGBA", (50, 80), (0, 0, 255, 255))
        self.p.assets = {"ana.jpg": photo, "ana": photo}
        layer = ImageLayer(source="column", column="FOTO", x=400, y=200, w=200, h=200, shape="circle")
        self.p.layers = [layer]
        img, _ = Renderer().render(self.p, {"FOTO": "Ana.JPG"})
        self.assertEqual(img.getpixel((400, 200))[:3], (0, 0, 255))     # centrul: poza
        self.assertEqual(img.getpixel((305, 105))[:3], (255, 255, 255))  # colțul: în afara cercului

    def test_hidden_layer_and_adjust(self):
        self.p.layers = [TextLayer(text="X", x=400, y=200, size=200, color="#000000", hidden=True)]
        self.p.adjust.brightness = 50
        img, boxes = Renderer().render(self.p, None)
        self.assertEqual(boxes, {})
        self.assertLess(img.getpixel((400, 200))[0], 140)

    def test_rotated_box(self):
        b = Box(x=100, y=100, rot=90, left=-50, top=-10, w=100, h=20)
        self.assertTrue(b.contains(100, 140))   # după rotire cu 90°, cutia e verticală
        self.assertFalse(b.contains(140, 100))


class TestHistory(unittest.TestCase):
    def test_undo_redo(self):
        p = demo_project()
        h = History()
        h.reset(capture(p))
        self.assertFalse(h.can_undo)
        p.layers[0].x = 100
        self.assertTrue(h.push(capture(p)))
        self.assertFalse(h.push(capture(p)))  # aceeași stare nu se adaugă de două ori
        p.rows[0]["NUME"] = "Alt nume"
        h.push(capture(p))

        restore(p, h.undo())
        self.assertEqual(p.rows[0]["NUME"], "Popescu Ana")
        self.assertEqual(p.layers[0].x, 100)
        restore(p, h.undo())
        self.assertEqual(p.layers[0].x, 800)
        self.assertIsNone(h.undo())
        restore(p, h.redo())
        self.assertEqual(p.layers[0].x, 100)

    def test_new_change_drops_redo_and_ids_survive(self):
        p = demo_project()
        ids = [l.id for l in p.layers]
        h = History()
        h.reset(capture(p))
        p.layers[1].size = 10
        h.push(capture(p))
        restore(p, h.undo())
        self.assertEqual([l.id for l in p.layers], ids)  # selecția rămâne valabilă după Anulează
        p.layers[1].size = 20  # proiectul restaurat se poate modifica fără să strice istoricul
        self.assertEqual(h.states[0].layers[1].size, 38)
        h.push(capture(p))
        self.assertFalse(h.can_redo)

    def test_limit(self):
        p = Project()
        h = History(limit=3)
        h.reset(capture(p))
        for i in range(5):
            p.border_width = i + 1
            h.push(capture(p))
        self.assertEqual(len(h.states), 3)
        self.assertEqual(h.states[-1].border_width, 5)


class TestDrawing(unittest.TestCase):
    def setUp(self):
        self.p = Project(template=Image.new("RGBA", (400, 300), "white"))
        self.d = DrawLayer(strokes=[{"color": "#ff0000", "width": 10, "points": [100, 100, 200, 150]}])
        self.p.layers = [self.d]

    def test_bounds_include_line_width(self):
        self.assertEqual(self.d.bounds(), (95, 95, 205, 155))
        self.assertIsNone(DrawLayer().bounds())

    def test_render_draws_red_line_and_box(self):
        img, boxes = Renderer().render(self.p, None)
        r, g, b, _ = img.getpixel((150, 125))  # mijlocul liniei
        self.assertGreater(r, 200)
        self.assertLess(g, 60)
        self.assertEqual(img.getpixel((50, 250))[:3], (255, 255, 255))
        self.assertTrue(boxes[self.d.id].contains(150, 125))

    def test_moving_moves_the_whole_drawing(self):
        self.d.x, self.d.y = 100, 100
        img, _ = Renderer().render(self.p, None)
        self.assertGreater(img.getpixel((250, 225))[0], 200)
        self.assertEqual(img.getpixel((150, 125))[:3], (255, 255, 255))

    def test_empty_drawing_has_no_box(self):
        self.p.layers = [DrawLayer()]
        _, boxes = Renderer().render(self.p, None)
        self.assertEqual(boxes, {})

    def test_copy_and_history_are_independent(self):
        c = copy_layer(self.d)
        c.strokes[0]["points"][0] = 0
        self.assertEqual(self.d.strokes[0]["points"][0], 100)
        h = History()
        h.reset(capture(self.p))
        self.d.strokes = self.d.strokes + [{"color": "#000000", "width": 4, "points": [10, 10]}]
        h.push(capture(self.p))
        restore(self.p, h.undo())
        self.assertEqual(len(self.p.layers[0].strokes), 1)

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            self.p.save(path)
            q = Project.load(path)
        self.assertIsInstance(q.layers[0], DrawLayer)
        self.assertEqual(q.layers[0].strokes, self.d.strokes)


class TestPhotos(unittest.TestCase):
    def test_demo_has_a_photo_for_every_row(self):
        p = demo_project()
        self.assertEqual(p.asset_count(), 5)
        self.assertEqual(photo_report(p, "FOTO"), (5, 5, []))

    def test_name_matching_ignores_extension_and_case(self):
        p = demo_project()
        for value in ("ana.png", "Ana.JPG", "ANA"):
            self.assertIsNotNone(find_photo(p, value), value)
        self.assertIsNone(find_photo(p, "maria.jpg"))
        p.rows[4]["FOTO"] = "radu_nou.jpg"
        self.assertEqual(photo_report(p, "FOTO"), (4, 5, ["radu_nou.jpg"]))


class TestSabloane(unittest.TestCase):
    def test_every_template_renders_and_fills_every_field(self):
        for s in sabloane.SABLOANE:
            with self.subTest(sablon=s.key):
                p = s.make()
                self.assertEqual(len(p.rows), 5)
                for layer in p.layers:
                    if isinstance(layer, TextLayer):  # fiecare {COLOANA} folosită există în tabel
                        for row in p.rows:
                            self.assertNotIn("{", substitute(layer.text, row), layer.text)
                img, boxes = Renderer().render(p, p.rows[0], scale=0.25)
                self.assertEqual(len(boxes), len(p.layers))

    def test_badge_has_a_photo_for_every_row(self):
        p = sabloane.get("ecuson").make()
        self.assertEqual(photo_report(p, "FOTO"), (5, 5, []))

    def test_write_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folders = sabloane.write_files(tmp)
            self.assertEqual(len(folders), len(sabloane.SABLOANE))
            for d in folders:
                self.assertTrue((d / "template.png").exists())
                self.assertEqual(len(read_csv(d / "date.csv").rows), 5)


class TestExportAndProject(unittest.TestCase):
    def test_zip_export(self):
        p = demo_project()
        p.rows.append(dict(p.rows[0]))  # nume duplicat
        p.export.scale = 0.25
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "out.zip"
            calls = []
            names = export_all(p, dest, progress=lambda i, n: calls.append(i))
            self.assertEqual(len(names), 6)
            self.assertEqual(calls, [1, 2, 3, 4, 5, 6])
            with zipfile.ZipFile(dest) as zf:
                self.assertIsNone(zf.testzip())
                listed = zf.namelist()
                self.assertIn("diploma_Dumitrescu Ștefan-Alexandru.png", listed)
                self.assertIn("diploma_Popescu Ana_2.png", listed)
                img = Image.open(io.BytesIO(zf.read(listed[0])))
                self.assertEqual(img.size, (400, round(1130 * 0.25)))

    def test_folder_export_jpeg_and_cancel(self):
        p = demo_project()
        p.export.format, p.export.scale = "jpeg", 0.2
        with tempfile.TemporaryDirectory() as tmp:
            names = export_all(p, Path(tmp) / "imagini")
            self.assertEqual(len(names), 5)
            self.assertTrue(all(n.endswith(".jpg") for n in names))
            with Image.open(Path(tmp) / "imagini" / names[0]) as img:
                self.assertEqual(img.format, "JPEG")
            stopped = export_all(p, Path(tmp) / "anulat.zip", cancelled=lambda: True)
            self.assertEqual(stopped, [])
            self.assertFalse((Path(tmp) / "anulat.zip").exists())

    def test_export_requires_data(self):
        with self.assertRaises(ValueError):
            export_all(Project(), "x.zip")
        with self.assertRaises(ValueError):
            export_all(Project(template=Image.new("RGBA", (10, 10))), "x.zip")

    def test_project_roundtrip(self):
        p = demo_project()
        p.layers.append(ImageLayer(source="fixed", image=Image.new("RGBA", (30, 20), "red"), name="logo.png"))
        p.adjust.grayscale = 40
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "proiect.json"
            p.save(path)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["app"], "generator-imagini")
            q = Project.load(path)
        self.assertEqual(q.template.size, p.template.size)
        self.assertEqual(q.rows, p.rows)
        self.assertEqual(q.adjust.grayscale, 40)
        self.assertEqual([l.label() for l in q.layers], [l.label() for l in p.layers])
        self.assertEqual(q.layers[-1].image.size, (30, 20))
        r1, _ = Renderer().render(p, p.rows[0], scale=0.25)
        r2, _ = Renderer().render(q, q.rows[0], scale=0.25)
        self.assertEqual(r1.tobytes(), r2.tobytes())

    def test_invalid_project(self):
        with self.assertRaises(ValueError):
            Project.from_dict({"nu": "e proiect"})

    def test_cli_example(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "diplome.zip"
            code = cli_main(["exemplu", "--iesire", str(dest), "--marime", "0.2", "-q"])
            self.assertEqual(code, 0)
            with zipfile.ZipFile(dest) as zf:
                self.assertEqual(len(zf.namelist()), 5)


if __name__ == "__main__":
    unittest.main()
