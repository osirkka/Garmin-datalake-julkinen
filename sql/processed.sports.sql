CREATE TABLE IF NOT EXISTS `{project}.{processed}.sports`
(
  source_file STRING,
  activity_id TIMESTAMP,
  sport STRING,
  laps ARRAY<STRUCT<start_time TIMESTAMP, total_time_seconds FLOAT64, distance_meters FLOAT64, maximum_speed FLOAT64, calories INT64, average_heart_rate_bpm INT64, maximum_heart_rate_bpm INT64, intensity STRING, cadence INT64, trigger_method STRING, trackpoints ARRAY<STRUCT<time TIMESTAMP, latitude_degrees FLOAT64, longitude_degrees FLOAT64, altitude_meters FLOAT64, distance_meters FLOAT64, heart_rate_bpm INT64, cadence INT64, sensor_state STRING, speed FLOAT64, run_cadence INT64, watts FLOAT64>>>>,
  garmin_activity_id INT64,
  name STRING,
  location_name STRING,
  sport_subtype STRING,
  start_latitude FLOAT64,
  start_longitude FLOAT64,
  elevation_gain_m FLOAT64,
  elevation_loss_m FLOAT64,
  avg_speed_ms FLOAT64,
  max_speed_ms FLOAT64,
  min_heart_rate_bpm INT64,
  avg_power_w FLOAT64,
  max_power_w FLOAT64,
  vo2max FLOAT64,
  aerobic_training_effect FLOAT64,
  anaerobic_training_effect FLOAT64,
  training_stress_score FLOAT64,
  steps INT64,
  moving_duration_s FLOAT64
)
OPTIONS(description="Urheilusuoritukset kierroksineen ja sekuntidatoineen (activity_id = alkuaika UTC).");
