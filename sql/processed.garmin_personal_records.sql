CREATE TABLE IF NOT EXISTS `{project}.{processed}.garmin_personal_records`
(
  loaded_at TIMESTAMP,
  pr_start_time TIMESTAMP,
  value FLOAT64,
  status STRING,
  activity_start_time TIMESTAMP,
  activity_name STRING,
  activity_type STRING,
  activity_id INT64,
  type_id INT64,
  record_id INT64
);
