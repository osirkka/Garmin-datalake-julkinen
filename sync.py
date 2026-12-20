#!/usr/bin/env python3
"""Garmin → BigQuery -synkka virallisella Personal API -avaimella.

Joka ajolla:
  1. Tuoreet päivät (viimeisin tallennettu − 2 pv … tänään) + aiemmin epäonnistuneet päivät:
     päivädata, uni, HRV, syke, Body Battery, harjoitukset.
  2. Historiaa taaksepäin yksi erä (HISTORY_DAYS_PER_RUN, oletus 60 pv), kunnes HISTORY_START saavutetaan.
     Missä mennään, on tallessa taulussa raw.sync_state.
  3. Lisädata (20.12.2026): VO2max, kerrokset, rasitusminuutit, paino, nesteytys, ruokakirjaukset, kuntoikä,
     sykealueet ym. → garmin_daily_extras, garmin_weight ja raakana raw.garmin_api_json. Historia omalla
     kursorillaan (extras_cursor), koska aiemmin haetut päivät eivät sisältäneet näitä.
  4. Jos uusia juoksuja tai pyöräilyjä tuli, TSS-taulut lasketaan uudelleen.
Kaksi yhtäaikaista ajoa ei sotke toisiaan: lukko sync_state-taulussa + harjoitukset lisätään vain kerran.

Asetukset (ympäristömuuttujat):
  GCP_PROJECT              Google Cloud -projekti (pakollinen)
  GARMIN_API_KEY_SECRET    Secret Managerin salaisuus, jossa avain (pilvessä), tai
  GARMIN_API_KEY_FILE      tiedosto, jossa avain (kotikone)
  HISTORY_START            vanhin haettava päivä (oletus 2 vuotta taaksepäin)
  HISTORY_DAYS_PER_RUN     historiaa per ajo (oletus 60; 0 = ei historiaa)
  RAW_DATASET / PROCESSED_DATASET   datasettien nimet (oletus raw / processed; testiajoa varten)

Käyttö:  python3 sync.py [--dry-run] [--day YYYY-MM-DD]
"""
import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

import transform as T
from garmin_api import GarminClient, GarminError, load_api_key

RUN_SPORTS = {"running", "trail_running", "treadmill_running"}
BIKE_SPORTS = {"cycling", "road_biking", "indoor_cycling", "gravel_cycling", "mountain_biking", "virtual_ride",
               "commuting"}
RECENT_OVERLAP_DAYS = 2          # tuoreita päiviä haetaan aina uudelleen (yön data valmistuu viiveellä)
LOCK_MAX_AGE_H = 2               # tätä vanhempi lukko = kaatunut ajo, ohitetaan
RANGE_CHUNK_DAYS = 28            # aikavälikutsujen enimmäispituus (Garmin ei kerro rajaa; varovainen arvo)
UNAVAILABLE = (401, 403, 405)   # lisädatan rajapinta ei sallittu tällä avaimella (401 = myös uuden kulkuluvan jälkeen)
EXTRAS_MAX_RETRY_RUNS = 3        # näin monta kertaa sama lisädatan historiaerä haetaan uudelleen, sitten eteenpäin


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def daterange(a: date, b: date):
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


def fetch_days(g, days):
    """Päivädata päivä kerrallaan → rivit tauluihin. Epäonnistuneet päivät listaan 'failed' (haetaan uudelleen)."""
    out = {"daily": [], "sleep": [], "hr": [], "hrv": [], "bb": [], "extras": {}, "failed": []}
    for d in days:
        iso = d.isoformat()
        try:
            summary, heart, hrv = g.user_summary(iso), g.heart_rates(iso), g.hrv(iso)
            sleep, bb = g.sleep(iso), g.body_battery(iso)
        except GarminError as e:
            log(f"  {iso}: ✗ {e}")
            if e.status in (401, 403):
                raise
            out["failed"].append(d)
            continue
        row = T.build_garmin_daily_row(d, summary, heart, hrv, bb)
        if T.has_daily_data(row):
            out["daily"].append(row)
            out["extras"][iso] = T.summary_extras(summary)
        sr = T.build_sleep_row(d, sleep)
        if sr:
            out["sleep"].append(sr)
        out["hr"] += T.epoch_hr_rows(d, heart)
        out["hrv"] += T.epoch_hrv_rows(d, hrv)
        out["bb"] += T.epoch_bb_rows(d, bb)
    return out


def chunks(a: date, b: date, n=RANGE_CHUNK_DAYS):
    while a <= b:
        e = min(b, a + timedelta(days=n - 1))
        yield a, e
        a = e + timedelta(days=1)


def fetch_extras(g, start: date, end: date, recent: bool):
    """Lisädata aikaväliltä. Jokainen vastaus talteen raakana; tunnetut kentät tauluihin.
    Lisädata ei saa haitata perussynkkaa: kutsuissa ei uusintoja, ja rajapinta ohitetaan loppuajon ajaksi, jos avain
    ei sitä salli (UNAVAILABLE, ei virhe) tai se antaa virheen (complete=False → historiaerä haetaan uudelleen).
    recent=True: aikavälirajapinnat päivä kerrallaan (raakarivit eivät mene päällekkäin seuraavan ajon kanssa) sekä
    kuntoikä, SpO2-sopeutuminen ja sykealueet. Historiassa aikavälit RANGE_CHUNK_DAYS kerrallaan."""
    out = {"json": [], "extras": [], "weight": [], "weight_days": set(), "complete": True}
    skip = set()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
    summaries, vo2 = {}, {}

    def call(name, fn, a: date, b: date):
        """→ vastaus tai None (ei dataa / ohitettu)."""
        if name in skip:
            return None
        try:
            v = fn()
        except GarminError as e:
            skip.add(name)
            if e.status in UNAVAILABLE:
                log(f"  {name}: ei käytettävissä tällä avaimella (HTTP {e.status}) – ohitetaan")
            else:
                out["complete"] = False
                log(f"  {name} {a}: ✗ {e} – ohitetaan tämän ajon ajan")
            return None
        if v not in (None, [], {}):
            out["json"].append({"endpoint": name, "start_date": a.isoformat(), "end_date": b.isoformat(),
                                "body": json.dumps(v, ensure_ascii=False), "fetched_at": now})
        return v

    def parse(name, fn, v):
        try:
            return fn(v)
        except Exception as e:   # odottamaton rakenne: raakavastaus on silti tallessa
            log(f"  ⚠ {name}: purku epäonnistui ({type(e).__name__}: {e})")
            return None

    windows = [(d, d) for d in daterange(start, end)] if recent else list(chunks(start, end))
    for a, b in windows:
        s, e = a.isoformat(), b.isoformat()
        summaries.update(parse("daily_summaries", T.extras_from_summaries,
                               call("daily_summaries", lambda: g.daily_summaries(s, e), a, b)) or {})
        vo2.update(parse("vo2max", T.vo2max_by_day, call("vo2max", lambda: g.vo2max(s, e), a, b)) or {})
        v = call("weight", lambda: g.weight(s, e), a, b)
        w = parse("weight", T.weight_rows, v) if v is not None else None
        if w is not None:    # vain onnistunut vastaus korvaa välin punnitukset (tyhjä/404 ei pyyhi)
            out["weight"] += w
            out["weight_days"] |= set(daterange(a, b))
        call("hydration", lambda: g.hydration(s, e), a, b)
        call("wellness_activities", lambda: g.wellness_activities(s, e), a, b)
    got_lifestyle = False
    for d in daterange(start, end):
        iso = d.isoformat()
        call("food_logs", lambda: g.food_logs(iso), d, d)
        if call("lifestyle_log", lambda: g.lifestyle_log(iso), d, d) in (None, [], {}):
            skip.add("lifestyle_log")   # kokeilu: tyhjä/404 → ei kysytä joka päivältä
        else:
            got_lifestyle = True
        if recent:
            call("spo2_acclimation", lambda: g.spo2_acclimation(iso), d, d)
    if recent:
        log("  lifestyle_log: " + ("vastaus saatiin ✓ (elämäntapakirjaukset tallentuvat raakana)" if got_lifestyle
                                   else "ei dataa (ei sallittu, tyhjä vastaus tai 404)"))
        call("fitness_age", lambda: g.fitness_age(end.isoformat()), end, end)
        call("heart_rate_zones", g.heart_rate_zones, end, end)
    out["extras"] = T.merge_extras(summaries, vo2)
    return out


def store_extras(store, data) -> bool:
    """Lisädatan tallennus; virhe ei kaada ajoa (perusdata on jo tallessa)."""
    try:
        store.extras(data)
        return True
    except Exception as e:
        log(f"  ⚠ lisädatan tallennus epäonnistui: {type(e).__name__}: {e}")
        return False


def activity_date(a):
    s = str(a.get("startTimeLocal") or a.get("startTimeGMT") or "")[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def fetch_activities(g, start: date, end: date, known: set, flush, batch=5):
    """Harjoitukset aikaväliltä → sports-rivit FIT-tiedoston kanssa. Tallennetaan erissä (flush), ettei muisti lopu.
    Tilapäinen virhe FIT-haussa → harjoitus jätetään tähän ajoon tallentamatta (tulee seuraavalla kerralla)."""
    found, page = [], 0
    while True:
        res = g.activities(start=page * 50, limit=50, start_date=start.isoformat(), end_date=end.isoformat())
        if not res:
            break
        for a in res:
            ad = activity_date(a)
            if a.get("activityId") not in known and ad is not None and start <= ad <= end:
                found.append(a)
        if len(res) < 50:
            break
        page += 1
    rows, kinds, skipped = [], set(), 0
    for a in sorted(found, key=lambda x: str(x.get("startTimeGMT"))):
        aid, sport = a.get("activityId"), T.sport_of(a)
        laps = []
        try:
            blob = g.activity_fit(aid)
            if blob:
                fit_laps, recs = T.read_fit(blob)
                laps = T.build_laps(fit_laps, recs, sport)
        except GarminError as e:
            if e.status != 404:
                log(f"  harjoitus {aid}: FIT-haku epäonnistui ({e}) – yritetään seuraavalla ajolla")
                skipped += 1
                continue
            log(f"  harjoitus {aid}: ei FIT-tiedostoa – tallennetaan ilman sekuntidataa")
        except Exception as e:   # vioittunut tiedosto ei saa kaataa ajoa; tallennetaan yhteenveto
            log(f"  harjoitus {aid}: FIT-luku epäonnistui ({type(e).__name__}: {e})")
        n_tp = sum(len(lp["trackpoints"]) for lp in laps)
        log(f"  {activity_date(a)} {str(sport):<20} {len(laps)} kierrosta, {n_tp} sekuntiriviä")
        rows.append(T.activity_row(a, laps))
        kinds.add(sport)
        known.add(aid)
        if len(rows) >= batch:
            flush(rows)
            rows = []
    if rows:
        flush(rows)
    return kinds, skipped


class Store:
    def __init__(self, bq, dry_run):
        self.bq, self.dry = bq, dry_run
        import bq_store as S
        self.S = S

    def days(self, data):
        S = self.S
        if self.dry:
            log(f"[dry-run] päiviä {len(data['daily'])}, unia {len(data['sleep'])}, syke {len(data['hr'])}, "
                f"HRV {len(data['hrv'])}, BB {len(data['bb'])} – ei tallenneta")
            return
        S.merge_by_date(self.bq, S.GARMIN_DAILY(), data["daily"])
        S.merge_by_date(self.bq, S.SLEEP(), data["sleep"])
        S.merge_fill_by_date(self.bq, S.EXTRAS(), T.merge_extras(data.get("extras") or {}))
        for key in ("hr", "hrv", "bb"):
            rows = data[key]
            days = {date.fromisoformat(r["calendar_date"]) for r in rows}
            S.replace_days(self.bq, S.t(S.RAW, S.EPOCH[key]), days, rows)

    def extras(self, data):
        S = self.S
        if self.dry:
            log(f"[dry-run] lisädata: {len(data['json'])} vastausta, {len(data['extras'])} päivää lisämittareita, "
                f"{len(data['weight'])} punnitusta – ei tallenneta")
            return
        S.replace_json(self.bq, data["json"])
        S.merge_fill_by_date(self.bq, S.EXTRAS(), data["extras"])
        S.replace_days(self.bq, S.WEIGHT(), data["weight_days"], data["weight"])

    def activities(self, rows):
        if self.dry:
            log(f"[dry-run] {len(rows)} harjoitusta – ei tallenneta")
            return
        self.S.insert_new_activities(self.bq, rows)

    def tss(self, kinds):
        if self.dry:
            return
        for sports, sql, name in ((RUN_SPORTS, self.S.ngp_sql, "juoksun TSS (NGP)"),
                                  (BIKE_SPORTS, self.S.np_sql, "pyöräilyn TSS (NP)")):
            if kinds & sports:
                try:
                    self.bq.query(sql()).result()
                    log(f"  {name} päivitetty")
                except Exception as e:   # TSS-virhe ei saa pysäyttää datan keruuta
                    log(f"  ⚠ {name} epäonnistui: {e}")


def get_state(bq, key):
    import bq_store as S
    from google.cloud import bigquery
    r = list(bq.query(f"SELECT value, updated_at FROM `{S.t(S.RAW, 'sync_state')}` WHERE key = @k "
                      "ORDER BY updated_at DESC LIMIT 1", job_config=bigquery.QueryJobConfig(
                          query_parameters=[bigquery.ScalarQueryParameter("k", "STRING", key)])).result())
    return (r[0][0], r[0][1]) if r else (None, None)


def set_state(bq, key, value):
    import bq_store as S
    S.load(bq, S.t(S.RAW, "sync_state"),
           [{"key": key, "value": value, "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")}])


def run(args, bq, g, store: Store):
    import bq_store as S
    today = date.today()
    retry_s, _ = get_state(bq, "retry_days")
    retry = sorted({date.fromisoformat(x) for x in (retry_s or "").split(",") if x})
    if args.day:
        recent = [date.fromisoformat(args.day)]
    else:
        last = S.scalar(bq, f"SELECT MAX(calendar_date) FROM `{S.GARMIN_DAILY()}`")
        first = (min(last, today) if last else today) - timedelta(days=RECENT_OVERLAP_DAYS)
        recent = list(daterange(first, today))
    days = sorted(set(recent) | set(retry))
    log(f"Tuoreet päivät {recent[0]} … {recent[-1]}" + (f" + {len(retry)} uusintaa" if retry else ""))
    known = S.existing_activity_ids(bq)
    data = fetch_days(g, days)
    store.days(data)
    failed = set(data["failed"])
    kinds, skipped = fetch_activities(g, recent[0] - timedelta(days=1), recent[-1], known, store.activities)

    per_run = int(os.environ.get("HISTORY_DAYS_PER_RUN", "60"))
    hist_start = date.fromisoformat(os.environ.get("HISTORY_START", (today - timedelta(days=730)).isoformat()))
    if not args.day and per_run > 0:
        cursor_s, _ = get_state(bq, "history_cursor")
        cursor = date.fromisoformat(cursor_s) if cursor_s else recent[0]
        if cursor > hist_start:
            w_start = max(hist_start, cursor - timedelta(days=per_run))
            w_end = cursor - timedelta(days=1)
            log(f"Historia {w_start} … {w_end} (tavoite {hist_start})")
            hdata = fetch_days(g, list(daterange(w_start, w_end)))
            store.days(hdata)
            failed |= set(hdata["failed"])
            hk, hs = fetch_activities(g, w_start, w_end, known, store.activities)
            kinds |= hk
            if hs:   # osa harjoituksista jäi hakematta → erä uudelleen seuraavalla ajolla
                log(f"  {hs} harjoitusta jäi hakematta – historiaerä haetaan uudelleen")
            elif not args.dry_run:
                set_state(bq, "history_cursor", w_start.isoformat())
        else:
            log(f"Historia valmis ({hist_start} asti)")

    store.tss(kinds)
    if not args.dry_run and not args.day:
        set_state(bq, "retry_days", ",".join(sorted(d.isoformat() for d in failed)))
        if failed:
            log(f"  {len(failed)} päivää epäonnistui – haetaan seuraavalla ajolla")

    # Lisädata vasta perussynkan ja TSS:n jälkeen (ei voi viivästyttää niitä)
    log("Lisädata (VO2max, kerrokset, paino ym.)")
    store_extras(store, fetch_extras(g, recent[0], recent[-1], recent=True))
    if not args.day and per_run > 0:
        # historia omalla kursorillaan (päivät, jotka haettiin ennen lisädatan käyttöönottoa 20.12.2026)
        ec_s, _ = get_state(bq, "extras_cursor")
        ec = date.fromisoformat(ec_s) if ec_s else recent[0]
        if ec > hist_start:
            e_start, e_end = max(hist_start, ec - timedelta(days=per_run)), ec - timedelta(days=1)
            log(f"Lisädatan historia {e_start} … {e_end}")
            edata = fetch_extras(g, e_start, e_end, recent=False)
            ok = store_extras(store, edata) and edata["complete"]
            tries_s, _ = get_state(bq, "extras_retry")
            tries = int(tries_s or 0) + 1
            if not args.dry_run:
                if ok or tries >= EXTRAS_MAX_RETRY_RUNS:
                    if not ok:
                        log(f"  erä epäonnistui {tries} kertaa – siirrytään eteenpäin (raakavastaukset osittain)")
                    set_state(bq, "extras_cursor", e_start.isoformat())
                    set_state(bq, "extras_retry", "0")
                else:
                    set_state(bq, "extras_retry", str(tries))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="hae mutta älä tallenna")
    ap.add_argument("--day", help="hae vain tämä päivä (YYYY-MM-DD), ei historiaa")
    args = ap.parse_args()

    import bq_store as S
    bq = S.client()
    # Suoja: älä kirjoita tauluun, jota jokin muu synkka (esim. epävirallinen kirjasto) jo täyttää → tuplat
    other = S.scalar(bq, f"SELECT COUNTIF(NOT STARTS_WITH(IFNULL(source_file, ''), 'garmin_personal_api/')) "
                         f"FROM `{S.SPORTS()}`")
    if other and os.environ.get("ALLOW_MIXED") != "1":
        raise SystemExit(f"{S.SPORTS()} sisältää {other} muun synkan riviä – valitse eri datasetit "
                         "(RAW_DATASET / PROCESSED_DATASET) tai aseta ALLOW_MIXED=1.")
    if not args.dry_run:
        lock, at = get_state(bq, "lock")
        if lock == "running" and at and datetime.now(timezone.utc) - at < timedelta(hours=LOCK_MAX_AGE_H):
            log("Toinen synkka on käynnissä – lopetetaan.")
            return
        set_state(bq, "lock", "running")
    t0 = time.time()
    g = GarminClient(load_api_key())
    try:
        run(args, bq, g, Store(bq, args.dry_run))
    finally:
        if not args.dry_run:
            set_state(bq, "lock", "idle")
    log(f"Valmis: {g.calls} Garmin-kutsua, {round(time.time() - t0)} s")


if __name__ == "__main__":
    try:
        main()
    except GarminError as e:
        print(f"VIRHE: {e}", file=sys.stderr)
        sys.exit(2)
