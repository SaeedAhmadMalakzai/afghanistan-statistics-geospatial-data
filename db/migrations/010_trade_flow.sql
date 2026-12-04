-- 010: trade and transit, as the tables of the national statistics authority give them.
--
-- Every row is national. The source has no trade by province, and nothing here is spread over provinces.
-- One row of a source table is one row here. Tables are never added to one another: a grand total lives in
-- stat.observation as a national indicator value, and the rows below are the parts its table lists.
CREATE TABLE stat.trade_flow (
  row_key         text PRIMARY KEY,           -- dataset | period | table | kind | the row's own dimensions
  dataset_id      text NOT NULL REFERENCES meta.dataset,
  version_id      bigint NOT NULL REFERENCES meta.dataset_version,
  flow            text NOT NULL CHECK (flow IN ('export', 'import', 'duty_free_import', 'reexport', 'transit')),
  kind            text NOT NULL CHECK (kind IN ('sector', 'group', 'commodity', 'partner', 'partner_commodity',
                                                'origin', 'origin_partner', 'origin_partner_commodity',
                                                'post_in', 'post_out', 'post_pair', 'post_pair_commodity')),
  source_table    text NOT NULL,              -- 'Table 13', as the publisher numbers it
  period_label    text NOT NULL,
  period_start    date NOT NULL,
  period_end      date NOT NULL CHECK (period_end >= period_start),
  sector          text,                       -- names are kept as the source spells them
  commodity_group text,
  commodity       text,
  hs_code         text CHECK (hs_code ~ '^[0-9]{6,10}$'),
  partner         text,                       -- destination of exports, re-exports and transit; source of imports
  partner_code    text CHECK (partner_code ~ '^[0-9]{3}$'),
  origin          text,                       -- re-exports: producing country. transit: country of origin
  origin_code     text CHECK (origin_code ~ '^[0-9]{3}$'),
  post_in         text,                       -- transit: customs post of entry
  post_out        text,                       -- transit: customs post of exit
  unit            text,                       -- of the quantity: Kg, No., Carton, Ton, as the row says
  quantity        numeric(20,4) CHECK (quantity >= 0),
  value_usd       numeric(18,2) CHECK (value_usd >= 0),      -- money is never a float
  CHECK (quantity IS NOT NULL OR value_usd IS NOT NULL)
);
CREATE INDEX trade_flow_view_idx ON stat.trade_flow (flow, kind, period_label);

-- A row a later file changes or drops is copied to meta.row_history first, like every other loaded table.
CREATE TRIGGER trade_flow_history BEFORE UPDATE OR DELETE ON stat.trade_flow FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('row_key', 'version_id');
