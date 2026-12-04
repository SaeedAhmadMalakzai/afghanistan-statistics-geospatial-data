"""Judge stored data again when the sensitive-site rule has changed.

A dataset whose file has not changed is not loaded again (the run ends as "no change" before its loader
starts), so a new word or tag in sensitive.py would otherwise reach only data fetched afterwards. Every
loader that applies the rule (OpenStreetMap, USGS, GeoNames) records the id of the rule it ran under. For
each dataset whose published version was loaded under a different rule, this loads that version again
from its archived files: nothing is fetched, nothing unreviewed is published, and what the rule now
excludes is deleted. The served basemap is built again from the downloaded one for the same reason.

Runs when the scheduler starts and from `python -m naqsha.cli reapply-rule`.
"""
from __future__ import annotations

import logging

from ..core.db import connect
from .framework import run_dataset
from .sensitive import RULE_ID

log = logging.getLogger("naqsha.reapply")

# Connectors whose loaders call the rule and record RULE_ID in the version's statistics.
RULED_CONNECTORS = ("hot_points", "hot_lines", "overpass_infra", "usgs_minerals", "usgs_passes", "geonames_terrain")

OUTDATED_SQL = """
SELECT d.dataset_id
FROM meta.dataset d JOIN meta.dataset_version v ON v.version_id = d.current_version_id
WHERE d.connector = ANY(%s) AND v.validation ->> 'sensitive_rule' IS DISTINCT FROM %s
ORDER BY d.dataset_id
"""


def outdated() -> list[str]:
    """Datasets whose published version was loaded under another rule than the present one."""
    with connect(autocommit=True) as conn:
        return [r["dataset_id"] for r in conn.execute(OUTDATED_SQL, (list(RULED_CONNECTORS), RULE_ID)).fetchall()]


def rebuild_basemap() -> str:
    """Build the served basemap again unless it already comes from the downloaded one under this rule."""
    from . import basemap
    if not basemap.BASEMAP.is_file():
        return "no_download"                      # a machine without a basemap: nothing to build, nothing served
    if basemap.is_current():
        return "current"
    info = basemap.build_public_basemap()
    log.info("basemap: built under rule %s, left out %s", RULE_ID, info["left_out"])
    return "built"


def reapply(trigger: str = "schedule") -> dict[str, str]:
    """Load every outdated dataset's published version again and rebuild the basemap if it is outdated.
    Returns dataset -> outcome, plus "basemap" when it was built again or the build failed."""
    results: dict[str, str] = {}
    try:
        if rebuild_basemap() == "built":
            results["basemap"] = "built"
    except Exception as exc:
        results["basemap"] = "failed"
        log.warning("basemap: could not be built under rule %s: %s", RULE_ID, str(exc)[:300])
    for ds in outdated():
        try:
            res = run_dataset(ds, trigger, reload_current=True, actor="pipeline")
            results[ds] = res["status"]
            log.info("%s: %s under rule %s%s", ds, res["status"], RULE_ID,
                     f" ({res['reason']})" if res.get("reason") else "")
        except Exception as exc:  # the run row records the error; the other datasets still get their turn
            results[ds] = "failed"
            log.warning("%s: could not be loaded again under rule %s: %s", ds, RULE_ID, str(exc)[:300])
    if any(status == "published" for status in results.values()):
        from ..stats.derive import derive_all
        log.info("derived: %s", derive_all())
    return results
