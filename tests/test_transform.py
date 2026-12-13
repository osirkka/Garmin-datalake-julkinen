import datetime as dt
import io
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import transform as T  # noqa: E402

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 12, 15, 36, 0, tzinfo=UTC)
D = dt.date(2026, 12, 12)


def make_fit(n=20, lap_split=10, sport_power=True):
    from garmin_fit_sdk import Encoder, Profile
    MN = Profile["mesg_num"]
    e = Encoder()
    e.on_mesg(MN["FILE_ID"], {"type": "activity", "manufacturer": "garmin", "time_created": T0})
    for i in range(n):
        r = {"timestamp": T0 + dt.timedelta(seconds=i), "heart_rate": 140 + i % 5, "enhanced_speed": 3.2,
             "enhanced_altitude": 10.0 + i * 0.1, "distance": 3.2 * i, "cadence": 82,
             "position_lat": 716000000, "position_long": 297000000}
        if sport_power:
            r["power"] = 300
        e.on_mesg(MN["RECORD"], r)
    for a, b in ((0, lap_split), (lap_split, n)):
        e.on_mesg(MN["LAP"], {"timestamp": T0 + dt.timedelta(seconds=b), "start_time": T0 + dt.timedelta(seconds=a),
                              "total_timer_time": float(b - a), "total_elapsed_time": float(b - a),
                              "total_distance": 3.2 * (b - a), "avg_heart_rate": 142, "max_heart_rate": 144,
                              "intensity": "active", "lap_trigger": "distance", "avg_cadence": 82,
                              "total_calories": 10})
    return bytes(e.close())


def zipped(fit: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("123_ACTIVITY.fit", fit)
    return buf.getvalue()


def test_fit_from_zip_running_laps_and_trackpoints():
    laps, recs = T.read_fit(zipped(make_fit()))
    assert len(laps) == 2 and len(recs) == 20
    out = T.build_laps(laps, recs, "running")
    assert [len(lp["trackpoints"]) for lp in out] == [10, 10]       # jokainen sekunti tasan yhdelle kierrokselle
    lp, tp = out[0], out[0]["trackpoints"][0]
    assert lp["start_time"] == "2026-12-12 15:36:00" and lp["total_time_seconds"] == 10.0
    assert lp["intensity"] == "ACTIVE" and lp["trigger_method"] == "DISTANCE" and lp["cadence"] == 82
    assert tp["time"] == "2026-12-12 15:36:00"                        # UTC kuten ennen
    assert tp["run_cadence"] == 82 and tp["cadence"] is None          # juoksu: yhden jalan askeleet
    assert tp["latitude_degrees"] == pytest.approx(60.01, abs=0.01)   # semicircles → asteet
    assert tp["speed"] == 3.2 and tp["watts"] == 300.0 and tp["heart_rate_bpm"] == 140


def test_fit_cycling_cadence_goes_to_cadence():
    laps, recs = T.read_fit(make_fit())                               # myös pelkkä .fit ilman zipiä
    out = T.build_laps(laps, recs, "indoor_cycling")
    tp = out[1]["trackpoints"][-1]
    assert tp["cadence"] == 82 and tp["run_cadence"] is None and tp["time"] == "2026-12-12 15:36:19"


def test_activity_row_maps_summary():
    s = {"activityId": 25374720114, "activityType": {"typeKey": "strength_training"},
         "startTimeGMT": "2026-12-12 15:36:00", "startTimeLocal": "2026-12-12 17:36:00",
         "movingDuration": 3050.0, "averageSpeed": 3.1, "activityName": "Juoksu"}
    row = T.activity_row(s, [])
    assert row["sport"] == "training" and row["sport_subtype"] == "strength_training"
    assert row["activity_id"] == "2026-12-12 15:36:00" and row["moving_duration_s"] == 3050.0
    assert row["garmin_activity_id"] == 25374720114 and row["laps"] == []


def test_daily_row_from_official_responses():
    summary = {"totalSteps": 15649, "restingHeartRate": 42, "averageStressLevel": 20,
               "bodyBatteryHighestValue": 99, "bodyBatteryLowestValue": 32, "avgWakingRespirationValue": 13.0,
               "activeKilocalories": 597.0, "restStressDuration": 44160}
    heart = {"restingHeartRate": 42, "heartRateValues": [[1797033600000, 55], [1797033720000, None]]}
    hrv = {"hrvSummary": {"lastNightAvg": 80, "status": "BALANCED", "baseline": {"balancedLow": 70,
                                                                                  "balancedUpper": 90}},
           "hrvReadings": [{"hrvValue": 82, "readingTimeGMT": "2026-12-11T23:01:47.0"}]}
    bb = [{"charged": 60, "drained": 67, "bodyBatteryValuesArray": [[1797033600000, 40], [1797040000000, 99]]}]
    row = T.build_garmin_daily_row(D, summary, heart, hrv, bb)
    assert row["resting_hr"] == 42 and row["hrv"] == 80.0 and row["hrv_status"] == "BALANCED"
    assert row["avg_waking_respiration"] == 13.0 and row["body_battery_charged"] == 60
    assert row["stress_rest_seconds"] == 44160 and T.has_daily_data(row)
    assert T.epoch_hr_rows(D, heart) == [{"calendar_date": "2026-12-12", "reading_time": "2026-12-12 00:00:00",
                                          "hr_bpm": 55}]
    assert T.epoch_hrv_rows(D, hrv)[0]["reading_time"] == "2026-12-11 23:01:47"
    assert [r["bb_level"] for r in T.epoch_bb_rows(D, bb)] == [40, 99]


def test_empty_day_is_not_stored():
    assert not T.has_daily_data(T.build_garmin_daily_row(D, None, None, None, None))
    assert T.build_sleep_row(D, None) is None and T.build_sleep_row(D, {"sleepTimeSeconds": None}) is None


def test_sleep_row():
    dto = {"sleepTimeSeconds": 27720, "deepSleepSeconds": 5040, "remSleepSeconds": 5580,
           "sleepStartTimestampGMT": 1797033600000, "averageRespirationValue": 11.0,
           "sleepScores": {"overall": {"value": 93}, "totalDuration": {"value": 88}}}
    r = T.build_sleep_row(D, dto)
    assert r["total_sleep_seconds"] == 27720 and r["sleep_score_overall"] == 93
    assert r["sleep_start_gmt"] == "2026-12-12 00:00:00" and r["avg_respiration"] == 11.0


def test_timestamp_as_millisecond_string():
    assert T.fmt_ts("1797033600000") == "2026-12-12 00:00:00"


def test_epoch_columns_follow_descriptors():
    bb = [{"bodyBatteryValueDescriptorDTOList": [
        {"bodyBatteryValueDescriptorIndex": 0, "bodyBatteryValueDescriptorKey": "timestamp"},
        {"bodyBatteryValueDescriptorIndex": 1, "bodyBatteryValueDescriptorKey": "bodyBatteryStatus"},
        {"bodyBatteryValueDescriptorIndex": 2, "bodyBatteryValueDescriptorKey": "bodyBatteryLevel"}],
        "bodyBatteryValuesArray": [[1797033600000, "MEASURED", 55, 2.0]]}]
    assert [r["bb_level"] for r in T.epoch_bb_rows(D, bb)] == [55]
    heart = {"heartRateValueDescriptors": [{"key": "heartrate", "index": 0}, {"key": "timestamp", "index": 1}],
             "heartRateValues": [[61, 1797033600000]]}
    assert T.epoch_hr_rows(D, heart)[0]["hr_bpm"] == 61
    assert T.epoch_bb_rows(D, [{"bodyBatteryValuesArray": [[1797033600000, "MEASURED"]]}]) == []  # ei kaadu


def test_fit_without_laps_gets_one_lap():
    _, recs = T.read_fit(make_fit())
    out = T.build_laps([], recs, "running")
    assert len(out) == 1 and len(out[0]["trackpoints"]) == 20


def test_other_sport_lap_cadence_is_none_like_reference():
    laps, recs = T.read_fit(make_fit())
    assert T.build_laps(laps, recs, "training")[0]["cadence"] is None
