CREATE TABLE IF NOT EXISTS `{project}.{raw}.zone_thresholds_history`
(
  effective_from DATE NOT NULL,
  run_lt_pace_sec INT64,
  run_lt_hr INT64,
  run_hr_max INT64,
  bike_ftp INT64,
  bike_lt_hr INT64,
  bike_hr_max INT64,
  swim_css_sec INT64,
  walk_hr_max INT64,
  hr_rest INT64,
  weight_kg FLOAT64,
  notes STRING,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);
