CREATE TABLE IF NOT EXISTS `{project}.{raw}.sync_state`
(
  key STRING NOT NULL,
  value STRING,
  updated_at TIMESTAMP
)
OPTIONS(description="Synkan muisti (esim. history_cursor = vanhin haettu päivä). Uusin rivi voittaa.");
