CREATE TABLE IF NOT EXISTS `{project}.{raw}.garmin_epoch_respiration`
(
  calendar_date DATE NOT NULL,
  reading_time TIMESTAMP NOT NULL,
  respiration_rate FLOAT64
)
PARTITION BY calendar_date
CLUSTER BY calendar_date
OPTIONS(description="Hengitystiheys 2 min välein");
