-- 009: the site was renamed on 29 Nov 2026 (working name "Naqsha", now "Afghanistan Statistics and Geospatial
-- Data"). One note written by the site about its own calculation still carried the working name and is shown
-- to readers beside every modelled district population. Only that sentence changes: no value, period, source
-- or status is touched. New loads write the new sentence (ingest/connectors/population.py).
UPDATE stat.observation
SET notes = replace(notes, 'computed by Naqsha.', 'computed by this site.')
WHERE dataset_id = 'worldpop.pop' AND notes LIKE '%computed by Naqsha.%';
