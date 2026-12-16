# Generator de imagini repetitive (Python)

Sistem de generare a unor imagini pentru elemente repetitive: badge-uri, diplome, ecusoane.

- se încarcă o **listă de câmpuri cu valori dintr-un fișier CSV** (ex. o coloană `NUME` cu numele studenților și o coloană `NOTA` cu nota lor);
- se încarcă o **imagine template**, care se personalizează pentru fiecare rând din CSV (fiecare rând generează o imagine nouă);
- imaginea încărcată se poate **personaliza**: texte, imagini, efecte, chenar.

Scris în întregime în **Python**: interfața grafică cu **Tkinter**, desenarea imaginilor cu **Pillow**.

## Instalare și pornire

Ai nevoie de Python 3.9+ (Tkinter vine odată cu Python pe Windows și macOS) și de Pillow:

```powershell
pip install -r requirements.txt
```

Interfața grafică:

```powershell
python main.py
```

Pentru o demonstrație rapidă: meniul **Șabloane ▾** din bara de sus deschide un proiect gata făcut.

## Șabloane

| șablon | coloane în CSV |
|---|---|
| Diplomă | NUME, NOTA, DISCIPLINA, FOTO |
| Ecuson pentru eveniment (cu poză) | NUME, ROL, FACULTATE, FOTO |
| Invitație | NUME, EVENIMENT, DATA, LOC |
| Certificat de participare | NUME, ATELIER, ORE, DATA |
| Carte de vizită | NUME, FUNCTIE, TELEFON, EMAIL, ORAS |
| Felicitare de ziua de naștere | NUME, VARSTA, MESAJ |

- Din aplicație: **Șabloane ▾** → alegi unul. Se deschid imaginea, tabelul (5 rânduri inventate) și textele deja așezate.
  Apoi înlocuiești tabelul cu al tău (fila Date) și, dacă vrei, imaginea (fila Template).
- Ca fișiere: folderul `sabloane/` are pentru fiecare `template.png` (fundalul, fără texte variabile)
  și `date.csv`. Le poți deschide cu „Alege imaginea…” și „Alege CSV…” sau le poți modifica în alt program.
- Toate imaginile sunt desenate din cod (`generator/sabloane.py`); folderul se recreează cu
  `python -m generator.sabloane`.

Explicația detaliată a fiecărei funcții și a codului: [EXPLICATIE.md](EXPLICATIE.md).

## Cum se folosește

Panoul din stânga are 4 file, în ordinea pașilor. Bara de sus are acțiunile principale:
Șabloane, Deschide, Salvează, Anulează / Refă și **Generează imaginile**.

1. **Date (CSV)**
   - Prima linie conține numele coloanelor.
   - Separatorul (`,` `;` tab `|`) e detectat automat.
   - Codificarea poate fi UTF-8 sau Windows-1250 (CSV salvat din Excel), deci diacriticele se păstrează.
   - Un click pe un rând din tabel îl arată în previzualizare.
   - Tabelul se poate modifica direct: **dublu-click pe o celulă** (Enter salvează, Tab trece la celula următoare, Esc renunță), **+ Rând**, **− Rând**, **Salvează CSV…**.
   - **Tabel nou…** creează un tabel gol, fără fișier CSV.
2. **Template**
   - Alegi o imagine (PNG, JPG, WEBP…) sau creezi o pânză goală.
   - Ajustări disponibile: luminozitate, contrast, saturație, alb-negru, estompare și chenar.
3. **Elemente personalizate**
   - **Text**: scrii `{COLOANA}` în text (ex. `Nota {NOTA}`), iar la generare se înlocuiește cu valoarea din rând.
     - Opțiuni: font (inclusiv un fișier .ttf/.otf propriu), mărime, culoare, aliniere, îngroșat/cursiv/majuscule, rotație, opacitate, contur, umbră.
     - Cu o **lățime maximă**, un text prea lung fie se micșorează automat, fie trece pe rândul următor.
   - **+ Imagine**: un logo sau o semnătură, aceeași pe toate imaginile.
   - **+ Poză din CSV**: pe fiecare imagine apare altă poză, aleasă după o coloană din tabel (ex. `FOTO` = `ana.png`).
     - Pozele se încarcă din proprietățile elementului, cu „Încarcă pozele…”. Acolo se vede și câte rânduri și-au găsit poza.
     - Extensia și literele mari/mici nu contează; coloana poate fi și `NUME`, dacă pozele se numesc „Popescu Ana.jpg”.
     - Exemplul are coloana `FOTO` și 5 poze de probă în `exemplu_poze/`.
     - Forme: dreptunghi, colțuri rotunjite, cerc.
   - **✎ Desen**: desenezi cu mouse-ul direct pe imagine (pensulă cu culoare și grosime, radieră, mutare).
     Desenul apare la fel pe toate imaginile generate, de exemplu o semnătură sau o bifă.
   - Elementele se **trag cu mouse-ul** direct pe imagine și se aliniază automat pe centru (ține Alt apăsat pentru poziționare liberă).
   - Imaginile se redimensionează din pătrățelul din colțul dreapta-jos.
4. **Export**
   - Numele fișierelor pot folosi câmpuri (ex. `diploma_{NUME}`); numele repetate primesc `_2`, `_3`…
   - Formate: PNG, JPG, WEBP. Mărime: 50–200%.
   - Imaginile se generează într-o **arhivă ZIP** sau într-un **folder**. Generarea rulează în fundal, cu bară de progres și buton de anulare.

**Salvează** (bara de sus) păstrează într-un `.json`: template-ul, elementele, ajustările, datele CSV și căile pozelor.

### Scurtături

| tastă | acțiune |
|---|---|
| Ctrl+Z / Ctrl+Y | anulează / refă |
| săgeți (Shift: ×10) | mută elementul selectat |
| Ctrl+D | duplică elementul selectat |
| Delete | șterge elementul selectat |
| Esc | oprește pensula; a doua oară deselectează |
| PageUp / PageDown | rândul anterior / următor |
| Ctrl+O / Ctrl+S | deschide / salvează proiectul |

## Linia de comandă

Imaginile se pot genera și fără interfață, de exemplu pentru un proiect salvat cu un CSV nou:

```powershell
python main.py genereaza --proiect proiect.json --csv studenti.csv --iesire imagini.zip
```

```powershell
python main.py exemplu --iesire diplome.zip
```

```powershell
python main.py genereaza --help
```

## Teste

```powershell
python -m unittest discover -s tests -v
```

## Structura proiectului

```
generator-imagini-python/
├── main.py                 punctul de pornire (interfață sau linie de comandă)
├── requirements.txt        Pillow
├── exemplu.csv             date de test
├── exemplu_poze/           pozele de probă pentru „Poză din CSV”
├── sabloane/               cele 6 șabloane ca fișiere (template.png + date.csv)
├── generator/
│   ├── model.py            straturi (text, imagine), ajustări, proiect + salvare JSON
│   ├── csvdata.py          citirea și salvarea CSV (separator și codificare detectate automat)
│   ├── history.py          istoricul pentru Anulează / Refă
│   ├── theme.py            culorile și stilurile interfeței
│   ├── fonts.py            găsirea fișierelor de font (Windows / Linux / macOS)
│   ├── render.py           motorul de desenare cu Pillow
│   ├── export.py           generarea tuturor imaginilor (ZIP sau folder)
│   ├── demo.py             proiectul de exemplu (diploma)
│   ├── sabloane.py         șabloanele: ecuson, invitație, certificat, carte de vizită, felicitare
│   ├── gui.py              interfața grafică Tkinter
│   └── cli.py              linia de comandă
└── tests/
    └── test_generator.py   teste unitare
```

### Cum funcționează desenarea (`render.py`)

Pentru fiecare rând din CSV:

1. se ia template-ul, cu ajustările aplicate (`ImageEnhance`, `ImageOps`, `ImageFilter`);
2. se desenează chenarul;
3. se desenează straturile în ordine (cel de sus din listă ajunge deasupra):
   - **text**:
     - se înlocuiesc câmpurile `{COLOANA}`;
     - se micșorează sau se împarte pe rânduri dacă e prea lat;
     - se desenează pe o imagine transparentă, cu contur și umbră;
     - imaginea se rotește în jurul punctului (x, y) și se lipește peste template;
   - **imagine**:
     - se încadrează (umple / încape / întinde);
     - se decupează după formă cu o mască netezită;
     - se adaugă chenarul, opacitatea și rotația.

Previzualizarea folosește același motor, la o scară mai mică, plus un cache pentru template-ul ajustat și pozele redimensionate. Așa rămâne fluidă când tragi elementele cu mouse-ul.
