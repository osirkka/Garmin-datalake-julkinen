CREATE TABLE IF NOT EXISTS `{project}.{raw}.garmin_epoch_body_battery`
(
  calendar_date DATE NOT NULL,
  reading_time TIMESTAMP NOT NULL,
  bb_level INT64
)
PARTITION BY calendar_date
CLUSTER BY calendar_date
OPTIONS(description="Body Battery -taso (muutoskohdat)");
