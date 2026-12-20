"""Garmin Connect Personal API -asiakas (virallinen, oma API-avain).

Avain luodaan Garmin Connectissa: Asetukset → Oma API-avain. Avaimella haetaan kulkulupa (voimassa 24 h),
jolla data luetaan. Dokumentaatio: https://developer.garmin.com/gc-developer-program/personal/personal-api/
"""
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://personal.connectapi.garmin.com"
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
REQUEST_DELAY_S = float(os.environ.get("GARMIN_REQUEST_DELAY_S", "1.0"))   # kohtelias tahti Garminille


class GarminError(Exception):
    def __init__(self, status, msg):
        super().__init__(f"HTTP {status}: {msg}")
        self.status = status


def load_api_key() -> str:
    """Avain tiedostosta (GARMIN_API_KEY_FILE) tai Secret Managerista (GARMIN_API_KEY_SECRET)."""
    f = os.environ.get("GARMIN_API_KEY_FILE")
    if f:
        return Path(f).expanduser().read_text().strip()
    secret = os.environ.get("GARMIN_API_KEY_SECRET")
    if secret:
        from google.cloud import secretmanager
        if "/" not in secret:
            secret = f"projects/{os.environ['GCP_PROJECT']}/secrets/{secret}/versions/latest"
        resp = secretmanager.SecretManagerServiceClient().access_secret_version(name=secret)
        return resp.payload.data.decode("utf-8").strip()
    raise SystemExit("Aseta GARMIN_API_KEY_FILE tai GARMIN_API_KEY_SECRET.")


def _request(url, headers, method="GET", timeout=90):
    # Accept */* kuten Garminin ohjeen curl-esimerkissä (application/json → token-palvelu vastaa 406)
    req = urllib.request.Request(url, headers={"Accept": "*/*", "User-Agent": "garmin-datalake/1.0", **headers},
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:500]
    except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
        return 599, f"verkkovirhe: {type(e).__name__}".encode()     # käsitellään kuin palvelinvirhe (uusinta)


def _find_token(body: bytes):
    text = body.decode("utf-8", "replace").strip()
    try:
        obj = json.loads(text)
    except ValueError:
        obj = text
    if isinstance(obj, str):
        t = obj.strip().strip('"')
        return t if len(t) > 20 and " " not in t else None
    if isinstance(obj, dict):
        for k, v in obj.items():
            if "token" in k.lower() and "type" not in k.lower() and isinstance(v, str) and len(v) > 20:
                return v
    return None


class GarminClient:
    def __init__(self, api_key: str):
        self._key = api_key
        self._token = None
        self.calls = 0

    def _get_token(self):
        st, body = _request(BASE + TOKEN_PATH, {"Authorization": f"ApiKey {self._key}"}, method="POST")
        if st != 200:
            raise GarminError(st, "kulkuluvan haku epäonnistui (avain vanhentunut tai poistettu?) "
                              + body.decode("utf-8", "replace")[:200])
        tok = _find_token(body)
        if not tok:
            raise GarminError(st, "kulkulupaa ei löytynyt vastauksesta")
        self._token = tok

    def get(self, path, params=None, raw=False, retries=3):
        """GET; palauttaa JSONin (tai tavut, raw=True). 404/204 → None. 429/5xx → odotus ja uusinta."""
        if self._token is None:
            self._get_token()
        url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
        attempt, token_retried = 0, False
        while True:
            time.sleep(REQUEST_DELAY_S)
            self.calls += 1
            st, body = _request(url, {"Authorization": f"Bearer {self._token}"})
            if st == 200:
                if raw:
                    return body
                try:
                    return json.loads(body) if body.strip() else None
                except ValueError:
                    raise GarminError(502, f"{path}: vastaus ei ollut JSONia")
            if st in (204, 404):
                return None
            if st == 401 and not token_retried:     # kulkulupa vanhentui kesken ajon (myös kun retries=0)
                token_retried = True
                self._get_token()
                continue
            if (st == 429 or st >= 500) and attempt < retries:
                attempt += 1
                time.sleep(60 * attempt)
                continue
            raise GarminError(st, f"{path}: {body.decode('utf-8', 'replace')[:200]}")

    # --- päivädata ---
    def user_summary(self, iso):
        return self.get("/usersummary-service/usersummary/daily", {"calendarDate": iso})

    def heart_rates(self, iso):
        return self.get("/wellness-service/wellness/dailyHeartRate", {"date": iso})

    def hrv(self, iso):
        return self.get(f"/hrv-service/hrv/{iso}")

    def sleep(self, iso):
        return self.get("/sleep-service/sleep/dailySleep", {"date": iso})

    def body_battery(self, iso):
        return self.get("/wellness-service/wellness/bodyBattery/reports/daily", {"startDate": iso, "endDate": iso})

    # --- lisädata (20.12.2026): ei uusintoja (retries=0), virhe → synkka ohittaa rajapinnan loppuajon ajaksi ---
    # aikavälit (alku–loppu, mukaan lukien)
    def daily_summaries(self, start, end):
        return self.get("/usersummary-service/v2/dailysummaries", {"startDate": start, "endDate": end}, retries=0)

    def vo2max(self, start, end):
        return self.get(f"/metrics-service/metrics/maxmet/daily/{start}/{end}", retries=0)

    def weight(self, start, end):
        return self.get(f"/weight-service/weight/range/{start}/{end}", {"includeAll": "true"}, retries=0)

    def hydration(self, start, end):
        return self.get(f"/usersummary-service/stats/hydration/daily/{start}/{end}", retries=0)

    def wellness_activities(self, start, end):
        return self.get(f"/wellnessactivity-service/activity/summary/range/{start}/{end}", retries=0)

    # --- lisädata: päivä kerrallaan ---
    def food_logs(self, iso):
        return self.get(f"/nutrition-service/food/logs/{iso}", retries=0)

    def fitness_age(self, iso):
        return self.get(f"/fitnessage-service/fitnessage/v2/{iso}", retries=0)

    def spo2_acclimation(self, iso):
        return self.get(f"/wellness-service/wellness/daily/spo2acclimation/{iso}", retries=0)

    def lifestyle_log(self, iso):
        """KOKEILU: elämäntapakirjaukset (alkoholi, kofeiini ym.) eivät ole virallisella listalla. Osoite on sama,
        jota Garmin Connect käyttää; jos virallinen avain ei kelpaa, synkka kirjaa sen lokiin ja jatkaa."""
        return self.get(f"/lifestylelogging-service/dailyLog/{iso}", retries=0)

    def heart_rate_zones(self):
        return self.get("/biometric-service/heartRateZones/v2", retries=0)

    # --- harjoitukset ---
    def activities(self, start=0, limit=50, start_date=None, end_date=None):
        p = {"start": start, "limit": limit}
        if start_date:
            p["startDate"] = start_date
        if end_date:
            p["endDate"] = end_date
        return self.get("/activitylist-service/activities/search/activities", p) or []

    def activity_fit(self, activity_id):
        """Harjoituksen alkuperäinen tiedosto (zip, jossa .fit)."""
        return self.get(f"/download-service/files/activity/{activity_id}", raw=True)
