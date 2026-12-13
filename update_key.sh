#!/bin/bash
# Uusi Garmin API -avain (Garmin muistuttaa sähköpostilla viikkoa ennen vanhenemista). Cloud Shellissä:
#   bash update_key.sh
set -euo pipefail
PROJECT="${GCP_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
echo "Projekti: $PROJECT"
KEY=""
while [ -z "$KEY" ]; do read -r -s -p "Liitä uusi avain (ei näy) ja paina Enter: " KEY; echo; done
printf '%s' "$KEY" | gcloud secrets versions add garmin-api-key --data-file=- --project "$PROJECT" >/dev/null
unset KEY
echo "✓ Uusi avain tallessa. Testiajo:"
gcloud run jobs execute garmin-sync --region europe-north1 --project "$PROJECT" --wait && echo "✓ Synkka toimii"
