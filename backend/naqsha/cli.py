"""Command line: python -m naqsha.cli <command> [args]

  migrate                      apply database migrations
  ingest <dataset_id> [...]    run one or more datasets (use 'all' for the full order)
  reload <dataset_id> [...]    load the published version of a dataset again from its archived files, after its
                               loader changed; nothing is fetched and no bytes nobody has reviewed are published
  derive                       rebuild derived statistics, search index and summaries
  scheduler                    run due datasets forever (the update engine)
  basemap                      build the served basemap from the downloaded one, without the sites never shown
  reapply-rule                 load published OpenStreetMap data again if the sensitive-site rule has changed
  tile-archives [layer ...]    draw every map tile into static archives for the public copy (data/build/public)
  tile-archives --verify       compare a sample of each archive with what the database draws now
  publish-guard                say whether the builds on disk may be sent to the public copy (exit 1 when not)
  publish-guard --record-dump  write the record of a fresh database dump (its counts are read from standard input)
  publish-guard --match-dump   compare a loaded copy's counts (standard input) with the dump's record (exit 1 when not equal)
  serve                        run the API and web app
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

ORDER = [
    "codab.afg", "codps.gazetteer", "osm.names", "gb.afg", "dhs.sdr",
    "codps.pop2027", "gsia.pop1405", "worldpop.pop", "wb.wdi", "dhs.af2015",
    "gsia.health", "gsia.education", "gsia.agriculture", "gsia.industry", "gsia.communication", "gsia.ngos",
    "gsia.exports", "gsia.imports", "gsia.duty_free_imports", "gsia.reexports", "gsia.transit",
    "wb.projects", "adb.iati",
    "hot.health", "hot.education", "hot.airports", "hot.places", "hot.waterways", "hot.roads", "osm.infra",
    "usgs.minerals", "usgs.passes", "geonames.af", "aws.elevation", "hydroatlas.rivers", "hydroatlas.basins",
    "esa.worldcover", "ocha.3w", "wfp.prices", "fews.ipc", "iom.dtm", "ocha.disasters", "usgs.quakes", "unhcr.refugees",
]


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    p = argparse.ArgumentParser(prog="naqsha")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    ing = sub.add_parser("ingest")
    ing.add_argument("datasets", nargs="+")
    ing.add_argument("--refresh", action="store_true", help="re-download even if a cached copy exists")
    ing.add_argument("--force", action="store_true", help="publish even if checks would hold for review")
    ing.add_argument("--keep-going", action="store_true")
    rel = sub.add_parser("reload")
    rel.add_argument("datasets", nargs="+")
    sub.add_parser("derive")
    sub.add_parser("scheduler")
    sub.add_parser("basemap")
    sub.add_parser("reapply-rule")
    arc = sub.add_parser("tile-archives")
    arc.add_argument("layers", nargs="*")
    arc.add_argument("--verify", action="store_true")
    grd = sub.add_parser("publish-guard")
    grd.add_argument("--record-dump", action="store_true")
    grd.add_argument("--match-dump", action="store_true")
    srv = sub.add_parser("serve")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8740)
    a = p.parse_args(argv)

    if a.cmd == "migrate":
        from .core.migrate import migrate
        print(json.dumps(migrate()))
    elif a.cmd == "ingest":
        from .ingest.framework import run_dataset
        ids = ORDER if a.datasets == ["all"] else a.datasets
        failed = []
        for ds in ids:
            try:
                # A forced publish is an operator's decision; the audit log and closed notices say so.
                res = run_dataset(ds, "cli", refresh=a.refresh, force_publish=a.force,
                                  actor="cli" if a.force else "pipeline")
                print(json.dumps(res, default=str)[:600])
            except Exception as exc:  # report and continue only when asked
                logging.exception("dataset %s failed", ds)
                failed.append(ds)
                if not a.keep_going:
                    return 1
        if failed:
            print("FAILED:", ", ".join(failed))
            return 1
    elif a.cmd == "reload":
        from .ingest.framework import run_dataset
        failed = []
        for ds in a.datasets:
            res = run_dataset(ds, "cli", reload_current=True, actor="cli")
            print(json.dumps(res, default=str)[:600])
            if res.get("status") != "published":
                failed.append(ds)
        if failed:
            print("NOT RELOADED:", ", ".join(failed))
            return 1
    elif a.cmd == "derive":
        from .stats.derive import derive_all
        print(json.dumps(derive_all(), default=str))
    elif a.cmd == "scheduler":
        from .ingest.scheduler import run_forever
        run_forever()
    elif a.cmd == "basemap":
        from .ingest.basemap import build_public_basemap
        print(json.dumps(build_public_basemap(), ensure_ascii=False))
    elif a.cmd == "reapply-rule":
        from .ingest.reapply import reapply
        results = reapply("cli")
        print(json.dumps(results))
        if any(status not in ("published", "built") for status in results.values()):
            return 1
    elif a.cmd == "tile-archives":
        from .publish.tile_archives import ARCHIVE_ZOOMS, build_all, verify
        if a.verify:
            print(json.dumps(verify()))
            return 0
        unknown = [name for name in a.layers if name not in ARCHIVE_ZOOMS]
        if unknown:
            print(f"unknown layer: {', '.join(unknown)} (known: {', '.join(ARCHIVE_ZOOMS)})", file=sys.stderr)
            return 2
        print(json.dumps(build_all(layers=a.layers or None), indent=2))
    elif a.cmd == "publish-guard":
        from .publish import guard
        if a.record_dump:
            print(json.dumps(guard.write_dump_info(json.load(sys.stdin))))
            return 0
        if a.match_dump:
            from .core.config import PUBLIC_BUILD
            recorded = json.loads((PUBLIC_BUILD / guard.DUMP_INFO).read_text(encoding="utf-8"))["counts"]
            found = guard.count_differences(recorded, json.load(sys.stdin)["counts"])
        else:
            found = guard.problems()
        for line in found:
            print("not ready: " + line, file=sys.stderr)
        return 1 if found else 0
    elif a.cmd == "serve":
        import uvicorn
        uvicorn.run("naqsha.api.app:app", host=a.host, port=a.port, proxy_headers=False, workers=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
