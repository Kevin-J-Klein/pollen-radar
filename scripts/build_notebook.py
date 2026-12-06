"""Builds notebooks/01_pipeline_walkthrough.ipynb (keeps the notebook diff-friendly in Git).

    python scripts/build_notebook.py
"""

from pathlib import Path

import nbformat as nbf

OUT = Path(__file__).resolve().parents[1] / "notebooks" / "01_pipeline_walkthrough.ipynb"

cells = []


def md(text: str) -> None:
    cells.append(nbf.v4.new_markdown_cell(text.strip()))


def code(text: str) -> None:
    cells.append(nbf.v4.new_code_cell(text.strip()))


# ---------------------------------------------------------------------------
md("""
# 🌼 Pollen-Radar – die Pipeline Schritt für Schritt

Dieses Notebook geht die ganze Pipeline von oben nach unten durch und ruft dabei **den echten Code**
aus dem Repo auf. Es ist zum Lernen und Ausprobieren gedacht. Die eigentliche Pipeline
(Python-Ingestion + dbt-Modelle) bleibt in den Dateien – das Notebook ist das «Cockpit».

```
MeteoSchweiz (CSV)  →  Bronze (roh)  →  Silver (bereinigt)  →  Gold (fürs Reporting)
     Kapitel 1          Kapitel 2         Kapitel 3+4            Kapitel 5+6
```

**Starten:** im Terminal im Projektordner
```bash
source .venv/bin/activate
pip install -r requirements-notebook.txt   # einmalig
jupyter lab
```
Dann dieses Notebook öffnen und die Zellen mit `Shift + Enter` der Reihe nach ausführen.
""")

md("""
## 0. Setup

`SOURCE` bestimmt, woher die Daten kommen:
- `"api"` – echte Daten von MeteoSchweiz (braucht Internet, beim ersten Mal ein paar Minuten)
- `"fixtures"` – synthetische Testdaten im Originalformat (offline, sofort)
""")

code('''
SOURCE = "api"   # "api" oder "fixtures"
''')

code('''
import os
import sys
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT))

from ingestion.load_duckdb import FIXTURES, run
from ingestion.meteoswiss import COLLECTION_POLLEN, FileSpec, fetch

DB = ROOT / "data" / ("pollen.duckdb" if SOURCE == "api" else "notebook_fixtures.duckdb")
FIXTURES_DIR = FIXTURES if SOURCE == "fixtures" else None

pd.set_option("display.max_columns", 30)


def q(sql: str) -> pd.DataFrame:
    """SQL-Abfrage auf die DuckDB-Datenbank -> pandas DataFrame.

    Die Verbindung wird jedes Mal wieder geschlossen, damit dbt die Datenbank
    danach beschreiben kann (DuckDB erlaubt nur einen Schreiber gleichzeitig).
    """
    with duckdb.connect(str(DB), read_only=True) as con:
        return con.sql(sql).df()


print("Projekt:", ROOT)
print("Datenbank:", DB)
''')

# ---------------------------------------------------------------------------
md("""
## 1. Eine Rohdatei anschauen

MeteoSchweiz liefert **eine CSV-Datei pro Station**. Der Dateiname sagt, was drin ist:

`ogd-pollen_pzh_d_recent.csv` = Pollen · Station Zürich (PZH) · **d**aily · **recent** (laufendes Jahr bis gestern)

Zuerst die Datei so, wie sie vom Server kommt – noch ohne pandas:
""")

code('''
spec = FileSpec(COLLECTION_POLLEN, "pzh", "d", "recent")
print("Datei:", spec.filename)

raw_path = (FIXTURES_DIR / spec.filename) if FIXTURES_DIR else None
if raw_path:
    raw_text = raw_path.read_bytes().decode("cp1252")
else:
    import requests
    from ingestion.meteoswiss import resolve_url
    raw_text = requests.get(resolve_url(spec), timeout=60).content.decode("cp1252")

print("\\n".join(raw_text.splitlines()[:5]))
''')

md("""
**Was fällt auf?**
- Trennzeichen ist `;` (nicht `,`), Datum im Format `dd.mm.yyyy HH:MM` (in UTC)
- Die Spaltennamen sind Codes, z.B. `kabetud1` = **Bet**ula (Birke), **d**aily, Variante **1** (Tagesmittel 0–0 Uhr UTC).
  Variante `0` ist das Tagesmittel von 6 bis 6 Uhr UTC. Wir verwenden die `1`-Variante.
- Fehlende Werte sind einfach leere Felder

Jetzt mit der Funktion aus `ingestion/meteoswiss.py` einlesen:
""")

code('''
df_raw = fetch(spec, FIXTURES_DIR)
df_raw.head()
''')

code('''
df_raw.dtypes
''')

md("""
👉 **Alle Spalten sind Text (`object`)** – auch Datum und Zahlen. Das ist Absicht:
Bronze soll eine **unveränderte Kopie** der Quelle sein. Wenn wir beim Umwandeln einen Fehler machen,
können wir ihn später korrigieren, ohne neu herunterzuladen. Typisiert wird erst in Silver (dbt).

Dazu kommen zwei technische Spalten: `_source_file` (woher) und `_loaded_at` (wann geladen).
""")

# ---------------------------------------------------------------------------
md("""
## 2. Bronze laden

Jetzt laden wir alle Stationen aus `dbt/seeds/station_mapping.csv` – Pollen **und** die zugeordneten
Wetterstationen. `mode="initial"` = Archiv (`historical`) + laufendes Jahr (`recent`).
""")

code('''
run(mode="initial", source=SOURCE, db_path=DB)
''')

code('''
q("""
    select table_name, estimated_size as rows
    from duckdb_tables()
    where table_name like 'bronze_%'
    order by table_name
""")
''')

md("""
### Gibt es Duplikate?

Die Dateien `historical` und `recent` können sich überschneiden, und bei jedem täglichen Lauf
hängen wir `recent` **nochmals an** (Bronze ist *append-only*). Dieselbe Station am selben Tag kann
also mehrfach vorkommen:
""")

code('''
q("""
    select station_abbr, reference_timestamp, count(*) as anzahl, list(_source_file) as dateien
    from bronze_pollen_daily
    group by station_abbr, reference_timestamp
    having count(*) > 1
    order by reference_timestamp desc
    limit 10
""")
''')

md("""
👉 Diese Duplikate räumen wir **nicht** in Bronze auf, sondern in Silver. Regel: *der neueste Load gewinnt*.
""")

# ---------------------------------------------------------------------------
md("""
## 3. dbt ausführen

`dbt build` macht der Reihe nach:
1. **seed** – CSV-Dateien aus `dbt/seeds/` als Tabellen laden (Stationszuordnung, Pollenarten)
2. **run** – alle Modelle aus `dbt/models/` bauen, in der richtigen Reihenfolge (Abhängigkeiten über `ref()`)
3. **test** – nach jedem Modell die Datenqualitätstests ausführen

Die kleine Funktion `dbt()` startet dbt genau wie im Terminal (`make build`) und zeigt die Ausgabe hier an.
""")

code('''
import subprocess

DBT = Path(sys.executable).parent / "dbt"   # dbt aus derselben virtuellen Umgebung
DBT_ENV = {**os.environ, "DUCKDB_PATH": str(DB), "DBT_USE_COLORS": "false"}


def dbt(*args: str) -> bool:
    """Führt dbt aus wie im Terminal (cd dbt && dbt ... --target dev) und zeigt die Ausgabe."""
    cmd = [str(DBT), *args, "--profiles-dir", ".", "--target", "dev"]
    proc = subprocess.run(cmd, cwd=ROOT / "dbt", env=DBT_ENV, capture_output=True, text=True)
    print(proc.stdout[-6000:], proc.stderr[-2000:])
    return proc.returncode == 0


print("Erfolgreich:", dbt("build"))
''')

md("""
### Was dbt aus einem Modell macht

In `dbt/models/staging/stg_meteoswiss__pollen_daily.sql` steht SQL mit **Jinja** (`{{ ... }}`, `{% for %}`).
dbt übersetzt das in reines SQL. Vergleiche die Vorlage mit dem Ergebnis:
""")

code('''
model = "staging/stg_meteoswiss__pollen_daily.sql"
print("=== Vorlage (dbt/models/" + model + ") ===\\n")
print((ROOT / "dbt" / "models" / model).read_text())
''')

code('''
compiled = ROOT / "dbt" / "target" / "compiled" / "pollen_radar" / "models" / model
print("=== Kompiliert (so läuft es in der Datenbank) ===\\n")
print(compiled.read_text())
''')

md("""
👉 Die `for`-Schleife hat für jede Pollenart eine Zeile erzeugt, und die Macros `meteoswiss_date()` und
`to_float()` (aus `dbt/macros/helpers.sql`) wurden durch SQL ersetzt. Auf Fabric erzeugt dbt aus derselben
Vorlage T-SQL – darum kapseln wir Dialekt-Unterschiede in Macros.
""")

# ---------------------------------------------------------------------------
md("""
## 4. Silver: bereinigt und typisiert
""")

code('''
q("describe silver.stg_meteoswiss__pollen_daily")[["column_name", "column_type"]]
''')

md("👉 Jetzt sind `measurement_date` ein echtes Datum und die Pollenwerte Zahlen. Und die Duplikate?")

code('''
q("""
    select count(*) as duplikate
    from (
        select pollen_station_abbr, measurement_date
        from silver.stg_meteoswiss__pollen_daily
        group by 1, 2
        having count(*) > 1
    )
""")
''')

md("""
### Von «breit» zu «lang» (Unpivot)

In Staging hat jede Pollenart eine eigene Spalte. Für Auswertungen ist eine **Zeile pro Station, Tag
und Pollenart** praktischer (Filter in Power BI, Gruppieren nach Art):
""")

code('''
q("""
    select *
    from silver.int_pollen_daily_long
    where pollen_station_abbr = 'PZH' and concentration > 0
    order by measurement_date desc
    limit 10
""")
''')

# ---------------------------------------------------------------------------
md("""
## 5. Gold: Pollensaison und Frost während der Blüte

`fct_pollen_season` – pro Station, Pollenart und Jahr:
- **Saisonbeginn/-ende**: an dem Tag ist 5 % bzw. 95 % der Jahressumme erreicht
- **Peak**: Tag mit der höchsten Konzentration
- **Frosttage in der Saison**: Tage mit Tiefsttemperatur unter 0 °C, während die Pflanze blüht
""")

code('''
season = q("""
    select s.season_year, t.taxon_de as pollenart, s.season_start, s.season_end,
           s.season_length_days as tage, s.peak_date, s.peak_concentration,
           s.frost_days_in_season as frosttage, s.min_temp_in_season_c as tiefstwert_c
    from gold.fct_pollen_season s
    join gold.dim_pollen_taxon t using (param_code)
    where s.pollen_station_abbr = 'PZH'
    order by s.season_year desc, s.season_start
""")
season.head(14)
''')

# ---------------------------------------------------------------------------
md("""
## 6. Diagramme

### Pollenkurven eines Jahres (Zürich)
""")

code('''
year = int(q("select max(year(measurement_date)) as y from gold.fct_pollen_daily")["y"][0])
daily = q(f"""
    select d.measurement_date, t.taxon_de, d.concentration, d.temp_min_c
    from gold.fct_pollen_daily d
    join gold.dim_pollen_taxon t using (param_code)
    where d.pollen_station_abbr = 'PZH' and year(d.measurement_date) = {year}
    order by d.measurement_date
""")

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 7), sharex=True, height_ratios=[3, 1])
for taxon, grp in daily.groupby("taxon_de"):
    ax1.plot(grp["measurement_date"], grp["concentration"], label=taxon, linewidth=1.2)
ax1.set_ylabel("Pollen / m³")
ax1.set_title(f"Zürich {year}: Pollenkonzentration (Tagesmittel)")
ax1.legend(title="Pollenart", ncol=4)

temp = daily.drop_duplicates("measurement_date").sort_values("measurement_date")
ax2.plot(temp["measurement_date"], temp["temp_min_c"], color="tab:blue", linewidth=0.8)
ax2.axhline(0, color="tab:red", linestyle="--", linewidth=0.8)
ax2.set_ylabel("Tmin °C")
plt.tight_layout()
''')

md("""
### Verschiebt sich der Saisonbeginn?

Mit echten Daten über viele Jahre spannend: Beginnt die Birkenpollen-Saison früher als früher?
(Mit den Testdaten gibt es nur 3 Jahre.)
""")

code('''
start = q("""
    select s.season_year, t.taxon_de, dayofyear(s.season_start) as start_tag
    from gold.fct_pollen_season s
    join gold.dim_pollen_taxon t using (param_code)
    where s.pollen_station_abbr = 'PZH'
""")

from matplotlib.ticker import MaxNLocator

pivot = start.pivot(index="season_year", columns="taxon_de", values="start_tag").sort_index()
ax = pivot.plot(marker="o", figsize=(12, 5))
ax.xaxis.set_major_locator(MaxNLocator(integer=True))
ax.legend(title="Pollenart", bbox_to_anchor=(1.01, 1), loc="upper left")
ax.set_ylabel("Saisonbeginn (Tag im Jahr)")
ax.set_xlabel("Jahr")
ax.set_title("Zürich: Saisonbeginn pro Pollenart")
plt.tight_layout()
''')

# ---------------------------------------------------------------------------
md("""
## 7. Selber ausprobieren

1. **Andere Station:** Ersetze oben `'PZH'` durch `'PBS'` (Basel) oder `'PLU'` (Luzern).
2. **Frost-Schwelle ändern:** Was passiert, wenn erst ab −2 °C Frost gezählt wird?
   ```python
   dbt("build", "--vars", "{frost_threshold_c: -2}")
   ```
   Danach Kapitel 5 nochmals ausführen.
3. **Einen Test kaputt machen:** Ändere in `dbt/models/staging/_staging.yml` den Bereich für
   `temp_max_c` auf `max_value: 20` und führe `dbt build` erneut aus. Was meldet dbt?
4. **Eigenes Modell:** Lege `dbt/models/marts/fct_pollen_monthly.sql` an (Monatsmittel pro Station und Art)
   und baue es mit `dbt("build", "--select", "fct_pollen_monthly")`.
5. **Lineage anschauen:** Im Terminal `make docs` → Browser → unten rechts der Graph.
""")

nb = nbf.v4.new_notebook()
nb["cells"] = cells
nb["metadata"] = {
    "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
    "language_info": {"name": "python"},
}
OUT.parent.mkdir(parents=True, exist_ok=True)
nbf.write(nb, OUT)
print(f"Notebook written to {OUT}")
