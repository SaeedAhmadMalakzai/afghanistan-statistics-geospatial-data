"""What must hold before anything built for the public copy leaves this machine.

The tile archives, the database dump and the served basemap are built at different moments and kept on disk.
A publish that runs only some of its steps (upload, restore, site, deploy) sends whatever was built last, so
each of those steps first asks here whether the three still belong together and were all made under the
present sensitive-site rule. A changed rule makes every earlier build unfit to send: it may hold a site the
rule now leaves out.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..core.config import BASEMAP_PUBLIC, MIGRATIONS, PUBLIC_BUILD

DUMP = "database.dump"
DUMP_INFO = "database.json"
TILES = "tiles.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def write_dump_info(record: dict, out_dir: Path = PUBLIC_BUILD) -> dict:
    """Record, beside a fresh dump, the rule it was made under, its hash and what it holds (db/public/counts.sql)."""
    from ..ingest.sensitive import RULE_ID

    dump = out_dir / DUMP
    info = {"sensitive_rule": RULE_ID, "sha256": sha256_file(dump), "bytes": dump.stat().st_size,
            "database_bytes": record["database_bytes"], "counts": record["counts"]}
    (out_dir / DUMP_INFO).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return info


NEWEST_MIGRATION = "newest migration"          # a key of the counts (db/public/counts.sql); its value is a file name


def count_differences(recorded: dict[str, int | str], loaded: dict[str, int | str]) -> list[str]:
    """Tables whose row count in a loaded copy is not the one recorded when the dump was made.

    The newest migration travels with the counts, so a hosted copy made before a table existed differs too."""
    return [f"{table}: the dump has {recorded.get(table)}, the loaded copy has {loaded.get(table)}"
            for table in sorted(set(recorded) | set(loaded)) if recorded.get(table) != loaded.get(table)]


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def archive_rules(tiles: dict) -> dict[str, str | None]:
    """The rule each archive of a manifest was drawn under. A manifest written before archives carried their own
    rule has one rule for all of them."""
    return {layer: entry.get("sensitive_rule", tiles.get("sensitive_rule"))
            for layer, entry in (tiles.get("archives") or {}).items()}


def build_problems(rule: str, tiles: dict | None, dump_info: dict | None, dump_sha256: str | None,
                   basemap_sha256: str | None, newest_migration: str | None = None) -> list[str]:
    """Why the builds on disk may not be sent, in plain words; empty when they may. No file or database is read here."""
    problems = []
    if tiles is None:
        problems.append("there is no tile manifest: run scripts/publish.sh tiles")
    else:
        # Each archive answers for itself: drawing one layer again must not vouch for the others.
        old = sorted(f"{layer} ({drawn})" for layer, drawn in archive_rules(tiles).items() if drawn != rule)
        if old or tiles.get("sensitive_rule") != rule:
            problems.append(f"tile archives were drawn under another rule than the present one, {rule}"
                            + (": " + ", ".join(old) if old else "") + ": run scripts/publish.sh tiles")
        named = (tiles.get("archives") or {}).get("basemap", {}).get("content")
        if basemap_sha256 is None:
            problems.append("there is no served basemap: run python -m naqsha.cli basemap")
        elif named != basemap_sha256:
            problems.append("the basemap was built again after the tile manifest was written: run scripts/publish.sh tiles")
    if dump_info is None or dump_sha256 is None:
        problems.append("there is no database dump with its record: run scripts/publish.sh database")
    else:
        if dump_info.get("sensitive_rule") != rule:
            problems.append(f"the database dump was made under rule {dump_info.get('sensitive_rule')}, the rule is now {rule}: "
                            "run scripts/publish.sh database")
        if dump_info.get("sha256") != dump_sha256:
            problems.append("the database dump is not the file its record describes: run scripts/publish.sh database")
        dumped = (dump_info.get("counts") or {}).get(NEWEST_MIGRATION)
        if newest_migration and dumped != newest_migration:
            problems.append(f"the database dump was made at migration {dumped}, the code is at {newest_migration}: "
                            "run scripts/publish.sh database")
    return problems


def problems(out_dir: Path = PUBLIC_BUILD) -> list[str]:
    """Everything that stops a publish step, read from disk and from the working database."""
    from ..ingest import basemap
    from ..ingest.reapply import outdated
    from ..ingest.sensitive import RULE_ID

    dump = out_dir / DUMP
    migrations = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
    found = build_problems(RULE_ID, _read(out_dir / TILES), _read(out_dir / DUMP_INFO),
                           sha256_file(dump) if dump.is_file() else None,
                           sha256_file(BASEMAP_PUBLIC) if BASEMAP_PUBLIC.is_file() else None,
                           migrations[-1] if migrations else None)
    stale = outdated()
    if stale:
        found.append("stored data was loaded under an older sensitive-site rule (" + ", ".join(stale) +
                     "): run python -m naqsha.cli reapply-rule, then tiles and database again")
    if BASEMAP_PUBLIC.is_file() and not basemap.is_current():
        found.append("the served basemap is older than its download or the rule: run python -m naqsha.cli basemap, then tiles again")
    return found
