#!/usr/bin/env python3
"""Luo datasetit ja taulut (sql/*.sql). Turvallinen ajaa uudelleen (CREATE TABLE IF NOT EXISTS).

    GCP_PROJECT=oma-projekti python3 create_tables.py              # datasetit raw + processed
    GCP_PROJECT=oma-projekti python3 create_tables.py --dry-run    # näyttää vain lauseet
    python3 create_tables.py --thresholds                          # kysyy omat kynnysarvot TSS-laskentaan
"""
import glob
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
LOCATION = os.environ.get("BQ_LOCATION", "europe-north1")


def statements(project, raw="raw", processed="processed"):
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "sql", "*.sql"))):
        sql = open(f, encoding="utf-8").read()
        out.append((os.path.basename(f)[:-4], sql.replace("{project}", project).replace("{raw}", raw)
                    .replace("{processed}", processed)))
    return out


def ask_pace(prompt):
    v = input(prompt).strip()
    if not v:
        return None
    m, _, s = v.replace(".", ":").replace(",", ":").partition(":")
    try:
        return int(m) * 60 + int(s or 0)
    except ValueError:
        print("    (ei ymmärretty, ohitetaan – muoto esim. 5:10)")
        return None


def ask_int(prompt):
    v = input(prompt).strip()
    try:
        return int(v) if v else None
    except ValueError:
        print("    (ei ymmärretty, ohitetaan)")
        return None


def thresholds(bq, table):
    from google.cloud import bigquery
    n = list(bq.query(f"SELECT COUNT(*) FROM `{table}`").result())[0][0]
    if n:
        print(f"Kynnysarvoja on jo {n} riviä – uusi arvo: lisää rivi, jonka effective_from = muutospäivä.")
        return
    print("Omat kynnysarvot (TSS-laskentaan). Tyhjä = ei tiedossa, voi lisätä myöhemmin.")
    row = {"effective_from": "2000-01-01",
           "run_lt_pace_sec": ask_pace("  Juoksun kynnysvauhti min:s/km (esim. 5:10): "),
           "run_lt_hr": ask_int("  Juoksun kynnyssyke: "),
           "run_hr_max": ask_int("  Maksimisyke: "),
           "bike_ftp": ask_int("  Pyöräilyn FTP (W): "),
           "notes": "asennus"}
    if all(v is None for k, v in row.items() if k not in ("effective_from", "notes")):
        print("  Ei arvoja – ohitetaan.")
        return
    bq.load_table_from_json([row], table, job_config=bigquery.LoadJobConfig(
        schema=bq.get_table(table).schema, write_disposition="WRITE_APPEND")).result()
    print("✓ kynnysarvot tallennettu")


def main():
    project = os.environ.get("GCP_PROJECT")
    if not project:
        sys.exit("Aseta GCP_PROJECT.")
    raw, processed = os.environ.get("RAW_DATASET", "raw"), os.environ.get("PROCESSED_DATASET", "processed")
    stmts = statements(project, raw, processed)
    if "--dry-run" in sys.argv:
        for name, sql in stmts:
            print(f"-- {name}\n{sql}")
        return
    from google.cloud import bigquery
    bq = bigquery.Client(project=project)
    if "--thresholds" in sys.argv:
        thresholds(bq, f"{project}.{raw}.zone_thresholds_history")
        return
    for ds in (raw, processed):
        d = bigquery.Dataset(f"{project}.{ds}")
        d.location = LOCATION
        bq.create_dataset(d, exists_ok=True)
        print(f"✓ dataset {ds} ({LOCATION})")
    for name, sql in stmts:
        bq.query(sql).result()
        print(f"✓ {name}")


if __name__ == "__main__":
    main()
