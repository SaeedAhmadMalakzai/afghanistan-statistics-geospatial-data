-- At most one published version per dataset, enforced by the database (run_dataset already
-- supersedes the old one in the same transaction; this makes a race fail loudly instead).
CREATE UNIQUE INDEX IF NOT EXISTS dataset_version_one_published
  ON meta.dataset_version (dataset_id) WHERE status = 'published';
