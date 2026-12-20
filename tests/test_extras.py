"""Lisädata (20.12.2026): VO2max, kerrokset, rasitusminuutit, paino ja raakavastaukset."""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import sync  # noqa: E402
import transform as T  # noqa: E402
from garmin_api import GarminError  # noqa: E402

D1, D2 = dt.date(2026, 12, 18), dt.date(2026, 12, 19)


class FakeExtras:
    def __init__(self, fail=None, forbid=()):
        self.fail, self.forbid, self.calls = fail, set(forbid), []

    def _r(self, name, value):
        self.calls.append(name)
        if name in self.forbid:
            raise GarminError(403, "ei sallittu")
        if name == self.fail:
            raise GarminError(503, "palvelinvirhe")
        return value

    def daily_summaries(self, s, e):
        return self._r("daily_summaries", {"data": [{"calendarDate": "2026-12-18", "floorsAscended": 12.0,
                                                      "floorsDescended": 10.0, "moderateIntensityMinutes": 30,
                                                      "vigorousIntensityMinutes": 15}]})

    def vo2max(self, s, e):
        return self._r("vo2max", [{"generic": {"calendarDate": "2026-12-19", "vo2MaxPreciseValue": 52.3},
                                   "cycling": {"calendarDate": "2026-12-19", "vo2MaxPreciseValue": 49.1}}])

    def weight(self, s, e):
        if s > "2026-12-19" or e < "2026-12-19":
            return self._r("weight", None)                      # 404: ei punnituksia
        return self._r("weight", {"dailyWeightSummaries": [{"summaryDate": "2026-12-19", "allWeightMetrics": [
            {"samplePk": 7, "calendarDate": "2026-12-19", "weight": 84250.0, "bmi": 24.1, "bodyFat": 18.5,
             "boneMass": 3400, "muscleMass": 38000, "timestampGMT": 1797660000000, "sourceType": "INDEX_SCALE"}]}]})

    def hydration(self, s, e):
        return self._r("hydration", [])

    def wellness_activities(self, s, e):
        return self._r("wellness_activities", None)

    def food_logs(self, iso):
        return self._r("food_logs", None)

    def lifestyle_log(self, iso):
        return self._r("lifestyle_log", {"dailyLogs": [{"name": "Alkoholi", "amount": 2}]})

    def spo2_acclimation(self, iso):
        return self._r("spo2_acclimation", None)

    def fitness_age(self, iso):
        return self._r("fitness_age", {"fitnessAge": 38})

    def heart_rate_zones(self):
        return self._r("heart_rate_zones", [{"sport": "DEFAULT"}])


def test_parsers():
    assert T.extras_from_summaries({"data": [{"calendarDate": "2026-12-18", "floorsAscended": 3}]}) == {
        "2026-12-18": {"floors_ascended": 3.0, "floors_descended": None, "intensity_min_moderate": None,
                       "intensity_min_vigorous": None}}
    assert T.vo2max_by_day([{"generic": {"calendarDate": "2026-12-19", "vo2MaxValue": 52}}]) == {
        "2026-12-19": {"vo2max_running": 52.0}}
    w = T.weight_rows(FakeExtras().weight("2026-12-19", "2026-12-19"))[0]
    assert w["weight_kg"] == 84.25 and w["bone_mass_kg"] == 3.4 and w["muscle_mass_kg"] == 38.0
    assert w["measured_at"].startswith("2026-12-") and w["sample_pk"] == "7"
    assert T.weight_rows(None) == [] and T.vo2max_by_day("x") == {} and T.extras_from_summaries(None) == {}


def test_merge_extras_combines_sources_and_drops_empty_days():
    rows = T.merge_extras({"2026-12-18": {"floors_ascended": 12.0, "floors_descended": None}},
                          {"2026-12-19": {"vo2max_running": 52.3}}, {"2026-12-20": {"floors_ascended": None}})
    assert rows == [{"calendar_date": "2026-12-18", "floors_ascended": 12.0},
                    {"calendar_date": "2026-12-19", "vo2max_running": 52.3}]


def test_fetch_extras_recent_collects_everything_and_raw_json():
    out = sync.fetch_extras(FakeExtras(), D1, D2, recent=True)
    assert out["complete"]
    assert {r["calendar_date"]: r for r in out["extras"]}["2026-12-19"]["vo2max_cycling"] == 49.1
    assert len(out["weight"]) == 1 and out["weight_days"] == {D2}     # 18.12. ei vastausta → ei pyyhitä
    assert {(r["start_date"], r["end_date"]) for r in out["json"] if r["endpoint"] == "vo2max"} == {
        ("2026-12-18", "2026-12-18"), ("2026-12-19", "2026-12-19")}  # tuoreet päivä kerrallaan
    eps = {r["endpoint"] for r in out["json"]}
    assert {"daily_summaries", "vo2max", "weight", "lifestyle_log", "fitness_age", "heart_rate_zones"} <= eps
    assert "hydration" not in eps and "food_logs" not in eps          # tyhjiä vastauksia ei tallenneta
    assert json.loads(next(r for r in out["json"] if r["endpoint"] == "fitness_age")["body"]) == {"fitnessAge": 38}


def test_forbidden_endpoint_skipped_once_and_not_a_failure():
    g = FakeExtras(forbid={"lifestyle_log"})
    out = sync.fetch_extras(g, D1, D2, recent=True)
    assert out["complete"] and g.calls.count("lifestyle_log") == 1     # 2 päivää, mutta kysytään vain kerran


def test_server_error_marks_incomplete_skips_endpoint_and_history_only_range_and_food():
    g = FakeExtras(fail="food_logs")
    out = sync.fetch_extras(g, D1, D2, recent=False)
    assert not out["complete"] and g.calls.count("food_logs") == 1   # virhe → ei kysytä muilta päiviltä
    assert g.calls.count("vo2max") == 1                              # historia yhtenä aikavälinä
    assert "fitness_age" not in g.calls and "heart_rate_zones" not in g.calls and "spo2_acclimation" not in g.calls


def test_chunks_cover_range_without_gaps():
    cs = list(sync.chunks(dt.date(2026, 1, 1), dt.date(2026, 3, 1)))
    assert cs[0][0] == dt.date(2026, 1, 1) and cs[-1][1] == dt.date(2026, 3, 1)
    assert all((b - a).days < sync.RANGE_CHUNK_DAYS for a, b in cs)
    assert all(cs[i][1] + dt.timedelta(days=1) == cs[i + 1][0] for i in range(len(cs) - 1))


def test_lifestyle_empty_not_asked_every_day():
    class G(FakeExtras):
        def lifestyle_log(self, iso):
            return self._r("lifestyle_log", None)
    g = G()
    sync.fetch_extras(g, D1, D2, recent=True)
    assert g.calls.count("lifestyle_log") == 1


def test_unexpected_structure_does_not_crash():
    class G(FakeExtras):
        def weight(self, s, e):
            return self._r("weight", {"dailyWeightSummaries": [{"allWeightMetrics": ["x"]}]})
    out = sync.fetch_extras(G(), D1, D2, recent=True)
    assert out["weight"] == [] and any(r["endpoint"] == "weight" for r in out["json"])   # raakana tallessa


def test_client_no_retry_wait_but_token_refresh(monkeypatch):
    import garmin_api as A
    seq = iter([(401, b""), (503, b"x")])
    monkeypatch.setattr(A, "_request", lambda url, h, method="GET", timeout=90: next(seq))
    monkeypatch.setattr(A, "REQUEST_DELAY_S", 0)
    c = A.GarminClient("k")
    c._token = "t"
    monkeypatch.setattr(c, "_get_token", lambda: None)
    import pytest
    with pytest.raises(GarminError) as e:
        c.vo2max("2026-12-18", "2026-12-19")
    assert e.value.status == 503 and c.calls == 2          # uusi kulkulupa kerran, ei 60 s odotusta
