CREATE TABLE IF NOT EXISTS `{project}.{processed}.garmin_weight`
(
  sample_pk STRING,
  calendar_date DATE,
  measured_at TIMESTAMP,
  weight_kg FLOAT64,
  bmi FLOAT64,
  body_fat_pct FLOAT64,
  body_water_pct FLOAT64,
  bone_mass_kg FLOAT64,
  muscle_mass_kg FLOAT64,
  source_type STRING
)
OPTIONS(description="Punnitukset Garminista (vaaka tai käsin kirjattu), yksi rivi per punnitus. Päivät haetaan kokonaan uudelleen (poisto + lisäys).");
