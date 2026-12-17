#!/bin/bash
# Garmin-tietovaraston asennus omaan Google Cloud -projektiin. Ajetaan Cloud Shellissä repon kansiossa:
#   bash setup.sh
# Turvallinen ajaa uudelleen (jo olemassa olevat osat ohitetaan / päivitetään).
set -euo pipefail
cd "$(dirname "$0")"

PROJECT="${GCP_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
REGION="europe-north1"          # Cloud Run -ajo ja data (Suomi)
SCHED_REGION="europe-west1"     # ajastus (Cloud Scheduler)
JOB="garmin-sync"
SECRET="garmin-api-key"
SA_NAME="garmin-sync"
SA="$SA_NAME@$PROJECT.iam.gserviceaccount.com"

# Garmin-avaimen testi: hakee kulkuluvan (avain menee curlille syötteenä, ei komentoriville)
key_ok() {
  local st
  st="$(printf 'Authorization: ApiKey %s\n' "$1" | curl -s -o /dev/null -w '%{http_code}' -X POST -H @- -H 'Accept: */*' \
    https://personal.connectapi.garmin.com/personalapitoken-service/personal-api/personal-api-key/token || true)"
  [ "$st" = "200" ] && { echo "✓ Garmin hyväksyi avaimen"; return 0; }
  echo "✗ Garmin ei hyväksynyt avainta (HTTP $st). Kopioi avain uudelleen (tai luo uusi) ja liitä."; return 1
}

[ -n "$PROJECT" ] || { echo "Valitse projekti: gcloud config set project <projektin-tunnus>"; exit 1; }
echo "== Projekti: $PROJECT"
read -r -p "Jatketaanko tähän projektiin? (k/e) " ok
case "$ok" in k|K|kyllä|Kyllä) ;; *) echo "Keskeytetty."; exit 1;; esac
read -r -p "Kuinka monta vuotta historiaa haetaan? [2] " YEARS; YEARS="${YEARS:-2}"
HISTORY_START="$(date -d "-$YEARS years" +%Y-%m-%d)"

# Laskutus: projektiin liitetty tili ei riitä, sen pitää myös olla auki (suljettu tili → BILLING_DISABLED myöhemmin)
BA="$(gcloud billing projects describe "$PROJECT" --format='value(billingAccountName)' 2>/dev/null || true)"
if [ -z "$BA" ]; then
  echo "✗ Projektiin ei ole liitetty laskutustiliä: Cloud Console → Billing → Link a billing account."; exit 1
fi
if [ "$(gcloud billing accounts describe "${BA#billingAccounts/}" --format='value(open)' 2>/dev/null | tr A-Z a-z || true)" = "false" ]; then
  echo "✗ Laskutustili ${BA#billingAccounts/} on suljettu: Cloud Console → Billing → avaa tili uudelleen tai liitä toinen."; exit 1
fi

echo "== 1/8 Palvelut käyttöön (voi kestää minuutin)"
gcloud services enable bigquery.googleapis.com run.googleapis.com cloudscheduler.googleapis.com \
  secretmanager.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  compute.googleapis.com --project "$PROJECT"
# Pilven rakennuspalvelu käyttää uusissa projekteissa Compute Enginen oletustiliä → sille rakennusoikeus
PNUM="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
for i in $(seq 1 12); do   # oletustili syntyy viiveellä palvelun käyttöönoton jälkeen
  gcloud iam service-accounts describe "$PNUM-compute@developer.gserviceaccount.com" --project "$PROJECT" \
    >/dev/null 2>&1 && break
  sleep 10
done
gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$PNUM-compute@developer.gserviceaccount.com" \
  --role roles/run.builder --condition=None -q >/dev/null || echo "(rakennusoikeuden lisäys ohitettu)"

echo "== 2/8 Taulut"
python3 -m venv /tmp/gdl-venv
/tmp/gdl-venv/bin/pip install -q "google-cloud-bigquery>=3.20,<4.0"
GCP_PROJECT="$PROJECT" /tmp/gdl-venv/bin/python create_tables.py

echo "== 3/8 Kynnysarvot"
GCP_PROJECT="$PROJECT" /tmp/gdl-venv/bin/python create_tables.py --thresholds

echo "== 4/8 Palvelutili synkalle"
gcloud iam service-accounts describe "$SA" --project "$PROJECT" >/dev/null 2>&1 || \
  gcloud iam service-accounts create "$SA_NAME" --display-name "Garmin-synkka" --project "$PROJECT"
sleep 5
for role in roles/bigquery.dataEditor roles/bigquery.jobUser roles/run.invoker; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$SA" --role "$role" \
    --condition=None -q >/dev/null
done

echo "== 5/8 Garmin API -avain (Garmin Connect → Asetukset → Oma API-avain)"
gcloud secrets describe "$SECRET" --project "$PROJECT" >/dev/null 2>&1 || \
  gcloud secrets create "$SECRET" --replication-policy=automatic --project "$PROJECT" >/dev/null
if [ -n "$(gcloud secrets versions list "$SECRET" --project "$PROJECT" --filter=state=enabled --limit=1 \
          --format='value(name)')" ]; then
  echo "Avain on jo tallessa (vaihto: bash update_key.sh)"
else
  KEY=""
  while [ -z "$KEY" ]; do
    read -r -s -p "Liitä avain (ei näy) ja paina Enter: " KEY; echo
    KEY="$(printf '%s' "$KEY" | tr -d '[:space:]')"
    [ -n "$KEY" ] && ! key_ok "$KEY" && KEY=""
  done
  printf '%s' "$KEY" | gcloud secrets versions add "$SECRET" --data-file=- --project "$PROJECT" >/dev/null
  unset KEY
  echo "✓ avain tallennettu salaisuudeksi $SECRET"
fi
gcloud secrets add-iam-policy-binding "$SECRET" --member "serviceAccount:$SA" \
  --role roles/secretmanager.secretAccessor --project "$PROJECT" -q >/dev/null

echo "== 6/8 Synkka pilveen (rakennus kestää muutaman minuutin)"
gcloud run jobs deploy "$JOB" --source . --region "$REGION" --project "$PROJECT" \
  --service-account "$SA" --task-timeout 3600 --max-retries 0 --memory 1Gi \
  --update-env-vars "GCP_PROJECT=$PROJECT,GARMIN_API_KEY_SECRET=$SECRET,HISTORY_START=$HISTORY_START" -q

echo "== 7/8 Ensimmäinen ajo (tuoreet päivät + ensimmäinen historiaerä, n. 5–15 min)"
gcloud run jobs execute "$JOB" --region "$REGION" --project "$PROJECT" --wait || \
  echo "⚠ Ajo epäonnistui – lokit: Cloud Console → Cloud Run → Jobs → $JOB → Logs"
echo "== 8/8 Ajastus klo 7.17 ja 16.17 (Suomen aikaa)"
URI="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$JOB:run"
if gcloud scheduler jobs describe "$JOB" --location "$SCHED_REGION" --project "$PROJECT" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "$JOB" --location "$SCHED_REGION" --project "$PROJECT" \
    --schedule "17 7,16 * * *" --time-zone "Europe/Helsinki" --uri "$URI" --http-method POST \
    --oauth-service-account-email "$SA" -q >/dev/null
else
  gcloud scheduler jobs create http "$JOB" --location "$SCHED_REGION" --project "$PROJECT" \
    --schedule "17 7,16 * * *" --time-zone "Europe/Helsinki" --uri "$URI" --http-method POST \
    --oauth-service-account-email "$SA" -q >/dev/null
fi

echo "✓ Valmis. Historia täydentyy ajastettujen ajojen myötä ($HISTORY_START asti)."
