CREATE TABLE IF NOT EXISTS `{project}.{raw}.garmin_epoch_hrv`
(
  calendar_date DATE NOT NULL,
  reading_time TIMESTAMP NOT NULL,
  hrv_value FLOAT64
)
PARTITION BY calendar_date
CLUSTER BY calendar_date
OPTIONS(description="Yön HRV-arvot 5 min välein");
