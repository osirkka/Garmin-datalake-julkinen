CREATE TABLE IF NOT EXISTS `{project}.{raw}.garmin_api_json`
(
  endpoint STRING,
  start_date DATE,
  end_date DATE,
  body STRING,
  fetched_at TIMESTAMP
)
OPTIONS(description="Garminin vastaukset sellaisenaan (JSON-teksti), jotta kaikki data on tallessa myös kentistä, joita ei vielä pureta tauluiksi: daily_summaries, vo2max, weight, hydration, wellness_activities (aikavälit), food_logs, fitness_age, spo2_acclimation, lifestyle_log (päivä), heart_rate_zones (ajopäivä). Tuoreet päivät tallentuvat päivä kerrallaan, historia 28 pv:n erinä; rivit eivät mene päällekkäin (uusi vastaus korvaa välinsä sisällä olevat). Luku: JSON_QUERY(body, '$...').");
