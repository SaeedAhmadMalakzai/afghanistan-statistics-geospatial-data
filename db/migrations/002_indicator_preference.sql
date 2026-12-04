-- Source preference for headline values. Other sources remain visible.
ALTER TABLE stat.indicator ADD COLUMN preferred_datasets text[] NOT NULL DEFAULT '{}';
