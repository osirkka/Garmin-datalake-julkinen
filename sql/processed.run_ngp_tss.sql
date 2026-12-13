CREATE TABLE IF NOT EXISTS `{project}.{processed}.run_ngp_tss`
(
  garmin_activity_id INT64,
  activity_date DATE,
  moving_duration_s FLOAT64,
  n_points INT64,
  ngp_speed_ms FLOAT64,
  ngp_min_per_km FLOAT64,
  rtss_ngp FLOAT64,
  computed_at TIMESTAMP
)
CLUSTER BY garmin_activity_id;
