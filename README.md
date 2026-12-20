# Garmin-tietovarasto (garmin-datalake)

Hakee omat Garmin-tiedot **Garminin virallisella Personal API -avaimella** omaan Google Cloudin BigQuery-tietokantaan
kahdesti päivässä. Ei vaadi omaa tietokonetta päälle eikä Garmin-salasanaa: synkka toimii pilvessä ajastettuna.

**Mitä tallennetaan**
- harjoitukset kierroksineen ja sekuntidatoineen (FIT-tiedostosta) + TSS juoksulle (NGP) ja pyöräilylle (NP)
- päivän yhteenveto: leposyke, askeleet, stressin päiväsummat, Body Battery, valveillaolon hengitys, kalorit
- uni ja unipisteet, HRV (yön keskiarvo + 5 min lukemat), syke 2 min välein, Body Battery -käyrä
- VO2max (juoksu, pyöräily), nousseet ja laskeutuneet kerrokset, rasitusminuutit (`processed.garmin_daily_extras`)
- punnitukset ja kehonkoostumus (`processed.garmin_weight`)
- nesteytys, ruokakirjaukset, kuntoikä, SpO2-sopeutuminen, Garminin sykealueet ja muut vastaukset sellaisenaan
  (`raw.garmin_api_json`, JSON-teksti; kaikki data on tallessa, vaikka kenttiä ei vielä ole purettu tauluiksi)
- **kokeilu:** elämäntapakirjaukset (alkoholi ym.) – eivät ole virallisella listalla; synkan loki kertoo,
  saatiinko ne (`lifestyle_log`). Jos eivät tule, vanha historia saadaan Garminin "Vie tietosi" -paketista.

Ei saatavilla virallisesti: stressikäyrä pitkin päivää, ihon lämpötila, Garminin Training Readiness / Status,
kilpailuennusteet ja ennätykset.

Kulut: käytännössä 0 € (BigQueryn, Cloud Runin ja ajastuksen ilmaiskiintiöt riittävät). Aseta silti budjettihälytys.

---

## Asennus (n. 30–45 min)

### 1. Ennen aloitusta
Selkeämpi vaiheittainen ohje: **[VALMISTELU.md](VALMISTELU.md)** (tee etukäteen, n. 20–30 min).

- **Google Cloud -projekti**: [console.cloud.google.com](https://console.cloud.google.com) → uusi projekti →
  laskutus käyttöön (maksukortti) → **Billing → Budgets & alerts → budjetti 5 €/kk** sähköpostihälytyksellä.
- **Garmin API -avain**: Garmin Connect (selain) → Asetukset → **Oma API-avain** → Luo avain → hyväksy ehdot →
  voimassaolo **1 vuosi** → kopioi avain (näytetään vain kerran). Älä lähetä avainta kenellekään.
- Omat **kynnysarvot**, jos tiedossa: juoksun kynnysvauhti (min:s/km), kynnyssyke, maksimisyke, pyöräilyn FTP.
  Ilman niitä TSS jää tyhjäksi (muu data tallentuu normaalisti); arvot voi lisätä myöhemmin.

### 2. Cloud Shell
Avaa Google Cloud Consolessa oikean yläkulman **Cloud Shell** -kuvake (>_) ja aja:

```bash
gcloud config set project <projektin-tunnus>
git clone https://github.com/osirkka/Garmin-datalake-julkinen.git garmin-datalake
cd garmin-datalake
bash setup.sh
```

Skripti kysyy: jatketaanko (k), historian pituus vuosina, kynnysarvot (Enter = ohita) ja Garmin-avaimen
(liitä, ei näy). Lopuksi se ajaa ensimmäisen synkan.

### 3. Tarkistus
BigQuery-konsolissa (Cloud Console → BigQuery):
```sql
SELECT calendar_date, resting_hr, hrv, total_steps FROM processed.garmin_daily ORDER BY calendar_date DESC LIMIT 7;
SELECT DATE(activity_id) pv, sport, name, ARRAY_LENGTH(laps) kierroksia FROM processed.sports ORDER BY activity_id DESC LIMIT 10;
SELECT * FROM processed.garmin_daily_extras ORDER BY calendar_date DESC LIMIT 7;
SELECT endpoint, COUNT(*) vastauksia, MAX(end_date) uusin FROM raw.garmin_api_json GROUP BY endpoint ORDER BY endpoint;
```

---

## Ylläpito

| Tilanne | Mitä tehdään |
|---|---|
| Garmin muistuttaa avaimen vanhenemisesta (kerran vuodessa) | Luo uusi avain Garmin Connectissa → Cloud Shell: `cd garmin-datalake && bash update_key.sh` |
| Päivitys tähän ohjelmaan | Cloud Shell: `cd garmin-datalake && git pull && bash setup.sh` |
| Kynnysarvot muuttuvat | BigQuery: `INSERT INTO raw.zone_thresholds_history (effective_from, run_lt_pace_sec, bike_ftp) VALUES ('2027-03-01', 300, 250)` (muutospäivästä eteenpäin) |
| Asennus: `BILLING_DISABLED` tai "laskutustili on suljettu" | Cloud Console → Billing: tilin pitää olla auki (päättynyt kokeilu → päivitä maksulliseksi) ja liitetty projektiin; sitten `bash setup.sh` uudelleen |
| Asennus: "Garmin ei hyväksynyt avainta (HTTP 401)" | Kopioi avain uudelleen kokonaisena tai luo uusi (uusi avain mitätöi vanhan) |
| Synkka ei näytä toimivan | Cloud Console → Cloud Run → Jobs → garmin-sync → Logs (viimeisin ajo) |
| Synkka pois | Cloud Console → Cloud Scheduler → garmin-sync → Pause; avaimen voi poistaa Garmin Connectissa |

Historia haetaan erissä (60 pv / ajo, kaksi ajoa päivässä), joten 2 vuotta täyttyy noin viikossa.
Lisädatan (VO2max, kerrokset, paino ym., 20.12.2026) historia täyttyy samalla tahdilla omana eränään.

## Tekninen

- `sync.py` – synkka (tuoreet päivät + yksi historiaerä per ajo; muisti taulussa `raw.sync_state`)
- `garmin_api.py` – virallinen Personal API (avain → 24 h kulkulupa)
- `transform.py` – vastaukset → taulurivit (FIT luetaan Garminin omalla FIT SDK:lla)
- `bq_store.py` – tallennus (päivätaulut MERGE, sekuntitaulut päivä kerrallaan korvaten) + TSS-laskenta
- `sql/*.sql` – taulut; `create_tables.py` luo ne
- Testit: `pip install -r requirements.txt pytest && python3 -m pytest -q tests`

Ajo omalta koneelta (esim. testaus): `GCP_PROJECT=… GARMIN_API_KEY_FILE=~/avain.txt python3 sync.py --dry-run`
(`RAW_DATASET` / `PROCESSED_DATASET` vaihtavat kohdedatasetit).
