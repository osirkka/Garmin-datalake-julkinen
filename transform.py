"""Garminin vastaukset → BigQuery-rivit. Ei verkko- eikä tietokantakutsuja (testattava sellaisenaan).

Taulurakenne on sama kuin alkuperäisessä tietovarastossa (sql/*.sql), jotta samat näkymät ja sovellus toimivat.
"""
import io
import zipfile
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple


def safe_int(v):
    try:
        return int(round(float(v))) if v is not None else None
    except (TypeError, ValueError):
        return None


def safe_float(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def fmt_ts(s) -> Optional[str]:
    """Garminin aikaleima (ms, '2026-04-26T09:03:03.0' tai datetime) → 'YYYY-MM-DD HH:MM:SS' (UTC)."""
    if s is None:
        return None
    if isinstance(s, datetime):
        if s.tzinfo is not None:
            s = s.astimezone(timezone.utc).replace(tzinfo=None)
        return s.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(s, (int, float)):
        return datetime.fromtimestamp(s / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    s = str(s).strip()
    if s.isdigit():                                  # millisekunnit merkkijonona
        return fmt_ts(int(s))
    s = s.replace("T", " ").replace("Z", "")
    return s.split(".")[0] or None


# ---------------------------------------------------------------- päivädata

def build_garmin_daily_row(d: date, summary: dict, heart: dict, hrv: dict, bb_list) -> dict:
    s = summary or {}
    hr = heart or {}
    bb = bb_list[0] if isinstance(bb_list, list) and bb_list else {}
    hs = (hrv or {}).get("hrvSummary") or {}
    base = hs.get("baseline") or {}
    vals = [r["bb_level"] for r in epoch_bb_rows(d, [bb])] if bb else []
    return {
        "calendar_date":          d.isoformat(),
        "total_steps":            safe_int(s.get("totalSteps")),
        "total_distance_m":       safe_int(s.get("totalDistanceMeters")),
        "total_kcal":             safe_float(s.get("totalKilocalories")),
        "active_kcal":            safe_float(s.get("activeKilocalories")),
        "bmr_kcal":               safe_float(s.get("bmrKilocalories")),
        "resting_hr":             safe_int(hr.get("restingHeartRate") or s.get("restingHeartRate")),
        "min_hr":                 safe_int(s.get("minHeartRate") or hr.get("minHeartRate")),
        "max_hr":                 safe_int(s.get("maxHeartRate") or hr.get("maxHeartRate")),
        "avg_stress":             safe_int(s.get("averageStressLevel")),
        "max_stress":             safe_int(s.get("maxStressLevel")),
        "stress_rest_seconds":    safe_int(s.get("restStressDuration")),
        "stress_low_seconds":     safe_int(s.get("lowStressDuration")),
        "stress_medium_seconds":  safe_int(s.get("mediumStressDuration")),
        "stress_high_seconds":    safe_int(s.get("highStressDuration")),
        "body_battery_charged":   safe_int(bb.get("charged") or s.get("bodyBatteryChargedValue")),
        "body_battery_drained":   safe_int(bb.get("drained") or s.get("bodyBatteryDrainedValue")),
        "body_battery_highest":   safe_int(s.get("bodyBatteryHighestValue") or (max(vals) if vals else None)),
        "body_battery_lowest":    safe_int(s.get("bodyBatteryLowestValue") or (min(vals) if vals else None)),
        "spo2_avg":               safe_float(s.get("averageSpo2")),
        "spo2_lowest":            safe_int(s.get("lowestSpo2")),
        "avg_waking_respiration": safe_float(s.get("avgWakingRespirationValue")),
        "highly_active_seconds":  safe_int(s.get("highlyActiveSeconds")),
        "active_seconds":         safe_int(s.get("activeSeconds")),
        "hrv":                    safe_float(hs.get("lastNightAvg")),
        "hrv_baseline_upper":     safe_float(base.get("balancedUpper")),
        "hrv_baseline_lower":     safe_float(base.get("balancedLow")),
        "hrv_status":             hs.get("status"),
        "skin_temp_c":            None,
    }


def has_daily_data(row: dict) -> bool:
    """Onko päivällä mitään dataa (kello ei ollut käytössä → ei tallenneta tyhjää riviä)."""
    return any(row.get(k) is not None for k in ("total_steps", "resting_hr", "hrv", "body_battery_highest"))


def build_sleep_row(d: date, dto: dict) -> Optional[dict]:
    """Virallisen API:n dailySleep palauttaa DailySleepDTO:n suoraan."""
    if not isinstance(dto, dict) or not dto.get("sleepTimeSeconds"):
        return None
    scores = dto.get("sleepScores") or {}

    def score(key):
        return safe_int((scores.get(key) or {}).get("value"))

    return {
        "calendar_date":             d.isoformat(),
        "sleep_start_gmt":           fmt_ts(dto.get("sleepStartTimestampGMT")),
        "sleep_end_gmt":             fmt_ts(dto.get("sleepEndTimestampGMT")),
        "confirmation_type":         dto.get("sleepWindowConfirmationType"),
        "total_sleep_seconds":       safe_int(dto.get("sleepTimeSeconds")),
        "deep_sleep_seconds":        safe_int(dto.get("deepSleepSeconds")),
        "light_sleep_seconds":       safe_int(dto.get("lightSleepSeconds")),
        "rem_sleep_seconds":         safe_int(dto.get("remSleepSeconds")),
        "awake_seconds":             safe_int(dto.get("awakeSleepSeconds")),
        "unmeasurable_seconds":      safe_int(dto.get("unmeasurableSleepSeconds")),
        "avg_respiration":           safe_float(dto.get("averageRespirationValue")),
        "lowest_respiration":        safe_float(dto.get("lowestRespirationValue")),
        "highest_respiration":       safe_float(dto.get("highestRespirationValue")),
        "avg_spo2":                  safe_float(dto.get("averageSpO2Value")),
        "lowest_spo2":               safe_int(dto.get("lowestSpO2Value")),
        "avg_hr_sleep":              safe_float(dto.get("avgHeartRate")),
        "avg_sleep_stress":          safe_float(dto.get("avgSleepStress")),
        "sleep_score_overall":       score("overall"),
        "sleep_score_quality":       score("totalDuration"),
        "sleep_score_duration":      score("totalDuration"),
        "sleep_score_recovery":      score("recovery"),
        "sleep_score_deep":          score("deepPercentage"),
        "sleep_score_rem":           score("remPercentage"),
        "sleep_score_light":         score("lightPercentage"),
        "sleep_score_awakenings":    score("awakeCount"),
        "sleep_score_awake_time":    score("awakeTime"),
        "sleep_score_restfulness":   score("restfulness"),
        "sleep_score_interruptions": score("interruptions"),
        "sleep_feedback":            dto.get("sleepScoreFeedback"),
        "sleep_insight":             dto.get("sleepScoreInsight"),
        "awake_count":               safe_int(dto.get("awakeCount")),
        "restless_moment_count":     safe_int(dto.get("restlessMomentsCount")),
        "breathing_disruption":      dto.get("breathingDisruptionSeverity"),
        "skin_temp_deviation_c":     None,   # ei virallisessa API:ssa
        "skin_temp_calibration_days": None,
    }


def _index(descriptors, key_field, index_field, wanted, default):
    """Sarakkeen paikka Garminin kuvauslistasta (esim. heartRateValueDescriptors), muuten oletus."""
    for dsc in descriptors or []:
        if isinstance(dsc, dict) and str(dsc.get(key_field, "")).lower() == wanted:
            i = dsc.get(index_field)
            if isinstance(i, int):
                return i
    return default


def _pairs(values, d: date, col: str, ti: int, vi: int):
    rows = []
    for v in values or []:
        if not isinstance(v, list) or len(v) <= max(ti, vi):
            continue
        ts, val = v[ti], safe_int(v[vi]) if not isinstance(v[vi], str) else None
        if isinstance(ts, (int, float)) and val is not None:
            rows.append({"calendar_date": d.isoformat(), "reading_time": fmt_ts(ts), col: val})
    return rows


def epoch_hr_rows(d: date, heart: dict) -> List[dict]:
    h = heart or {}
    desc = h.get("heartRateValueDescriptors")
    return _pairs(h.get("heartRateValues"), d, "hr_bpm", _index(desc, "key", "index", "timestamp", 0),
                  _index(desc, "key", "index", "heartrate", 1))


def _bb_value_index(bb: dict):
    desc = bb.get("bodyBatteryValueDescriptorDTOList")
    k, i = "bodyBatteryValueDescriptorKey", "bodyBatteryValueDescriptorIndex"
    return _index(desc, k, i, "timestamp", 0), _index(desc, k, i, "bodybatterylevel", 1)


def epoch_bb_rows(d: date, bb_list) -> List[dict]:
    bb = bb_list[0] if isinstance(bb_list, list) and bb_list else {}
    return _pairs(bb.get("bodyBatteryValuesArray"), d, "bb_level", *_bb_value_index(bb))


def epoch_hrv_rows(d: date, hrv: dict) -> List[dict]:
    rows = []
    for r in (hrv or {}).get("hrvReadings") or []:
        t, v = r.get("readingTimeGMT"), r.get("hrvValue")
        if t is not None and v is not None:
            rows.append({"calendar_date": d.isoformat(), "reading_time": fmt_ts(t), "hrv_value": float(v)})
    return rows


# ---------------------------------------------------------------- harjoitukset

# Garminin activityType.typeKey → sports.sport (sama kuin alkuperäisessä tietovarastossa)
SPORT_MAP = {"strength_training": "training"}
FOOT_SPORTS = {"running", "treadmill_running", "track_running", "indoor_running", "trail_running",
               "walking", "hiking"}
SWIM_SPORTS = {"lap_swimming", "open_water_swimming"}
BIKE_SPORTS = {"cycling", "road_biking", "mountain_biking", "indoor_cycling", "virtual_ride", "gravel_cycling"}
SEMICIRCLE = 180.0 / 2 ** 31


def sport_of(summary: dict) -> Optional[str]:
    tk = (summary.get("activityType") or {}).get("typeKey")
    return SPORT_MAP.get(tk, tk)


def activity_row(summary: dict, laps: List[dict]) -> dict:
    aid = summary.get("activityId")
    hrs = [tp["heart_rate_bpm"] for lp in laps for tp in lp["trackpoints"] if tp["heart_rate_bpm"]]
    return {
        "source_file":               f"garmin_personal_api/activity_{aid}.fit",
        "activity_id":               fmt_ts(summary.get("startTimeGMT")),
        "sport":                     sport_of(summary),
        "garmin_activity_id":        aid,
        "name":                      summary.get("activityName"),
        "location_name":             summary.get("locationName"),
        "sport_subtype":             (summary.get("activityType") or {}).get("typeKey"),
        "start_latitude":            safe_float(summary.get("startLatitude")),
        "start_longitude":           safe_float(summary.get("startLongitude")),
        "elevation_gain_m":          safe_float(summary.get("elevationGain")),
        "elevation_loss_m":          safe_float(summary.get("elevationLoss")),
        "avg_speed_ms":              safe_float(summary.get("averageSpeed")),
        "max_speed_ms":              safe_float(summary.get("maxSpeed")),
        "min_heart_rate_bpm":        safe_int(summary.get("minHR")) or (min(hrs) if hrs else None),
        "avg_power_w":               safe_float(summary.get("avgPower")),
        "max_power_w":               safe_float(summary.get("maxPower")),
        "vo2max":                    safe_float(summary.get("vO2MaxValue")),
        "aerobic_training_effect":   safe_float(summary.get("aerobicTrainingEffect")),
        "anaerobic_training_effect": safe_float(summary.get("anaerobicTrainingEffect")),
        "training_stress_score":     safe_float(summary.get("trainingStressScore")),
        "steps":                     safe_int(summary.get("steps")),
        "moving_duration_s":         safe_float(summary.get("movingDuration")),
        "laps":                      laps,
    }


def read_fit(zip_or_fit: bytes) -> Tuple[List[dict], List[dict]]:
    """Garminin tiedosto (zip tai .fit) → (kierrokset, sekuntirivit). Lukijana Garminin oma FIT SDK."""
    from garmin_fit_sdk import Decoder, Stream
    data = zip_or_fit
    if data[:2] == b"PK":
        zf = zipfile.ZipFile(io.BytesIO(data))
        name = next((n for n in zf.namelist() if n.lower().endswith(".fit")), None)
        if name is None:
            return [], []
        data = zf.read(name)
    msgs, errors = Decoder(Stream.from_byte_array(bytearray(data))).read()
    if errors and not msgs.get("record_mesgs"):
        raise ValueError(f"FIT-tiedosto ei avautunut: {errors[0]}")
    return msgs.get("lap_mesgs", []), msgs.get("record_mesgs", [])


def _first(d: dict, *keys):
    for k in keys:
        if d.get(k) is not None:
            return d[k]
    return None


def trackpoint(r: dict, sport: Optional[str]) -> Optional[dict]:
    ts = r.get("timestamp")
    if ts is None:
        return None
    lat, lon = r.get("position_lat"), r.get("position_long")
    cad = r.get("cadence")
    foot = sport in FOOT_SPORTS
    return {
        "time":              fmt_ts(ts),
        "latitude_degrees":  lat * SEMICIRCLE if isinstance(lat, int) else safe_float(lat),
        "longitude_degrees": lon * SEMICIRCLE if isinstance(lon, int) else safe_float(lon),
        "altitude_meters":   safe_float(_first(r, "enhanced_altitude", "altitude")),
        "distance_meters":   safe_float(r.get("distance")),
        "heart_rate_bpm":    safe_int(r.get("heart_rate")),
        "cadence":           None if foot else safe_int(cad),
        "sensor_state":      None,
        "speed":             safe_float(_first(r, "enhanced_speed", "speed")),
        "run_cadence":       safe_int(cad) if foot else None,      # yhden jalan askelta/min (kuten ennen)
        "watts":             safe_float(r.get("power")),
    }


def build_laps(fit_laps: List[dict], records: List[dict], sport: Optional[str]) -> List[dict]:
    """FIT-kierrokset + sekuntirivit → sports.laps. Sekuntirivit kierrokselle sen aikaikkunan mukaan."""
    tps = [tp for tp in (trackpoint(r, sport) for r in records) if tp]
    fit_laps = sorted((lp for lp in fit_laps if lp.get("start_time") is not None), key=lambda lp: lp["start_time"])
    if not fit_laps and records:                     # ei kierroksia → yksi kierros koko harjoitukselle
        ts = [r["timestamp"] for r in records if r.get("timestamp") is not None]
        if ts:
            fit_laps = [{"start_time": min(ts), "total_elapsed_time": (max(ts) - min(ts)).total_seconds() + 1}]
    out = []
    for i, lp in enumerate(fit_laps):
        start = lp.get("start_time")
        if start is None:
            continue
        elapsed = safe_float(_first(lp, "total_elapsed_time", "total_timer_time")) or 0.0
        nxt = fit_laps[i + 1].get("start_time") if i + 1 < len(fit_laps) else None
        end = nxt if nxt is not None else start + timedelta(seconds=elapsed + 1)   # viimeinen sekunti mukaan
        s_key, e_key = fmt_ts(start), fmt_ts(end)
        last = i + 1 == len(fit_laps)
        if i == 0:                                   # ennen ensimmäistä kierrosta olevat rivit sille
            s_key = min([s_key] + [tp["time"] for tp in tps])
        lap_tps = [tp for tp in tps if s_key <= tp["time"] < e_key or (last and tp["time"] >= e_key)]
        if sport in SWIM_SPORTS:
            cad = safe_int(_first(lp, "avg_swimming_cadence", "avg_cadence"))
        elif sport in FOOT_SPORTS:
            cad = safe_int(_first(lp, "avg_running_cadence", "avg_cadence"))
        elif sport in BIKE_SPORTS:
            cad = safe_int(lp.get("avg_cadence"))
        else:
            cad = None                               # kuten alkuperäisessä
        intensity, trigger = lp.get("intensity"), lp.get("lap_trigger")
        out.append({
            "start_time":             fmt_ts(start),
            "total_time_seconds":     safe_float(_first(lp, "total_timer_time", "total_elapsed_time")),
            "distance_meters":        safe_float(lp.get("total_distance")),
            "maximum_speed":          safe_float(_first(lp, "enhanced_max_speed", "max_speed")),
            "calories":               safe_int(lp.get("total_calories")),
            "average_heart_rate_bpm": safe_int(lp.get("avg_heart_rate")),
            "maximum_heart_rate_bpm": safe_int(lp.get("max_heart_rate")),
            "intensity":              str(intensity).upper() if intensity is not None else None,
            "cadence":                cad,
            "trigger_method":         str(trigger).upper() if trigger is not None else None,
            "trackpoints":            lap_tps,
        })
    return out


# ---------------------------------------------------------------- lisädata (20.12.2026)
# Vastausten rakenne ei ole Garminin dokumentaatiossa → puretaan varovasti (puuttuva kenttä = tyhjä), ja
# kaikki vastaukset tallennetaan lisäksi sellaisenaan tauluun raw.garmin_api_json.

EXTRA_COLS = ("floors_ascended", "floors_descended", "intensity_min_moderate", "intensity_min_vigorous",
              "vo2max_running", "vo2max_cycling")


def _iso_date(v) -> Optional[str]:
    s = str(v or "")[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def _items(resp) -> List[dict]:
    """Lista tai {"data": [...]} / {"items": [...]} → lista dict-alkioita."""
    if isinstance(resp, dict):
        for k in ("data", "items", "dailySummaries"):
            if isinstance(resp.get(k), list):
                resp = resp[k]
                break
        else:
            resp = [resp]
    return [x for x in (resp or []) if isinstance(x, dict)] if isinstance(resp, list) else []


def summary_extras(s: dict) -> dict:
    """Päivän yhteenvedosta kerrokset ja rasitusminuutit (samat kentät kuin alkuperäisessä synkassa)."""
    s = s or {}
    return {"floors_ascended": safe_float(s.get("floorsAscended")),
            "floors_descended": safe_float(s.get("floorsDescended")),
            "intensity_min_moderate": safe_int(s.get("moderateIntensityMinutes")),
            "intensity_min_vigorous": safe_int(s.get("vigorousIntensityMinutes"))}


def extras_from_summaries(resp) -> Dict[str, dict]:
    out = {}
    for it in _items(resp):
        d = _iso_date(it.get("calendarDate") or it.get("summaryDate"))
        if d:
            out[d] = summary_extras(it)
    return out


def vo2max_by_day(resp) -> Dict[str, dict]:
    """maxmet: alkiot {"generic": {calendarDate, vo2MaxPreciseValue}, "cycling": {...}} → päivä: juoksu/pyöräily."""
    out: Dict[str, dict] = {}
    for it in _items(resp):
        for key, col in (("generic", "vo2max_running"), ("cycling", "vo2max_cycling")):
            m = it.get(key)
            if not isinstance(m, dict):
                continue
            d = _iso_date(m.get("calendarDate") or it.get("calendarDate"))
            v = safe_float(m.get("vo2MaxPreciseValue") or m.get("vo2MaxValue"))
            if d and v:
                out.setdefault(d, {})[col] = v
    return out


def merge_extras(*parts: Dict[str, dict]) -> List[dict]:
    """Yhdistä päiväkohtaiset osat yhdeksi riviksi per päivä; tyhjät päivät pois."""
    rows: Dict[str, dict] = {}
    for p in parts:
        for d, vals in (p or {}).items():
            r = rows.setdefault(d, {"calendar_date": d})
            for k, v in vals.items():
                if v is not None:
                    r[k] = v
    return [r for _, r in sorted(rows.items()) if len(r) > 1]


def weight_rows(resp) -> List[dict]:
    """Punnitukset: grammat → kg; aika millisekunteina (UTC)."""
    out = []
    days = resp.get("dailyWeightSummaries") if isinstance(resp, dict) else None
    for day in [x for x in (days or []) if isinstance(x, dict)]:
        metrics = day.get("allWeightMetrics") or ([day["latestWeight"]] if day.get("latestWeight") else [])
        for m in metrics:
            g, ts = safe_float(m.get("weight")), m.get("timestampGMT")
            cal = _iso_date(m.get("calendarDate") or day.get("summaryDate"))
            if not g or not cal:
                continue
            kg = lambda v: round(v / 1000.0, 2) if safe_float(v) else None   # noqa: E731
            at = (datetime.fromtimestamp(ts / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                  if isinstance(ts, (int, float)) else None)
            out.append({"sample_pk": str(m.get("samplePk") or ts or cal), "calendar_date": cal, "measured_at": at,
                        "weight_kg": round(g / 1000.0, 2), "bmi": safe_float(m.get("bmi")),
                        "body_fat_pct": safe_float(m.get("bodyFat")), "body_water_pct": safe_float(m.get("bodyWater")),
                        "bone_mass_kg": kg(m.get("boneMass")), "muscle_mass_kg": kg(m.get("muscleMass")),
                        "source_type": m.get("sourceType")})
    return out
