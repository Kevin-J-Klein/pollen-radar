# Pollen-Radar Schweiz

Datenpipeline für Pollen- und Wetterdaten von MeteoSchweiz: von den CSV-Rohdateien bis zu geprüften
Auswertungstabellen, mit **Python**, **dbt** und **Databricks** (Delta Lake, Unity Catalog).
Die Pipeline läuft täglich automatisch über **Azure DevOps** und lässt sich lokal mit **DuckDB** ohne Cloud-Konto starten.

**Fragestellungen**
- Wann beginnt und endet die Pollensaison je Station und Pollenart, und verschiebt sie sich?
- An wie vielen Tagen gab es Frost während der Saison? Spätfrost ist im Obstbau ein wichtiges Ertragsrisiko.

## Ergebnisse

![Saisonbeginn pro Pollenart in Zürich, 2017 bis 2026](docs/img/saisonbeginn_zuerich.png)

In Zürich schwankt der Saisonbeginn bei Hasel und Erle von Jahr zu Jahr stark, bei der Birke deutlich weniger.
Ein einheitlicher Trend über alle Pollenarten ist in diesen zehn Jahren nicht zu erkennen.

**Zürich 2025** (Auszug aus `fct_pollen_season`)

| Pollenart | Saisonbeginn | Saisonende | Spitzenwert (Pollen/m³) | Frosttage in der Saison |
|---|---|---|---:|---:|
| Hasel | 30.01. | 19.03. | 356 | 16 |
| Erle | 08.02. | 21.03. | 237 | 12 |
| Esche | 22.03. | 20.04. | 703 | 0 |
| Birke | 30.03. | 03.05. | 518 | 0 |
| Gräser | 02.05. | 15.08. | 152 | 0 |

Die Saison umfasst den Zeitraum, in dem 5 % bis 95 % der Jahressumme gemessen werden.

<details>
<summary>Pollenkurven Zürich 2026</summary>

![Pollenkonzentration und Tiefsttemperatur in Zürich 2026](docs/img/pollenkurven_zuerich_2026.png)

Die geraden Linien im April sind eine Messlücke, keine Messwerte.
</details>

## Architektur

```mermaid
flowchart LR
    A[MeteoSchweiz<br/>Open Data, CSV] -->|Python| L[(Landing<br/>Originaldateien)]
    L --> B[(Bronze<br/>Delta, alles als Text)]
    B -->|dbt| C[(Silver<br/>typisiert, dedupliziert)]
    C -->|dbt| D[(Gold<br/>Fakten und Dimensionen)]
    D -.geplant.-> E[Dashboard]
    G[Azure DevOps<br/>CI und täglicher Lauf] -.-> A
    G -.-> C
```

**[Interaktives Schaubild öffnen](https://kevin-j-klein.github.io/pollen-radar/architektur.html)**: zeigt Schritt für Schritt, was bei Pull Request, Merge, täglichem Lauf und lokaler Entwicklung passiert.

| Schicht | Inhalt |
|---|---|
| **Landing** | Original-CSV-Dateien, pro Ladevorgang ein Ordner (nur Databricks) |
| **Bronze** | Rohdaten als Text, ergänzt um Quelldatei und Ladezeitpunkt |
| **Silver** | typisiert und dedupliziert, eine Zeile pro Station, Tag und Pollenart, Saisonberechnung |
| **Gold** | `fct_pollen_daily`, `fct_pollen_season`, `dim_station`, `dim_pollen_taxon` |

Der Erstladevorgang umfasst 12 Pollenstationen mit rund 124'000 Pollen- und 576'000 Wetterzeilen.

### Designentscheide

- **Rohdaten bleiben unverändert.** Bronze enthält nur Text. Fehler bei der Typisierung lassen sich korrigieren, ohne neu herunterzuladen.
- **Der neueste Ladevorgang gewinnt.** Dieselben Tage kommen mehrfach vor (Archivdatei, laufendes Jahr, tägliche Läufe). Silver behält pro Station und Tag nur den neuesten Stand.
- **Download ausserhalb von Databricks.** Die Free Edition schränkt den Internetzugang ein. Deshalb lädt Python die Dateien herunter und legt sie in einem Unity-Catalog-Volume ab.
- **Ein dbt-Projekt für zwei Plattformen.** Unterschiede zwischen den SQL-Dialekten von DuckDB und Databricks sind in Macros gekapselt.
- **CI ohne Cloud.** Pull Requests werden mit synthetischen Testdaten im Originalformat geprüft, ohne Zugangsdaten.

## Datenqualität

25 dbt-Tests laufen bei jedem Build:

- eindeutige Schlüssel in Silver und Gold
- keine negativen Pollenkonzentrationen oder Niederschläge
- plausible Temperaturen und Saisonlängen
- jede Station und Pollenart in `fct_pollen_daily` existiert auch in den Dimensionen

Beim täglichen Lauf prüft `dbt source freshness` zusätzlich, ob die Daten aktuell geladen sind.

## Lokal starten

Voraussetzung: Python 3.11 oder neuer. Ein Cloud-Konto ist nicht nötig.

```bash
make setup && source .venv/bin/activate
make test            # ganze Pipeline mit Testdaten, wie in der CI
```

Mit echten Daten von MeteoSchweiz:

```bash
make load-initial
make build
make docs            # dbt-Dokumentation mit Lineage-Graph
```

Das Notebook `notebooks/01_pipeline_walkthrough.ipynb` führt Schritt für Schritt durch die Pipeline
(zusätzlich `pip install -r requirements-notebook.txt`).

<details>
<summary>Auf Databricks ausführen (Free Edition)</summary>

1. `.env.example` nach `.env` kopieren und Host, Token und HTTP-Pfad des SQL Warehouse eintragen. `.env` wird nicht committet.
2. Installieren, laden und bauen:

```bash
make db-setup
make db-load-initial
make db-build
```

Die Ergebnisse liegen danach im Schema `workspace.gold`.
</details>

## CI/CD

`azure-pipelines.yml` hat zwei Stufen:

1. **CI** bei Pull Requests und Pushes auf `main`: Linting mit ruff, Testdaten laden, `dbt build` auf DuckDB
2. **Databricks** täglich um 06:30 UTC oder manuell: neue Daten laden, Aktualität prüfen, `dbt build`

## Bekannte Grenzen

- **Messlücken** werden nicht aufgefüllt. Fehlen Tage in der Hauptsaison, verschieben sich Beginn und Ende.
- **Kalenderjahr:** Hasel und Erle können schon im Dezember blühen. Diese Tage zählen zum Vorjahr.
- **Aktualität** wird pro Tabelle geprüft, noch nicht pro Station. Fällt eine einzelne Station aus, bleibt das unbemerkt.

## Nächste Schritte

- [ ] Freshness-Test pro Station
- [ ] Restliche Pollenstationen ergänzen
- [ ] Dashboard: Pollenkalender, Saisonverschiebung, Frost während der Saison
- [ ] Inkrementelles Laden von `fct_pollen_daily`

Ein Profil für Microsoft Fabric ist vorbereitet, aber noch nicht getestet.

## Projektstruktur

```
├── ingestion/          Download und Laden nach Bronze (DuckDB, Databricks)
├── dbt/                Modelle, Tests, Macros, Stationszuordnung
├── notebooks/          Rundgang durch die Pipeline
├── scripts/            erzeugt Testdaten
├── fabric/             vorbereitet, nicht getestet
└── azure-pipelines.yml CI und täglicher Lauf
```

## Datenquelle

Quelle: MeteoSchweiz, Open Government Data (CC BY).
