"""BigQuery-kirjoitukset. Kaikki kuormalatauksina (ei streamingia), joten saman päivän voi hakea uudelleen
ilman tuplia: päivätaulut MERGE, sekuntitason taulut poisto + lisäys päivittäin."""
import os
import uuid
from datetime import date
from typing import Iterable, List

from google.cloud import bigquery

PROJECT = os.environ.get("GCP_PROJECT")
RAW = os.environ.get("RAW_DATASET", "raw")
PROCESSED = os.environ.get("PROCESSED_DATASET", "processed")


def t(dataset: str, table: str) -> str:
    return f"{PROJECT}.{dataset}.{table}"


SPORTS = lambda: t(PROCESSED, "sports")              # noqa: E731
GARMIN_DAILY = lambda: t(PROCESSED, "garmin_daily")  # noqa: E731
SLEEP = lambda: t(PROCESSED, "sleep")                # noqa: E731
EPOCH = {"hr": "garmin_epoch_hr", "hrv": "garmin_epoch_hrv", "bb": "garmin_epoch_body_battery"}


def client() -> bigquery.Client:
    if not PROJECT:
        raise SystemExit("Aseta GCP_PROJECT.")
    return bigquery.Client(project=PROJECT)


def scalar(bq, sql, params=None):
    cfg = bigquery.QueryJobConfig(query_parameters=params or [])
    rows = list(bq.query(sql, job_config=cfg).result())
    return rows[0][0] if rows else None


def load(bq, table: str, rows: List[dict], truncate=False):
    if not rows:
        return
    cfg = bigquery.LoadJobConfig(schema=bq.get_table(table).schema,
                                 write_disposition="WRITE_TRUNCATE" if truncate else "WRITE_APPEND")
    bq.load_table_from_json(rows, table, job_config=cfg).result()


def merge_by_date(bq, table: str, rows: List[dict]):
    """Päivärivit: päivitä olemassa oleva tai lisää uusi (avain calendar_date)."""
    if not rows:
        return
    tmp = f"{table}__tmp_{uuid.uuid4().hex[:10]}"
    try:
        schema = bq.get_table(table).schema
        bq.load_table_from_json(rows, tmp, job_config=bigquery.LoadJobConfig(
            schema=schema, write_disposition="WRITE_TRUNCATE")).result()
        cols = [f.name for f in schema]
        upd = ", ".join(f"T.`{c}` = S.`{c}`" for c in cols if c != "calendar_date")
        ins = ", ".join(f"`{c}`" for c in cols)
        vals = ", ".join(f"S.`{c}`" for c in cols)
        bq.query(f"""MERGE `{table}` T USING `{tmp}` S ON T.calendar_date = S.calendar_date
                     WHEN MATCHED THEN UPDATE SET {upd}
                     WHEN NOT MATCHED THEN INSERT ({ins}) VALUES ({vals})""").result()
    finally:
        bq.delete_table(tmp, not_found_ok=True)


def replace_days(bq, table: str, days: Iterable[date], rows: List[dict]):
    """Sekuntitason taulu: poista käsitellyt päivät ja lisää uudet rivit (idempotentti)."""
    days = sorted({d.isoformat() for d in days})
    if not days:
        return
    bq.query(f"DELETE FROM `{table}` WHERE calendar_date IN UNNEST(@d)",
             job_config=bigquery.QueryJobConfig(query_parameters=[
                 bigquery.ArrayQueryParameter("d", "DATE", days)])).result()
    load(bq, table, rows)


def insert_new_activities(bq, rows: List[dict]):
    """Harjoitukset: lisää vain ne, joita ei vielä ole (avain garmin_activity_id) → ei tuplia rinnakkaisajoissakaan."""
    if not rows:
        return
    table = SPORTS()
    tmp = f"{table}__tmp_{uuid.uuid4().hex[:10]}"
    try:
        bq.load_table_from_json(rows, tmp, job_config=bigquery.LoadJobConfig(
            schema=bq.get_table(table).schema, write_disposition="WRITE_TRUNCATE")).result()
        bq.query(f"""MERGE `{table}` T USING `{tmp}` S ON T.garmin_activity_id = S.garmin_activity_id
                     WHEN NOT MATCHED THEN INSERT ROW""").result()
    finally:
        bq.delete_table(tmp, not_found_ok=True)


def existing_activity_ids(bq) -> set:
    return {r[0] for r in bq.query(
        f"SELECT garmin_activity_id FROM `{SPORTS()}` WHERE garmin_activity_id IS NOT NULL").result()}


# ---------------------------------------------------------------- TSS (sama laskenta kuin alkuperäisessä)
# Kynnysarvot raw.zone_thresholds_history-taulusta harjoituksen päivän mukaan. Jos kynnysarvoa ei ole,
# TSS jää tyhjäksi (ei oleteta kenenkään toisen arvoja).

def _thresholds_cte(col):
    return f"""thresholds AS (
  SELECT effective_from,
    COALESCE(LEAD(effective_from) OVER (ORDER BY effective_from), DATE '9999-12-31') AS effective_to, {col}
  FROM `{t(RAW, 'zone_thresholds_history')}`)"""


def ngp_sql():
    return f"""
CREATE OR REPLACE TABLE `{t(PROCESSED, 'run_ngp_tss')}` CLUSTER BY garmin_activity_id AS
WITH {_thresholds_cte('run_lt_pace_sec')},
tp AS (
  SELECT sp.garmin_activity_id, DATE(TIMESTAMP_TRUNC(sp.activity_id, DAY), 'Europe/Helsinki') AS activity_date, sp.moving_duration_s,
    t.time AS ts, CAST(t.altitude_meters AS FLOAT64) AS alt, CAST(t.speed AS FLOAT64) AS s_ms
  FROM `{SPORTS()}` sp, UNNEST(sp.laps) lap, UNNEST(lap.trackpoints) t
  WHERE sp.sport IN ('running', 'trail_running', 'treadmill_running')
    AND t.speed IS NOT NULL AND t.altitude_meters IS NOT NULL),
with_dt AS (
  SELECT *, TIMESTAMP_DIFF(ts, LAG(ts) OVER (PARTITION BY garmin_activity_id ORDER BY ts), SECOND) AS dt_s FROM tp),
with_dist AS (
  SELECT *, SUM(s_ms * COALESCE(dt_s, 0)) OVER (PARTITION BY garmin_activity_id ORDER BY ts) AS cum_dist
  FROM with_dt WHERE dt_s IS NULL OR dt_s BETWEEN 0 AND 5),
seq AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY garmin_activity_id ORDER BY ts) AS n FROM with_dist),
grade_calc AS (
  SELECT garmin_activity_id, activity_date, moving_duration_s, ts, s_ms,
    alt - LAG(alt, 10) OVER (PARTITION BY garmin_activity_id ORDER BY n) AS d_alt,
    cum_dist - LAG(cum_dist, 10) OVER (PARTITION BY garmin_activity_id ORDER BY n) AS d_dist
  FROM seq),
gap AS (SELECT *, SAFE_DIVIDE(d_alt, d_dist) AS grade FROM grade_calc WHERE d_dist > 5),
gs AS (
  SELECT garmin_activity_id, activity_date, moving_duration_s,
    s_ms / GREATEST(0.5, 1 + 0.033 * (grade * 100) + 0.0033 * (grade * 100) * (grade * 100)) AS gap_speed
  FROM gap WHERE ABS(grade) < 0.3 AND s_ms > 1.0),
agg AS (
  SELECT garmin_activity_id, activity_date, ANY_VALUE(moving_duration_s) AS moving_duration_s,
    COUNT(*) AS n_points, POWER(AVG(POWER(gap_speed, 4)), 0.25) AS ngp_speed_ms
  FROM gs GROUP BY garmin_activity_id, activity_date HAVING COUNT(*) > 30)
SELECT a.garmin_activity_id, a.activity_date, a.moving_duration_s, a.n_points,
  ROUND(a.ngp_speed_ms, 3) AS ngp_speed_ms, ROUND(1000.0 / (a.ngp_speed_ms * 60), 2) AS ngp_min_per_km,
  ROUND((a.moving_duration_s / 3600.0) * POWER(SAFE_DIVIDE(a.ngp_speed_ms, SAFE_DIVIDE(1000.0, t.run_lt_pace_sec)), 2) * 100, 1) AS rtss_ngp,
  CURRENT_TIMESTAMP() AS computed_at
FROM agg a LEFT JOIN thresholds t ON a.activity_date >= t.effective_from AND a.activity_date < t.effective_to
"""


def np_sql():
    return f"""
CREATE OR REPLACE TABLE `{t(PROCESSED, 'bike_np_tss')}` CLUSTER BY garmin_activity_id AS
WITH {_thresholds_cte('bike_ftp')},
tp AS (
  SELECT sp.garmin_activity_id, DATE(TIMESTAMP_TRUNC(sp.activity_id, DAY), 'Europe/Helsinki') AS activity_date, sp.moving_duration_s,
    UNIX_SECONDS(t.time) AS ts_sec, CAST(t.watts AS FLOAT64) AS watts
  FROM `{SPORTS()}` sp, UNNEST(sp.laps) lap, UNNEST(lap.trackpoints) t
  WHERE sp.sport IN ('cycling','road_biking','indoor_cycling','gravel_cycling','mountain_biking','virtual_ride','commuting')
    AND t.watts IS NOT NULL AND t.watts >= 0),
rolling AS (
  SELECT *, AVG(watts) OVER (PARTITION BY garmin_activity_id ORDER BY ts_sec
    RANGE BETWEEN 29 PRECEDING AND CURRENT ROW) AS rolling_30s FROM tp),
agg AS (
  SELECT garmin_activity_id, activity_date, ANY_VALUE(moving_duration_s) AS moving_duration_s, COUNT(*) AS n_points,
    POWER(AVG(POWER(rolling_30s, 4)), 0.25) AS np_watts, AVG(watts) AS avg_watts
  FROM rolling WHERE rolling_30s > 0 GROUP BY garmin_activity_id, activity_date HAVING COUNT(*) > 30)
SELECT a.garmin_activity_id, a.activity_date, a.moving_duration_s, a.n_points,
  ROUND(a.avg_watts, 0) AS avg_watts, ROUND(a.np_watts, 0) AS np_watts,
  ROUND((a.moving_duration_s / 3600.0) * POWER(SAFE_DIVIDE(a.np_watts, CAST(t.bike_ftp AS FLOAT64)), 2) * 100, 1) AS tss_np,
  CURRENT_TIMESTAMP() AS computed_at
FROM agg a LEFT JOIN thresholds t ON a.activity_date >= t.effective_from AND a.activity_date < t.effective_to
"""


# ---------------------------------------------------------------- lisädata (20.12.2026)
EXTRAS = lambda: t(PROCESSED, "garmin_daily_extras")   # noqa: E731
WEIGHT = lambda: t(PROCESSED, "garmin_weight")         # noqa: E731
API_JSON = lambda: t(RAW, "garmin_api_json")           # noqa: E731


def merge_fill_by_date(bq, table: str, rows: List[dict]):
    """Kuten merge_by_date, mutta tyhjä uusi arvo ei pyyhi vanhaa (eri lähteistä tulevat sarakkeet samalle riville)."""
    if not rows:
        return
    tmp = f"{table}__tmp_{uuid.uuid4().hex[:10]}"
    try:
        schema = bq.get_table(table).schema
        bq.load_table_from_json(rows, tmp, job_config=bigquery.LoadJobConfig(
            schema=schema, write_disposition="WRITE_TRUNCATE")).result()
        cols = [f.name for f in schema]
        upd = ", ".join(f"T.`{c}` = COALESCE(S.`{c}`, T.`{c}`)" for c in cols if c != "calendar_date")
        ins = ", ".join(f"`{c}`" for c in cols)
        vals = ", ".join(f"S.`{c}`" for c in cols)
        bq.query(f"""MERGE `{table}` T USING `{tmp}` S ON T.calendar_date = S.calendar_date
                     WHEN MATCHED THEN UPDATE SET {upd}
                     WHEN NOT MATCHED THEN INSERT ({ins}) VALUES ({vals})""").result()
    finally:
        bq.delete_table(tmp, not_found_ok=True)


def replace_json(bq, rows: List[dict]):
    """Raakavastaukset: uusi vastaus korvaa saman rajapinnan rivit, jotka ovat kokonaan sen aikavälin sisällä
    (sama päivä tai historiaerä, joka kattaa aiemmat päiväkohtaiset rivit) → ei päällekkäisiä rivejä."""
    if not rows:
        return
    keys = sorted({f"{r['endpoint']}|{r['start_date']}|{r['end_date']}" for r in rows})
    bq.query(f"""DELETE FROM `{API_JSON()}` T WHERE EXISTS (
                   SELECT 1 FROM UNNEST(@k) k
                   WHERE T.endpoint = SPLIT(k, '|')[OFFSET(0)]
                     AND T.start_date >= DATE(SPLIT(k, '|')[OFFSET(1)])
                     AND T.end_date <= DATE(SPLIT(k, '|')[OFFSET(2)]))""",
             job_config=bigquery.QueryJobConfig(query_parameters=[
                 bigquery.ArrayQueryParameter("k", "STRING", keys)])).result()
    load(bq, API_JSON(), rows)
