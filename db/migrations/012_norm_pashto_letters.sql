-- 012: search folds the Pashto letters that are typed more than one way (1 Dec 2026).
--
-- geo.norm folded only the Arabic forms of yeh, kaf, teh marbuta and alef. A name typed with a Pashto letter missed the
-- same name written with the Dari one: ننګرهار scored 0.45 against ننگرهار, and ګردېز found nothing. Now these fold to
-- the Dari letter: ګ to گ, ټ to ت, ډ to د, ړ to ر, ښ to ش, ږ to ژ, ڼ to ن, and ې and ۍ to ی; so do the Urdu forms
-- ٹ ڈ ڑ ھ ہ that some keyboards give. The question box folds the same letters (assistant/engine.py, LETTER_FOLDS), and
-- tests/test_assistant.py checks that the two agree letter by letter.
--
-- PostgreSQL does not recompute stored generated columns or expression indexes when an IMMUTABLE function changes, so
-- the keys built with geo.norm are rewritten here: geo.entity_name.norm and .tkey, org.organization.norm, and the
-- expression index on geo.feature. Only rows whose key changes are touched. No name changes; the history triggers
-- leave these key columns out (migration 007), so no history row is written.
--
-- Forward only. To undo, a later migration would define the earlier function again and rewrite the same keys.

CREATE OR REPLACE FUNCTION geo.norm(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT btrim(regexp_replace(
           regexp_replace(
             translate(
               lower(public.unaccent('public.unaccent'::regdictionary, coalesce(t,''))),
               'يىكةأإآۀؤئ' || 'ېۍګټډړښږڼٹڈڑھہ' || chr(1600) || chr(8204) || chr(8205),
               'ییکهاااهوی' || 'ییگتدرشژنتدرهه'),
             '[ً-ٰٟ]', '', 'g'),
           '[^[:alnum:]]+', ' ', 'g'))
$$;

-- Assigning a column to itself makes PostgreSQL compute the generated columns that depend on it again.
UPDATE geo.entity_name SET name = name
 WHERE norm IS DISTINCT FROM geo.norm(name) OR tkey IS DISTINCT FROM geo.translit_key(name);

UPDATE org.organization SET name = name
 WHERE norm IS DISTINCT FROM geo.norm(coalesce(acronym,'') || ' ' || name);

REINDEX INDEX geo.feature_name_trgm;
