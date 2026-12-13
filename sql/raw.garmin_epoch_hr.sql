CREATE TABLE IF NOT EXISTS `{project}.{raw}.garmin_epoch_hr`
(
  calendar_date DATE NOT NULL,
  reading_time TIMESTAMP NOT NULL,
  hr_bpm INT64
)
PARTITION BY calendar_date
CLUSTER BY calendar_date
OPTIONS(description="Syke 2 min välein koko päivälle");
