# 🌼 Pollen-Radar Schweiz

End-to-End-Datenpipeline für Schweizer Pollen- und Wetterdaten von MeteoSchweiz –
von den Rohdaten über eine **Medallion-Architektur** (Landing → Bronze → Silver → Gold)
auf **Databricks** (Delta Lake, Unity Catalog) mit **dbt** – lokal entwickelt und getestet mit DuckDB.

**Fragestellungen**
- Wann beginnt und endet die Pollensaison je Station und Pollenart, und verschiebt sie sich?
- An wie vielen Tagen gab es **Frost während der Blütezeit**? (Spätfrost ist im Obstbau ein zentrales Ertragsrisiko.)

> Datenquelle: MeteoSchweiz Open Government Data (CC-BY) – *Quelle: MeteoSchweiz*.

---

## Architektur

```mermaid
flowchart LR
    A[MeteoSchweiz OGD<br/>STAC API, CSV] -->|Python-Ingestion| L[(Landing<br/>Unity Catalog Volume<br/>Rohdateien, unveränderlich)]
    L -->|read_files| B[(Bronze<br/>Delta, alle Spalten als Text)]
    B -->|dbt staging| C[(Silver<br/>typisiert, dedupliziert)]
    C -->|dbt marts| D[(Gold<br/>Fakten & Dimensionen)]
    D --> E[Dashboard / Power BI]
    G[Azure DevOps<br/>CI/CD + täglicher Lauf] -.orchestriert.-> A
    G -.dbt build + Tests.-> C
```

| Schicht | Databricks | lokal (DuckDB) | Inhalt |
|---|---|---|---|
| **Landing** | Volume `workspace.bronze.landing` | – | Original-CSV-Dateien, pro Ladevorgang ein Ordner |
| **Bronze** | `workspace.bronze.bronze_*` | `main.bronze_*` | Rohdaten 1:1 als Text, plus `_source_file`, `_loaded_at` |
| **Silver** | Schema `workspace.silver` | Schema `silver` | typisiert, dedupliziert («latest load wins»), Unpivot, Saisonberechnung |
| **Gold** | Schema `workspace.gold` | Schema `gold` | `fct_pollen_daily`, `fct_pollen_season`, `dim_station`, `dim_pollen_taxon` |

### Datenmodell (Gold)

- **`fct_pollen_daily`** – Station × Tag × Pollenart: Konzentration (Pollen/m³) + Wetter der zugeordneten Station, Frosttag-Flag
- **`fct_pollen_season`** – Station × Pollenart × Jahr: Saisonbeginn/-ende (5 %/95 % der Jahressumme), Peak, **Frosttage in der Saison**, Tiefsttemperatur
- **`dim_station`** – Pollenstationen inkl. zugeordneter Wetterstation
- **`dim_pollen_taxon`** – Pollenarten (DE/EN/Latein)

### Designentscheide

- **Landing-Zone mit unveränderlichen Rohdateien.** Jeder Ladevorgang legt die Original-CSVs in einem eigenen Ordner ab; Bronze wird daraus jederzeit reproduzierbar neu aufgebaut.
- **Download ausserhalb von Databricks.** Die Databricks Free Edition schränkt den Internetzugang ab, darum lädt Python die Dateien herunter und lädt sie ins Volume hoch (lokal oder im Azure-DevOps-Agent).
- **Bronze ist untypisiert.** Fehler in der Typisierung lassen sich jederzeit neu berechnen, ohne neu herunterzuladen.
- **Deduplizierung in Silver:** Dieselben Tage kommen mehrfach (historical + recent, tägliche Reloads) → `row_number()` pro Station/Tag, neuester Load gewinnt.
- **Portables SQL:** Dasselbe dbt-Projekt läuft auf DuckDB (lokal, CI) und auf Databricks; ein Profil für Microsoft Fabric (T-SQL) ist vorbereitet. Dialekt-Unterschiede sind in Macros gekapselt (`macros/helpers.sql`). Darum `UNION ALL` statt `UNPIVOT` und keine `QUALIFY`-Klausel.
- **CI ohne Cloud:** Die CI-Pipeline läuft mit synthetischen Testdaten im echten MeteoSchweiz-Format – schnell, gratis, ohne Zugangsdaten.
- **Keine Secrets im Repo:** `profiles.yml` liest alles aus Umgebungsvariablen.

---

## Schnellstart (lokal, ohne Cloud)

```bash
make setup && source .venv/bin/activate
make test            # Testdaten erzeugen → Bronze laden → dbt build (wie CI)

make load-initial    # echte Daten von MeteoSchweiz laden
make build           # dbt build auf echten Daten
make docs            # dbt-Doku mit Lineage-Graph im Browser
```

### Lern-Notebook

`notebooks/01_pipeline_walkthrough.ipynb` geht die Pipeline Schritt für Schritt durch
(Rohdatei → Bronze → dbt → Silver → Gold → Diagramme) und ruft dabei den echten Code auf.

```bash
pip install -r requirements-notebook.txt
jupyter lab
```

Exploration im Notebook, Produktion als getestete Pipeline: Die dbt-Modelle bleiben als `.sql`-Dateien
im Repo, das Notebook ist nur das «Cockpit».

## Setup Databricks (Free Edition)

1. **Konto** auf der Databricks-Free-Edition-Seite erstellen → es entsteht ein Workspace mit Katalog `workspace` und einem *Serverless Starter Warehouse*.
2. **Zugangsdaten** in `.env` eintragen (Vorlage: `.env.example`, die Datei `.env` wird nie committet):
   - `DATABRICKS_HOST`: URL des Workspaces
   - `DATABRICKS_TOKEN`: *Settings → Developer → Access tokens → Generate new token*
   - `DATABRICKS_HTTP_PATH`: *SQL Warehouses → Warehouse → Connection details → HTTP path*
3. **Installieren, laden, bauen:**
   ```bash
   make db-setup
   make db-load-initial   # MeteoSchweiz → Landing-Volume → Bronze
   make db-build          # dbt build auf Databricks (Silver + Gold + Tests)
   ```
4. **Ergebnisse** im Databricks *Catalog Explorer* unter `workspace.gold` anschauen oder im *SQL Editor* abfragen.

## CI/CD (Azure DevOps)

`azure-pipelines.yml`:
- **CI** bei jedem Push/PR: Linting, Testdaten laden, `dbt build` (inkl. aller Tests) auf DuckDB, dbt-Doku als Artefakt
- **Databricks** täglich (oder manuell) auf `main`: neue Daten laden (`--mode daily`), `dbt source freshness`, `dbt build`
- Zugangsdaten als Variable Group `pollen-databricks` (Token als Secret)

## Microsoft Fabric (vorbereitet)

Profil `fabric` in `dbt/profiles.yml` und Ingestion-Notebook `fabric/notebooks/nb_ingest_bronze.py` sind vorbereitet.
Dank dbt ist der Wechsel im Wesentlichen ein anderer Adapter (`dbt-fabric`) und `--target fabric`.

## Datenqualität

| Test | Wo |
|---|---|
| Eindeutigkeit des Grains (Station × Tag, Station × Tag × Art) | Silver, Gold |
| Keine negativen Konzentrationen / Niederschläge | Silver, Gold |
| Plausible Temperaturbereiche | Silver |
| Referenzielle Integrität Fakten → Dimensionen | Gold |
| Aktualität der Rohdaten (`dbt source freshness`) | Bronze |

---

## Roadmap

- [x] Ingestion, Bronze, dbt-Modelle, Tests, CI – lokal mit DuckDB
- [ ] Echte Daten laden, Spaltennamen der Metadaten prüfen (siehe *Offene Punkte*)
- [ ] Databricks: Landing, Bronze, dbt build
- [ ] Dashboard (Databricks AI/BI oder Power BI): Pollenkalender, Saisonverschiebung, Frost während der Blüte
- [ ] Optional: Umzug auf Microsoft Fabric
- [ ] Inkrementelle Modelle für `fct_pollen_daily`
- [ ] Optional: Pollenprognose (ML) oder Vergleich mit den ICON-Pollenprognosen von MeteoSchweiz

## Offene Punkte

- **Spaltennamen der Metadaten-Dateien** (`*_meta_stations.csv`) beim ersten echten Lauf prüfen und `stg_meteoswiss__stations.sql` ggf. anpassen.
- **Stationszuordnung** in `dbt/seeds/station_mapping.csv` prüfen und um die restlichen Pollenstationen ergänzen.

## Projektstruktur

```
├── ingestion/            Python: Download MeteoSchweiz OGD → Bronze (DuckDB) bzw. Landing/Bronze (Databricks)
│   └── fixtures/         synthetische Testdateien im Originalformat
├── fabric/notebooks/     vorbereitet: Ingestion für Microsoft Fabric
├── dbt/
│   ├── models/staging/   Silver: Typisierung, Deduplizierung
│   ├── models/intermediate/  Silver: Unpivot, Saisonberechnung
│   ├── models/marts/     Gold: Fakten & Dimensionen
│   ├── seeds/            Stationszuordnung, Pollenarten
│   ├── macros/           portable SQL-Helfer (DuckDB ↔ T-SQL)
│   └── tests/generic/    eigene Datenqualitätstests
├── notebooks/            Lern-Notebook (Walkthrough durch die Pipeline)
├── scripts/              Testdaten- und Notebook-Generator
├── .env.example          Vorlage für Databricks-Zugangsdaten
└── azure-pipelines.yml   CI/CD
```
