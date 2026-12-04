-- 011: financing records of development funders, as each funder's own list gives them.
--
-- One row is one record of one funder's list: a World Bank project, an Asian Development Bank grant or loan.
-- A row says what the funder reports about its financing. It is not a statement that works were built, and it
-- has no place on the map: the lists give no coordinates that are precise enough to draw.
-- The status is one of a short common list, and the funder's own word for it stays beside it. An amount is
-- stored with what it is (a commitment, or an amount proposed for a record that was never approved). Amounts
-- of different records are never added to one another here.
CREATE TABLE org.project (
  project_key       text PRIMARY KEY,           -- dataset | the funder's own identifier
  dataset_id        text NOT NULL REFERENCES meta.dataset,
  version_id        bigint NOT NULL REFERENCES meta.dataset_version,
  source_ref        text NOT NULL,              -- P173387; XM-DAC-46004-36252-013-GRNT0033
  funder            text NOT NULL,
  title             text NOT NULL,              -- as the funder words it
  status            text NOT NULL CHECK (status IN ('pipeline', 'active', 'finalisation', 'closed', 'cancelled',
                                                    'suspended', 'unknown')),
  status_source     text NOT NULL,              -- the funder's own word: 'Dropped', 'Implementation'
  approved_on       date,                       -- World Bank: approval by its board
  closing_on        date,                       -- World Bank: the closing date its list gives
  start_planned     date,                       -- the four dates of an activity file (IATI), each as reported
  start_actual      date,
  end_planned       date,
  end_actual        date,
  amount_usd        numeric(18,2) CHECK (amount_usd > 0),          -- money is never a float; zero is "not given"
  amount_basis      text CHECK (amount_basis IN ('commitment', 'proposed')),
  disbursed_usd     numeric(18,2),              -- sum of the disbursements reported, repayments of them taken off
  last_disbursed_on date,                       -- date of the latest disbursement that is not zero
  instrument        text,                       -- the funder's own word: 'Investment Project Financing', 'Standard grant'
  sectors           text[] NOT NULL DEFAULT '{}',
  sector_codes      text[] NOT NULL DEFAULT '{}',                  -- the codes the funder's file gives, if any
  agency            text,                       -- implementing agencies, as the funder names them
  url               text CHECK (url ~ '^https://'),                -- the record's page on the funder's own site
  UNIQUE (dataset_id, source_ref),
  CHECK ((amount_usd IS NULL) = (amount_basis IS NULL)),
  CHECK (last_disbursed_on IS NULL OR disbursed_usd IS NOT NULL)
);
CREATE INDEX project_list_idx ON org.project (dataset_id, status);

-- A row a later list changes or drops is copied to meta.row_history first, like every other loaded table.
CREATE TRIGGER project_history BEFORE UPDATE OR DELETE ON org.project FOR EACH ROW
  EXECUTE FUNCTION meta.keep_history('project_key', 'version_id');
