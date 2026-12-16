# Cum funcționează generatorul de imagini — explicație detaliată

Documentul explică fiecare funcție a aplicației: ce face pentru utilizator și cum e scrisă în cod.
Numele fișierelor și ale funcțiilor sunt exact cele din proiect, ca să le poți căuta ușor.

---

## 1. Ideea, pe scurt

Aplicația face multe imagini asemănătoare (diplome, ecusoane, invitații, certificate, cărți de vizită)
dintr-o singură imagine model:

```
  template (imaginea de bază)  +  CSV (un tabel)  +  elemente ({NUME}, {NOTA}, poze…)
                                       │
                 pentru fiecare rând din tabel:
                   1. iau template-ul
                   2. înlocuiesc {NUME} cu valoarea din rând
                   3. desenez textele, pozele și desenele
                                       │
                        o imagine nouă pentru fiecare rând
```

Exemplu: CSV-ul are 5 studenți, iar pe template e un text `{NUME}`. Rezultă 5 diplome,
fiecare cu alt nume.

---

## 2. Cum e organizat codul

```
main.py                  pornește aplicația (interfață sau linie de comandă)
generator/
  model.py               DATELE: ce e un text, o imagine, un desen, un proiect; salvare / deschidere JSON
  csvdata.py             citirea și scrierea fișierelor CSV
  fonts.py               găsirea fișierelor de font pe calculator
  render.py              DESENAREA: construiește imaginea pentru un rând (Pillow)
  export.py              generarea tuturor imaginilor (ZIP sau folder)
  history.py             Anulează / Refă
  demo.py                proiectul de exemplu (diploma + pozele de probă)
  sabloane.py            șabloanele gata făcute (ecuson, invitație, certificat, carte de vizită, felicitare)
  theme.py               culorile, fonturile și butoanele / câmpurile rotunjite (desenate cu Pillow)
  gui.py                 INTERFAȚA (Tkinter): butoane, tabel, previzualizare, mouse
  cli.py                 linia de comandă (generare fără interfață)
tests/test_generator.py  testele automate
exemplu.csv              tabelul exemplului (NUME, NOTA, DISCIPLINA, FOTO)
exemplu_poze/            5 poze de probă pentru „Poză din CSV” (avatare cu inițiale)
sabloane/                fiecare șablon ca fișiere: template.png + date.csv
```

Regula principală a proiectului: **interfața nu desenează niciodată singură**. Când trebuie să
arate ceva, `gui.py` cere imaginea de la `render.py`, adică de la același cod folosit și la export.
De aceea, ce vezi în previzualizare este exact ce se generează.

Dependențele merg într-o singură direcție: `gui.py` folosește `render.py`, `render.py` folosește
`model.py`, dar `model.py` nu știe nimic de interfață. Așa, desenarea și exportul pot fi testate
fără să deschizi fereastra (exact asta fac testele și linia de comandă).

Biblioteci folosite:
- **Tkinter** — interfața. Vine cu Python, nu trebuie instalată.
- **Pillow** (`PIL`) — lucrul cu imagini: deschidere, desenare de text și forme, filtre, salvare.
- Din biblioteca standard: `csv`, `json`, `zipfile`, `threading`, `dataclasses`.

---

## 3. Modelul de date (`model.py`)

Tot ce construiește utilizatorul e ținut în obiecte simple, scrise cu `@dataclass`. Un dataclass
e o clasă care primește automat constructorul, comparația `==` și afișarea:

```python
@dataclass
class TextLayer:
    text: str = "Text nou"
    x: float = 0
    y: float = 0
    font: str = "Arial"
    size: float = 48
    color: str = "#111827"
    ...
```

- **`TextLayer`** — un text: conținutul (poate avea `{COLOANA}`), poziția, fontul, culoarea, alinierea,
  rotația, opacitatea, conturul, umbra.
- **`ImageLayer`** — o imagine. Poate fi:
  - fixă, aceeași pe toate imaginile (`source="fixed"`, ex. un logo);
  - luată din CSV (`source="column"`): fiecare rând are poza lui.

  Mai are mărimea (`w`, `h`), forma (dreptunghi / rotunjit / cerc), chenarul și opacitatea.
- **`DrawLayer`** — un desen făcut cu pensula: o listă de linii (`strokes`), fiecare cu culoare,
  grosime și puncte. Detalii în secțiunea 9.6.
- **`Adjust`** — ajustările template-ului (luminozitate, contrast, alb-negru…).
- **`ExportCfg`** — setările de export: tiparul numelor, formatul, calitatea, mărimea.
- **`Project`** — totul la un loc: template-ul, lista de elemente, datele din CSV, pozele încărcate.

**Coordonatele.** `x` și `y` sunt în pixeli ai template-ului și reprezintă **centrul** elementului.
De aceea „centrat pe pagină” înseamnă simplu `x = lățime / 2`.

**Ordinea.** Elementele se desenează în ordinea din `project.layers`. Ultimul desenat ajunge deasupra.
În interfață lista e afișată invers, ca elementul de sus din listă să fie și cel de deasupra în imagine.

**Numele din listă.** Fiecare tip de element are metoda `title()`, care dă textul afișat în lista
de elemente: primul rând al textului, „poză din {FOTO}” sau „Desen · 3 linii”.

**Id-ul.** Fiecare element are un `id` unic (`uuid4().hex[:8]`). Interfața ține minte elementul selectat
prin id, nu prin poziția în listă, ca selecția să nu se strice când reordonezi elementele.

**Salvarea proiectului** (`Project.to_dict` / `from_dict`):
- Proiectul devine un dicționar și apoi un fișier JSON.
- Imaginile (template-ul, logo-urile) nu pot sta direct în JSON. Le transformăm în PNG, apoi în text
  **base64** (`image_to_b64`).
- Așa, proiectul e un singur fișier care poate fi mutat pe alt calculator.
- Pozele din CSV nu se copiază, se salvează doar căile lor (`asset_paths`), pentru că pot fi sute.

**`open_image`** deschide orice imagine și:
1. o rotește după datele EXIF (`ImageOps.exif_transpose`), altfel pozele făcute cu telefonul apar culcate;
2. o transformă în **RGBA** (roșu, verde, albastru + transparență), ca tot restul codului să lucreze
   cu un singur tip de imagine.

---

## 4. Datele: fișierul CSV (`csvdata.py`)

### 4.1 Citirea

Un CSV salvat din Excel poate arăta foarte diferit de la un calculator la altul, așa că citirea
se face în trei pași:

1. **Codificarea** (`decode_bytes`):
   - întâi încearcă UTF-8; varianta `utf-8-sig` elimină și BOM-ul pus de Excel;
   - dacă nu merge, Windows-1250, cu care Excel-ul românesc salvează diacriticele;
   - la final Latin-1, care nu dă niciodată eroare.
2. **Separatorul** (`detect_delimiter`):
   - Excel în română folosește `;`, în engleză `,`;
   - numărăm de câte ori apare fiecare candidat (`,` `;` tab `|`) în prima linie și îl alegem pe cel mai frecvent;
   - caracterele dintre ghilimele nu se numără: `"Pop, Ana"` e o singură valoare.
3. **Tabelul** (`parse_csv_text`):
   - modulul standard `csv` desparte rândurile și se ocupă de ghilimele;
   - prima linie devine lista de coloane;
   - o coloană fără nume primește `COL3`, iar două coloane cu același nume devin `A` și `A_2`;
   - fiecare rând devine un dicționar: `{"NUME": "Popescu Ana", "NOTA": "10"}`;
   - rândurile complet goale sunt sărite.

### 4.2 Modificarea tabelului din aplicație

În fila **1 · Date**:

- **Dublu-click pe o celulă** (`App._on_tree_double` → `App._edit_cell`):
  - `tree.identify_row` și `tree.identify_column` află pe ce celulă s-a dat click;
  - `tree.bbox` dă dreptunghiul celulei, iar peste el se pune un câmp de text (`entry.place(...)`);
  - **Enter** salvează valoarea în `project.rows`, **Esc** renunță, **Tab** trece la celula următoare;
  - previzualizarea se actualizează imediat.
- **+ Rând** adaugă un rând gol și pornește direct editarea lui.
- **− Rând** șterge rândul curent (Ctrl+Z îl aduce înapoi).
- **Tabel nou…** cere numele coloanelor și creează un tabel gol, fără fișier.
- **Salvează CSV…** (`write_csv`) scrie tabelul înapoi:
  - folosește UTF-8 **cu BOM**, ca Excel să afișeze corect „ș” și „ț”;
  - păstrează separatorul original.

---

## 5. Câmpurile `{COLOANA}` (`render.py`, funcția `substitute`)

Aici e „inima” generatorului. Un text ca `Nota {NOTA}` devine `Nota 10` pentru rândul lui Popescu Ana.

```python
PLACEHOLDER = re.compile(r"\{([^{}]+)\}")    # orice text între acolade

def substitute(text, row):
    def repl(m):
        v = lookup(row, m.group(1))          # caută coloana în rând
        return m.group(0) if v is None else str(v)
    return PLACEHOLDER.sub(repl, text)
```

- Expresia regulată găsește fiecare `{...}`. Pentru fiecare, `repl` întoarce valoarea din rând.
- `lookup` caută numele coloanei exact, apoi fără să țină cont de litere mari și mici.
  Așa, `{nota}` și `{NOTA}` merg la fel.
- Un câmp care nu există (ex. `{LIPSA}`) rămâne scris ca atare, ca să-ți dai seama că e greșit.

Aceeași funcție se folosește și pentru **numele fișierelor** (`diploma_{NUME}` → `diploma_Popescu Ana.png`).

---

## 6. Template-ul și ajustările (`render.py`, funcția `adjust_image`)

Fila **2 · Template**:
- **Alege imaginea…** sau **Pânză goală…** (o imagine de o singură culoare, de mărimea dorită).
- **Ajustări**, fiecare făcută cu Pillow:

| ajustare | cum e făcută |
|---|---|
| Luminozitate, Contrast, Saturație | `ImageEnhance.Brightness / Contrast / Color(...).enhance(valoare / 100)` |
| Alb-negru | imaginea gri, amestecată cu originalul (`Image.blend`) după procent |
| Estompare | `ImageFilter.GaussianBlur` |

- **Chenarul** e un dreptunghi desenat pe marginea imaginii, cu grosimea și culoarea alese.
- Transparența originală (canalul A) e scoasă înainte de ajustări și pusă la loc la final.

**Schimbarea template-ului:** dacă noul template are altă mărime, pozițiile elementelor se
înmulțesc cu raportul dintre mărimi (`App.set_template`). Un text care era la mijloc rămâne la mijloc.

---

## 7. Desenarea textului (`render.py`)

### 7.1 Așezarea în pagină (`layout_text`)

1. Se înlocuiesc câmpurile `{...}` și, dacă e bifat, se trece textul la MAJUSCULE.
2. Dacă textul are o **lățime maximă** și e prea lung:
   - **Micșorează**: se calculează direct mărimea care ar încăpea (`mărime × lățime_max / lățime_text`),
     apoi se scade câte 1 până încape sigur;
   - **Rând nou** (`wrap_lines`): cuvintele se pun pe un rând până nu mai încap, apoi se trece pe rândul următor.

   Așa, „Dumitrescu Ștefan-Alexandru” încape pe diplomă la fel ca „Pop Ana”.
3. `font.getlength(text)` dă lățimea exactă în pixeli a unui text scris cu fontul respectiv.

### 7.2 Desenarea (`draw_text_layer`)

Textul nu se desenează direct pe template, ci pe o **imagine transparentă separată**. Abia apoi aceasta
se lipește peste template. Motivul: pe imaginea separată se pot face ușor efectele:

- **Contur**: parametrul `stroke_width` din `ImageDraw.text`.
- **Umbră**:
  - se ia forma textului (canalul de transparență) și se colorează cu culoarea umbrei;
  - se estompează cu `GaussianBlur`;
  - se pune puțin mai jos și mai la dreapta, iar textul se desenează peste ea.
- **Opacitate**: canalul de transparență se înmulțește cu procentul (`set_opacity`).
- **Rotație** (`place_rotated`):
  - imaginea textului e pusă într-una mai mare, astfel încât punctul (x, y) să fie fix în centru;
  - aceasta se rotește cu `rotate(expand=True)`, deci textul se rotește în jurul punctului lui, nu al colțului.

Aliniere: `anchor="mm"` înseamnă că punctul dat e **mijlocul** textului; `"lm"` e mijlocul marginii
stângi, `"rm"` al celei drepte.

### 7.3 Fonturile (`fonts.py`)

Pillow nu știe ce înseamnă „Arial”, are nevoie de **fișierul** fontului (`arial.ttf`).

- Avem un dicționar cu familia și cele 4 fișiere ale ei: normal, bold, italic, bold+italic. Exemplu: `"Arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf")`.
- Fișierele se caută în folderele de fonturi ale sistemului (Windows, Linux sau macOS).
- În listă apar doar familiile găsite efectiv.
- Se poate alege și un font propriu din fișier (butonul `…`).
- `@lru_cache` ține fonturile deja încărcate în memorie. Încărcarea unui font de pe disc e lentă,
  iar previzualizarea îl folosește de zeci de ori pe secundă când tragi cu mouse-ul.

---

## 8. Imaginile și pozele din CSV (`render.py`)

**Poze din CSV: ideea.** Un text poate avea `{NUME}`, adică altă valoare pe fiecare rând. Elementul
„Poză din CSV” face același lucru cu o poză: pe fiecare imagine generată apare **altă poză**, aleasă
după ce scrie într-o coloană din tabel.

Exemplul din aplicație arată așa:

| NUME | NOTA | … | FOTO |
|---|---|---|---|
| Popescu Ana | 10 | … | ana.png |
| Ionescu Mihai | 9 | … | mihai.png |

Pozele sunt în folderul `exemplu_poze/` și se încarcă singure cu exemplul.
Pe diploma Anei apare `ana.png`, pe a lui Mihai `mihai.png` și tot așa.
Cel mai rapid mod de a-l vedea gata făcut: **Șabloane ▾ → Ecuson pentru eveniment**, unde poza e deja pusă.

**Diferența față de „+ Imagine”:**
- **+ Imagine** = *aceeași* imagine pe toate rezultatele (un logo, o semnătură, o ștampilă);
- **+ Poză din CSV** = *altă* imagine pe fiecare rezultat, aleasă după rândul din tabel.

Ce se întâmplă la generare, pentru fiecare rând:

```
rândul:  Ionescu Mihai | 9 | … | mihai.png
                                    │  1. citesc valoarea din coloana FOTO → „mihai.png”
                                    │  2. caut printre pozele încărcate una numită „mihai” (orice extensie)
                                    │  3. o decupez în forma aleasă (cerc), îi pun chenarul
                                    ▼  4. o așez la poziția elementului
                     ecusonul lui Mihai, cu poza lui
```

Pașii pentru un proiect propriu:
1. În CSV, o coloană (de ex. `FOTO`) are numele pozei fiecărui rând. Poate fi și chiar coloana `NUME`,
   dacă pozele se numesc „Popescu Ana.jpg”, „Ionescu Mihai.jpg” etc.
2. **+ Poză din CSV** adaugă elementul. Coloana e ghicită după nume (FOTO, POZA, IMAGINE…).
3. **Încarcă pozele…** (în proprietățile elementului, sub „Coloana”): se selectează toate pozele deodată.
4. Sub buton apare imediat câte rânduri și-au găsit poza: „✓ Toate cele 5 rânduri au poză” sau, cu roșu,
   „Găsite: 4 din 5. Lipsesc: radu_nou.jpg” (`render.photo_report`).

**Cum se potrivesc numele** (`render.find_photo` și `Project.asset_keys`):
- pozele încărcate sunt ținute într-un dicționar, după numele fișierului scris cu litere mici,
  atât cu extensie, cât și fără (`ana.png` și `ana`);
- valoarea din tabel e transformată la fel, deci `Ana.JPG`, `ana.jpg` și `ana` găsesc toate `ana.png`;
- la desenare, `layer_source` citește valoarea din coloană pentru rândul curent și caută poza;
- dacă poza lipsește, previzualizarea arată un dreptunghi gri cu „lipsește: …”, iar exportul lasă locul gol.

**Încadrarea** (`Renderer._fitted`):
- **Umple** (`ImageOps.fit`): poza acoperă tot dreptunghiul și se taie ce iese în afară.
- **Încape** (`ImageOps.contain`): toată poza e vizibilă și pot rămâne margini goale.
- **Întinde**: poza e deformată exact pe dreptunghi.

**Forma** (`shape_mask`):
- Pentru cerc sau colțuri rotunjite se desenează o **mască** (alb = se vede, negru = nu se vede).
- Masca se desenează de 4 ori mai mare și apoi se micșorează, ca marginea cercului să fie netedă, nu în trepte.
- Tehnica se numește *supersampling*.

**Cache.** Redimensionarea unei poze mari e lentă.
- Renderer-ul ține minte ultimele 64 de poze redimensionate (`OrderedDict`, cele vechi se scot primele).
- Ține minte și template-ul ajustat (`Renderer.base`). Îl recalculează doar dacă s-au schimbat ajustările sau mărimea.

---

## 9. Previzualizarea și mouse-ul (`gui.py`)

### 9.1 Desenarea previzualizării

`App._render_preview`:
1. Calculează scara la care încape template-ul în zona din dreapta:
   `s = min(lățime_zonă / lățime_template, înălțime_zonă / înălțime_template, 1)`.
2. Cere de la `Renderer` imaginea rândului curent, la scara `s`.
3. O pune pe un `Canvas` Tkinter, centrată. Dedesubt e un fundal închis cu puncte fine și o umbră moale
   (un dreptunghi estompat cu `GaussianBlur`). Fundalul se desenează din nou doar când se schimbă mărimea
   ferestrei, nu la fiecare mișcare a mouse-ului (`_stage_background` ține minte ultima variantă).
4. Desenează peste ea conturul elementului selectat și liniile de aliniere.

`schedule_preview` nu desenează imediat. Programează desenarea peste 10 ms și ignoră cererile
care vin până atunci. Când tragi cu mouse-ul, zeci de evenimente pe secundă devin o singură redesenare.

Imaginea afișată e păstrată în `self.photo`. Altfel Python ar șterge-o din memorie (garbage collector)
și pe ecran ar rămâne un dreptunghi gol. E o capcană clasică în Tkinter.

### 9.2 Două sisteme de coordonate

- **pixeli de template** (cei din `layer.x`, `layer.y`), de ex. 1600 × 1130;
- **pixeli de ecran** pe Canvas, unde imaginea e micșorată și mutată la mijloc.

```python
def _to_screen(self, x, y):   # template -> ecran
    return self.offset[0] + x * self.preview_scale, self.offset[1] + y * self.preview_scale

def _point(self, e):          # ecran (click) -> template
    s = self.preview_scale
    return (e.x - self.offset[0]) / s, (e.y - self.offset[1]) / s
```

### 9.3 Click pe un element (`_hit` și clasa `Box`)

La desenare, fiecare element raportează unde a ajuns: o „cutie” (`Box`) cu centrul, rotația și dimensiunile.
La click:
1. Se transformă punctul în coordonate de template.
2. Se caută de sus în jos (`reversed(layers)`) primul element a cărui cutie conține punctul.

Pentru elementele rotite, punctul se rotește invers în jurul centrului (`Box.to_local`). Apoi
verificarea devine una simplă, cu un dreptunghi drept:

```
x' =  dx·cos(−θ) − dy·sin(−θ)
y' =  dx·sin(−θ) + dy·cos(−θ)
```

### 9.4 Mutarea, alinierea și redimensionarea

- **Mutare** (`_on_press` → `_on_drag` → `_on_release`):
  - la apăsare se memorează distanța dintre mouse și centrul elementului;
  - la tragere, noul centru = poziția mouse-ului − acea distanță.
- **Aliniere la centru**: dacă elementul ajunge la mai puțin de 8 pixeli de ecran de mijlocul
  imaginii, se lipește de el și apare o linie roz punctată. Cu **Alt** apăsat, alinierea e dezactivată.
- **Redimensionare**: pătrățelul plin din colțul dreapta-jos al unei imagini.
  - Imaginea e centrată în (x, y), deci lățimea nouă = 2 × distanța de la centru la mouse.
  - Fără **Shift** se păstrează proporțiile.
- **Cursorul** se schimbă (`_on_hover`): săgeți în cruce peste un element, colț peste mâner.
- **Tastatura** (`_on_key`):
  - săgețile mută elementul cu 1 pixel, cu Shift cu 10;
  - PageUp și PageDown schimbă rândul;
  - Delete șterge, Esc deselectează;
  - tastele sunt ignorate cât timp scrii într-un câmp (`_typing`).

### 9.5 Panoul de proprietăți

`build_props` reconstruiește panoul de fiecare dată când se schimbă selecția. Funcțiile mici
`_num`, `_pct`, `_check`, `_choice`, `_color` creează câte un câmp **legat** de un atribut al elementului:

```python
var = tk.StringVar(value=...)
var.trace_add("write", changed)   # la fiecare modificare a câmpului…
def changed(*_):
    setattr(layer, attr, valoare)  # …se schimbă atributul elementului
    self.layer_changed()           # …și se redesenează
```

- `_syncing` e un „steag” pus pe `True` cât timp codul însuși schimbă valorile din câmpuri (de ex. după ce ai
  tras elementul cu mouse-ul, X și Y se actualizează). Fără el, actualizarea câmpului ar fi tratată ca o
  modificare nouă făcută de utilizator.
- Când scrii un număr neterminat (câmp gol sau doar „-”), `float()` dă eroare. Modificarea e ignorată
  până devine un număr valid.

---

### 9.6 Desenul cu pensula (`DrawLayer`)

Butonul **✎ Desen** adaugă un element nou, gol, și pornește pensula.

- **Ce se salvează.** Fiecare linie trasă cu mouse-ul e un dicționar:
  ```python
  {"color": "#e11d48", "width": 8, "points": [x0, y0, x1, y1, ...]}
  ```
  Punctele sunt în pixeli de template, relativ la `(layer.x, layer.y)`. La început `x = y = 0`;
  în modul **Mută** se schimbă doar `x` și `y`, iar toate liniile se mută împreună.
- **În timpul tragerii** (`_on_press` → `_on_drag` → `_on_release`):
  - punctele se adună în `self.drag["pts"]` și linia se desenează direct pe `Canvas` (`_show_stroke`), fără
    Pillow, ca să fie fluidă;
  - un punct nou se adaugă doar dacă mouse-ul s-a mișcat măcar 1,5 pixeli, deci liniile nu au mii de puncte;
  - la eliberarea mouse-ului linia intră în desen: `layer.strokes = layer.strokes + [linie]`.
- **De ce `strokes + [linie]` și nu `strokes.append(linie)`.** Istoricul (Anulează) păstrează copii ale
  elementelor făcute cu `replace()`, care copiază doar „primul nivel”: copia și desenul ar avea *aceeași*
  listă. Cu `append`, linia nouă ar apărea și în copia veche din istoric, iar Anulează n-ar mai șterge nimic.
  Înlocuind lista, copia veche rămâne neatinsă.
- **Radiera** (`_erase_at`) șterge liniile întregi care au un punct aproape de mouse (distanța cu
  `math.hypot`), tot prin înlocuirea listei.
- **Desenarea** (`render.draw_strokes`):
  - se calculează dreptunghiul care cuprinde toate liniile (`DrawLayer.bounds`, cu jumătate din grosime în plus);
  - liniile se desenează cu `ImageDraw.line(..., joint="curve")`, plus câte un cerc la capete, ca să fie rotunjite;
  - `ImageDraw` nu netezește marginile, așa că desenul se face de 3 ori mai mare și apoi se micșorează (LANCZOS);
  - un desen gol nu are cutie (`Box`), deci nu poate fi selectat din greșeală cu un click pe imagine.
- **Esc** oprește pensula (trece în modul Mută); a doua apăsare deselectează elementul.

---

## 10. Anulează / Refă (`history.py`)

Istoricul e o **listă de stări** plus o poziție în ea:

```
stări:   [s0, s1, s2, s3]
                   ^ index        Ctrl+Z -> s1      Ctrl+Y -> s3
```

- **`capture(project)`** face o copie a ce se poate modifica: elementele, ajustările, chenarul și tabelul.
  - Copiile se fac cu `dataclasses.replace`, care păstrează și id-ul. Așa, după Anulează, elementul
    selectat rămâne selectat.
  - Template-ul nu se copiază, fiindcă e o imagine mare. La schimbarea lui, istoricul pornește de la zero.
- **`restore(project, stare)`** pune înapoi tot o copie, ca istoricul să nu poată fi stricat de modificările de după.
- **`push(stare)`**:
  - nu adaugă nimic dacă starea e egală cu cea curentă; dataclass-urile se compară automat câmp cu câmp;
  - dacă ai dat Anulează și apoi faci o modificare nouă, stările „de viitor” se șterg (ca în Word);
  - păstrează cel mult 100 de stări.

**Când se salvează un pas?** Nu la fiecare tastă. După fiecare redesenare, interfața programează un
„punct de salvare” peste 0,4 secunde (`_queue_checkpoint`). Dacă mai vine o modificare între timp,
numărătoarea începe din nou. Tehnica se numește *debounce*. Așa, scrierea lui „800” cifră cu cifră devine
un singur pas, iar tragerea unui element cu mouse-ul se salvează abia când eliberezi butonul.

---

## 11. Exportul (`export.py`)

### 11.1 Numele fișierelor

1. `file_name_for` aplică tiparul (ex. `diploma_{NUME}`) pe rând.
2. `sanitize` înlocuiește caracterele interzise în Windows (`\ / : * ? " < > |`) cu `_`.
3. `unique_name` adaugă `_2`, `_3`… dacă doi studenți au același nume.
   - Comparația se face cu litere mici, pentru că în Windows `Ana.png` și `ana.png` sunt același fișier.

În fila **4 · Export** se vede exemplul numelui pentru rândul curent, ca să verifici tiparul înainte de generare.

### 11.2 Formatele

`encode` transformă imaginea în octeți:
- **PNG**: fără pierderi, păstrează transparența.
- **JPG**: nu are transparență. Imaginea se pune peste un fundal alb, altfel zonele transparente ar ieși negre.
- **WEBP**: fișiere mici, cu calitatea aleasă.

Mărimea (50–200%) e doar scara cu care se apelează `Renderer.render`.

### 11.3 ZIP și folder

- La **ZIP**, imaginile se scriu mai întâi într-un fișier `imagini.zip.partial`, apoi acesta se redenumește.
  Dacă generarea e anulată sau dă eroare, nu rămâne o arhivă pe jumătate.
- Arhiva folosește `ZIP_STORED` (fără compresie), pentru că PNG și JPG sunt deja comprimate.
  O a doua compresie ar lua timp fără să micșoreze fișierul.

### 11.4 Generarea în fundal (`App._start_export`)

Dacă cele 500 de imagini s-ar genera direct în interfață, fereastra ar „îngheța” până la final.
De aceea:

1. Se face o **copie a proiectului** (`snapshot`), ca utilizatorul să poată continua să modifice fără să
   strice exportul în curs.
2. Imaginile se generează într-un **fir de execuție separat** (`threading.Thread`).
3. Firul de lucru **nu atinge interfața**, pentru că Tkinter nu permite asta din alt fir. Trimite mesaje
   într-o **coadă** (`queue.Queue`): „progres 12/500”, „gata”, „eroare”.
4. Interfața citește coada de 10 ori pe secundă (`_poll_export`) și actualizează bara de progres.
5. **Anulează** setează un `threading.Event`. Firul de lucru îl verifică înaintea fiecărei imagini și se oprește.

`_RENDER_LOCK` (un `RLock` din `render.py`) împiedică desenarea simultană a previzualizării și a
exportului. Fonturile FreeType sunt folosite în comun și nu suportă două desenări în același timp.

---

## 12. Interfața (`gui.py` + `theme.py`)

Structura ferestrei:

```
┌ bara de sus: logo · titlu ······· Șabloane Deschide Salvează │ ↶ ↷ │ [Generează imaginile] ┐
├──────────────────────────────┬─────────────────────────────────────────────────────────────┤
│ 1·Date 2·Template 3·Elemente │ ◀ Rândul 2 din 5 ▶  Ionescu Mihai          1600 × 1130 · 62% │
│ 4·Export                     ├─────────────────────────────────────────────────────────────┤
│                              │                                                             │
│  (conținutul filei alese)    │               previzualizarea (fundal închis)               │
│                              │                                                             │
├──────────────────────────────┴─────────────────────────────────────────────────────────────┤
│ bara de stare: „CSV încărcat: 5 rânduri.”                                                   │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **File** (`ttk.Notebook`): pașii sunt separați, deci nu mai trebuie derulată o coloană foarte lungă.
  Aplicația schimbă singură fila când e util:
  - click pe un element din imagine → fila Elemente;
  - export fără CSV → fila Date;
  - pornirea generării → fila Export (acolo apare bara de progres).
- **Cardurile**: fiecare secțiune din stânga (`_section`) e un card alb cu colțuri rotunjite, pe fundal gri.
- **Lista de elemente** e un `ttk.Treeview` cu o singură coloană (nu un `Listbox`), pentru că permite
  o iconiță pe fiecare rând și rânduri mai înalte. Iconițele (T, imagine, persoană, pensulă) sunt desenate
  cu Pillow în `theme.layer_icon`. Fiecare rând are ca id chiar id-ul elementului.
- **`ScrollFrame`**: un `Canvas` cu un `Frame` înăuntru. E metoda standard de a face derulabil un grup
  de widget-uri în Tkinter. Bara de derulare apare doar când conținutul nu încape, dar locul ei e
  rezervat mereu: dacă ar îngusta conținutul când apare, textele s-ar rupe altfel pe rânduri, înălțimea
  s-ar schimba și bara ar apărea și ar dispărea la nesfârșit.
- **Indiciile gri** (`hint`) se rup pe rânduri după lățimea *părintelui*, din același motiv: dacă s-ar
  rupe după propria lățime, ruperea le-ar schimba lățimea, care ar schimba ruperea… o buclă fără sfârșit.
- **Ecranul gol**: fără template, în dreapta apar butoanele „Alege imaginea…” și „Alege un șablon ▾”.
- **Meniul de șabloane**: un `tk.Menu` deschis cu `tk_popup` chiar sub butonul apăsat (în bara de sus
  sau pe ecranul gol). Înainte să înlocuiască un proiect deschis, aplicația cere confirmare.
- **`Tooltip`**: o fereastră mică fără bară de titlu (`overrideredirect`), afișată după 0,45 s
  deasupra unui buton.
- **Tema** (`theme.py`):
  - Pornește de la tema `clam` din `ttk`. Tk nu știe să deseneze colțuri rotunjite, așa că butoanele,
    câmpurile, cardurile, filele, bifele, glisoarele și barele de derulare sunt **imagini desenate cu Pillow**
    la pornire (de 4 ori mai mari, apoi micșorate, ca marginile să fie netede) și date lui `ttk` ca
    „elemente imagine” (`style.element_create(nume, "image", ...)`).
  - Fiecare element are câte o imagine pe stare: normal, sub mouse (`active`), apăsat (`pressed`),
    dezactivat (`disabled`), selectat, cu focus. `ttk` o alege singur pe cea potrivită.
  - **9-slice**: cu `border=r`, colțurile imaginii rămân neschimbate, iar mijlocul se repetă cât e nevoie,
    deci o singură imagine merge pentru butoane de orice mărime. Mijlocul imaginilor e mare (60 px), ca
    `ttk` să aibă puține bucăți de repetat; cu un mijloc de 2 px, fereastra se mișca vizibil mai greu.
  - `style.layout(...)` spune din ce elemente e făcut un widget. Numele contează: glisorul trebuie să se
    termine în `slider`, săgețile câmpului de numere în `uparrow` / `downarrow`, altfel `ttk` nu le găsește.
  - Toate culorile sunt definite într-un singur loc. Accentul violet `#5b5bd6` marchează butoanele principale și selecția.
- **Ecrane cu scalare** (125%, 150%):
  - `SetProcessDpiAwareness(1)` din `run()` face textul clar, nu încețoșat;
  - funcția `px()` mărește distanțele proporțional, ca aspectul să fie la fel pe orice ecran.

### Șabloanele (`sabloane.py`)

Meniul **Șabloane ▾** deschide proiecte gata făcute: diplomă, ecuson, invitație, certificat, carte de vizită, felicitare.

- Fiecare șablon e o funcție care întoarce un `Project` complet:
  1. **imaginea** e desenată cu Pillow: degradeuri (`gradient`), cercuri semitransparente (`overlay`),
     titluri cu spațiu între litere (`spaced`), confetti sau un cod de bare decorativ;
  2. **tabelul** e un text CSV scris direct în cod, cu 5 rânduri inventate;
  3. **elementele** (`TextLayer`, `ImageLayer`) sunt așezate cu coordonate rotunde.
- Textele care nu se schimbă („Se certifică faptul că”) sunt desenate direct pe imagine.
  Doar cele cu `{COLOANA}` sunt elemente, pentru că doar ele diferă de la un rând la altul.
- Elementele decorative aleatorii (stelele, confetti, codul de bare) folosesc `random.Random(seed)`:
  numerele par la întâmplare, dar sunt aceleași la fiecare pornire, deci imaginea nu se schimbă.
- Lista `SABLOANE` leagă numele din meniu de funcția care construiește proiectul.
  Un șablon nou înseamnă o funcție nouă și un rând în această listă.
- `write_files` scrie fiecare șablon în `sabloane/<nume>/` ca `template.png` și `date.csv`,
  pentru cine vrea fișierele separat (`python -m generator.sabloane`).

---

## 13. Linia de comandă (`cli.py`)

Imaginile se pot genera și fără interfață, de exemplu pentru un proiect salvat și un CSV nou:

```powershell
python main.py genereaza --proiect proiect.json --csv studenti.csv --iesire diplome.zip
```

Se folosește `argparse`, cu subcomenzile `gui` (implicit), `genereaza` și `exemplu`. Codul de export este
exact același ca în interfață.

---

## 14. Testele (`tests/test_generator.py`)

36 de teste automate, rulate cu:

```powershell
python -m unittest discover -s tests -v
```

Ce verifică:
- **CSV**: BOM, `;` și ghilimele, tab, rânduri pe mai multe linii, coloane fără nume sau cu nume repetat,
  codificări, salvare și recitire.
- **Câmpuri**: înlocuirea `{NUME}`, litere mari și mici, câmpuri inexistente, nume de fișiere.
- **Desenare**:
  - mărimea imaginii și scara;
  - textul micșorat sau rupt pe rânduri;
  - textul apare chiar la poziția cerută (comparând imaginea cu una albă);
  - poza rotundă din CSV;
  - elementele ascunse;
  - click-ul pe o cutie rotită.
- **Export**: ZIP cu nume duplicate, JPG în folder, anularea (fără arhivă rămasă), erori fără date.
- **Proiect**: salvare și redeschidere identică, până la ultimul pixel.
- **Istoric**: anulează și refă, păstrarea id-urilor, limita de 100 de stări.
- **Desen**: cutia include grosimea liniei, linia roșie apare unde trebuie, mutarea desenului,
  desenul gol fără cutie, copiile independente (și Anulează), salvarea și redeschiderea.
- **Poze din CSV**: exemplul are poză pentru toate rândurile; potrivirea numelor fără extensie și
  fără litere mari/mici; raportul cu pozele lipsă.
- **Linia de comandă**: generarea exemplului.
- **Șabloane**: fiecare se desenează, fiecare `{COLOANA}` folosită există în tabelul lui, iar fișierele se scriu corect.

---

## 15. Întrebări posibile la prezentare

**De ce Pillow și nu desenare direct în Tkinter?**
Tkinter poate doar *afișa*, nu poate salva imagini. Cu Pillow, aceeași funcție produce și previzualizarea,
și fișierele finale, deci nu pot fi diferite.

**Ce se întâmplă dacă un nume e prea lung pentru diplomă?**
Textul are „lățime maximă” cu opțiunea **Micșorează**: fontul scade până încape (`layout_text`).
Cealaltă opțiune, **Rând nou**, rupe textul pe mai multe rânduri.

**Cum găsește aplicația elementul pe care ai dat click?**
Fiecare element raportează la desenare dreptunghiul lui (`Box`). Click-ul se transformă din pixeli
de ecran în pixeli de template și se verifică de sus în jos care dreptunghi îl conține, ținând cont și de rotație.

**De ce nu se blochează fereastra la generarea a sute de imagini?**
Generarea rulează într-un fir de execuție separat și comunică cu interfața printr-o coadă de mesaje.

**Cum merge Anulează?**
După fiecare modificare (cu o întârziere de 0,4 s) se salvează o copie a stării într-o listă.
Ctrl+Z merge cu o poziție înapoi în listă și pune copia înapoi în proiect.

**Cum știe aplicația ce poză să pună pe fiecare diplomă?**
O coloană din tabel (de ex. `FOTO`) are numele pozei. Pentru fiecare rând, `find_photo` caută printre
pozele încărcate pe cea cu același nume, fără să țină cont de extensie și de literele mari/mici.

**Cum ai făcut butoanele rotunjite, dacă Tkinter nu știe colțuri rotunjite?**
Le desenez ca imagini cu Pillow și le dau lui `ttk` ca „elemente imagine”, câte una pentru fiecare
stare (normal, sub mouse, apăsat). Colțurile rămân fixe și doar mijlocul se repetă (9-slice), deci
aceeași imagine merge pentru butoane de orice mărime.

**Cum funcționează pensula?**
Cât tragi cu mouse-ul, linia se desenează direct pe ecran (rapid). La eliberarea mouse-ului, punctele
intră în desen ca o linie nouă, iar la export liniile sunt desenate cu Pillow, la fel ca restul.

**Ce diferență e între „+ Imagine” și „+ Poză din CSV”?**
„+ Imagine” pune aceeași imagine pe toate rezultatele (un logo). „+ Poză din CSV” pune pe fiecare
rezultat altă poză, aleasă după numele scris în tabel, de exemplu fotografia fiecărui participant pe ecuson.

**De ce JSON pentru proiect?**
E text, se poate citi și verifica ușor, iar Python îl scrie și îl citește direct (`json.dumps` / `json.loads`).
Imaginile intră ca text base64, deci proiectul e un singur fișier.
