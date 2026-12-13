CREATE TABLE IF NOT EXISTS `{project}.{raw}.garmin_epoch_stress`
(
  calendar_date DATE NOT NULL,
  reading_time TIMESTAMP NOT NULL,
  stress_value INT64
)
PARTITION BY calendar_date
CLUSTER BY calendar_date
OPTIONS(description="Stressi 3 min välein (-1 = ei mitattavissa)");
