-- Read models for the API. Every row keeps its dataset, source and tier.
CREATE OR REPLACE VIEW stat.v_obs AS
SELECT o.obs_id, o.indicator_id, o.entity_id, o.disagg, o.value, o.value_low, o.value_high, o.period_label,
       o.period_start, o.period_end, o.estimate_type, o.dataset_id, o.version_id, o.source_url, o.publication_date,
       o.ingested_at, o.last_verified_at, o.methodology, o.boundary_basis, o.confidence, o.verification_status,
       o.notes, d.title AS dataset_title, d.source_id, s.name AS source_name, s.organization AS source_org, s.tier,
       coalesce(array_position(i.preferred_datasets, o.dataset_id), 99) AS pref_rank
FROM stat.observation o
JOIN stat.indicator i USING (indicator_id)
JOIN meta.dataset d ON d.dataset_id = o.dataset_id
JOIN meta.source s ON s.source_id = d.source_id
WHERE o.is_current;

-- One headline value per indicator/entity/disaggregation: preferred dataset, then source tier, then latest period.
CREATE OR REPLACE VIEW stat.v_headline AS
SELECT DISTINCT ON (indicator_id, entity_id, disagg) *
FROM stat.v_obs
ORDER BY indicator_id, entity_id, disagg, pref_rank, tier, period_end DESC;

CREATE INDEX IF NOT EXISTS observation_ind_ent_cur ON stat.observation (indicator_id, dataset_id, period_label) WHERE is_current;
CREATE INDEX IF NOT EXISTS event_adm1_idx ON geo.event (adm1_id, kind);
CREATE INDEX IF NOT EXISTS network_adm1_idx ON geo.network (adm1_id) WHERE is_current;
