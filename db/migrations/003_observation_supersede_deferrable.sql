-- Superseding inserts the new row and points the old row at it in one
-- transaction; the self-reference must be checked at commit.
ALTER TABLE stat.observation DROP CONSTRAINT observation_superseded_by_fkey;
ALTER TABLE stat.observation ADD CONSTRAINT observation_superseded_by_fkey
  FOREIGN KEY (superseded_by) REFERENCES stat.observation (obs_id) DEFERRABLE INITIALLY DEFERRED;
