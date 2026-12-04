-- What a copy of the public database holds, as one line of JSON (scripts/publish.sh).
-- Taken from the staging copy when it is dumped and again from the hosted copy after the load: the two must agree
-- before the new copy takes the live one's place.
SELECT json_build_object(
  'database_bytes', pg_database_size(current_database()),
  'counts', json_build_object(
    'geo.entity', (SELECT count(*) FROM geo.entity), 'geo.entity_name', (SELECT count(*) FROM geo.entity_name),
    'geo.boundary', (SELECT count(*) FROM geo.boundary), 'geo.feature', (SELECT count(*) FROM geo.feature),
    'geo.network', (SELECT count(*) FROM geo.network), 'geo.event', (SELECT count(*) FROM geo.event),
    'geo.area', (SELECT count(*) FROM geo.area), 'stat.indicator', (SELECT count(*) FROM stat.indicator),
    'stat.observation', (SELECT count(*) FROM stat.observation), 'stat.price', (SELECT count(*) FROM stat.price),
    'stat.trade_flow', (SELECT count(*) FROM stat.trade_flow),
    'org.organization', (SELECT count(*) FROM org.organization), 'org.presence', (SELECT count(*) FROM org.presence),
    'org.project', (SELECT count(*) FROM org.project),
    'meta.source', (SELECT count(*) FROM meta.source), 'meta.dataset', (SELECT count(*) FROM meta.dataset),
    'meta.dataset_version', (SELECT count(*) FROM meta.dataset_version),
    'meta.ingestion_run', (SELECT count(*) FROM meta.ingestion_run), 'meta.review_item', (SELECT count(*) FROM meta.review_item),
    'meta.row_history', (SELECT count(*) FROM meta.row_history), 'meta.audit_log', (SELECT count(*) FROM meta.audit_log),
    'meta.admin_session', (SELECT count(*) FROM meta.admin_session),
    -- Not a count: the newest migration the copy holds, so a copy made before a table existed is told apart.
    'newest migration', (SELECT max(name) FROM public.schema_migration)));
