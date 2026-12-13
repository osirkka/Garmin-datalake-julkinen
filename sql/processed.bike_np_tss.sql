CREATE TABLE IF NOT EXISTS `{project}.{processed}.bike_np_tss`
(
  garmin_activity_id INT64,
  activity_date DATE,
  moving_duration_s FLOAT64,
  n_points INT64,
  avg_watts FLOAT64,
  np_watts FLOAT64,
  tss_np FLOAT64,
  computed_at TIMESTAMP
)
CLUSTER BY garmin_activity_id;
