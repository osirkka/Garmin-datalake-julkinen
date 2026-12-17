#!/bin/bash
# Uusi Garmin API -avain (Garmin muistuttaa sähköpostilla viikkoa ennen vanhenemista). Cloud Shellissä:
#   bash update_key.sh
set -euo pipefail
PROJECT="${GCP_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
echo "Projekti: $PROJECT"
# Garmin-avaimen testi: hakee kulkuluvan (avain menee curlille syötteenä, ei komentoriville)
key_ok() {
  local st
  st="$(printf 'Authorization: ApiKey %s\n' "$1" | curl -s -o /dev/null -w '%{http_code}' -X POST -H @- -H 'Accept: */*' \
    https://personal.connectapi.garmin.com/personalapitoken-service/personal-api/personal-api-key/token || true)"
  [ "$st" = "200" ] && { echo "✓ Garmin hyväksyi avaimen"; return 0; }
  echo "✗ Garmin ei hyväksynyt avainta (HTTP $st). Kopioi avain uudelleen (tai luo uusi) ja liitä."; return 1
}
KEY=""
while [ -z "$KEY" ]; do
  read -r -s -p "Liitä uusi avain (ei näy) ja paina Enter: " KEY; echo
  KEY="$(printf '%s' "$KEY" | tr -d '[:space:]')"
  [ -n "$KEY" ] && ! key_ok "$KEY" && KEY=""
done
printf '%s' "$KEY" | gcloud secrets versions add garmin-api-key --data-file=- --project "$PROJECT" >/dev/null
unset KEY
echo "✓ Uusi avain tallessa. Testiajo:"
gcloud run jobs execute garmin-sync --region europe-north1 --project "$PROJECT" --wait && echo "✓ Synkka toimii"
