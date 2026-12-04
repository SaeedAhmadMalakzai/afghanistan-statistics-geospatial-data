"""The HydroATLAS reading path: remote zip members, shapefile records, network numbering. No database needed."""
import io
import random
import re
import struct
import zipfile
import zlib

import httpx
import pytest

from naqsha.ingest import remote_zip
from naqsha.ingest.connectors import hydro
from naqsha.ingest.shapefile import read_dbf, read_shp

URL = "https://archive.test/files/1"


def _archive() -> tuple[bytes, dict[str, bytes]]:
    rnd = random.Random(7)
    words = [b"reach", b"basin", b"river", b"0000", b"-999", b"Kabul", b"Helmand"]
    body = {"a/big.dbf": b" ".join(rnd.choice(words) for _ in range(300_000)),       # about 2 MB, compresses well
            "a/raw.prj": bytes(rnd.randrange(256) for _ in range(5000))}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("a/big.dbf"), body["a/big.dbf"], compress_type=zipfile.ZIP_DEFLATED)
        z.writestr(zipfile.ZipInfo("a/raw.prj"), body["a/raw.prj"], compress_type=zipfile.ZIP_STORED)
    return buf.getvalue(), body


class RangeServer:
    """Serves byte ranges of one file; can break a number of transfers partway to test resuming."""

    def __init__(self, data: bytes, breaks: int = 0):
        self.data, self.breaks, self.ranges = data, breaks, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        m = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers.get("range", ""))
        if not m:
            return httpx.Response(200, content=self.data)
        first, last = int(m[1]), min(int(m[2]), len(self.data) - 1)
        self.ranges.append((first, last))
        body = self.data[first:last + 1]
        headers = {"content-range": f"bytes {first}-{last}/{len(self.data)}"}
        if self.breaks and len(body) > 100_000:
            self.breaks -= 1
            return httpx.Response(206, headers=headers, stream=_Body(body[:len(body) // 3], broken=True))
        return httpx.Response(206, headers=headers, stream=_Body(body))


class _Body(httpx.SyncByteStream):
    """A response body sent in pieces, as a network transfer would be; `broken` cuts it off with an error."""

    def __init__(self, data: bytes, broken: bool = False):
        self.data, self.broken = data, broken

    def __iter__(self):
        for i in range(0, len(self.data), 50_000):
            yield self.data[i:i + 50_000]
        if self.broken:
            raise httpx.ReadError("connection reset")


def _client(server: RangeServer) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(server))


def test_members_are_read_from_the_directory_alone():
    data, body = _archive()
    server = RangeServer(data)
    found = remote_zip.members(URL, _client(server))
    assert {k: v.size for k, v in found.items()} == {k: len(v) for k, v in body.items()}
    assert found["a/big.dbf"].method == remote_zip.DEFLATED and found["a/raw.prj"].method == remote_zip.STORED
    assert sum(last - first + 1 for first, last in server.ranges) < len(data) // 4     # the archive was not fetched


@pytest.mark.parametrize("workers", [1, 3])
def test_a_member_streams_whole_and_checked(workers, monkeypatch):
    monkeypatch.setattr(remote_zip, "PIECE", 64 * 1024)
    data, body = _archive()
    client = _client(RangeServer(data))
    found = remote_zip.members(URL, client)
    for name in body:
        got = b"".join(remote_zip.stream(URL, found[name], client, limit=10**8, workers=workers))
        assert got == body[name]


def test_a_broken_transfer_resumes_where_it_stopped():
    data, body = _archive()
    client = _client(RangeServer(data, breaks=2))
    m = remote_zip.members(URL, client)["a/big.dbf"]
    assert b"".join(remote_zip.stream(URL, m, client, limit=10**8)) == body["a/big.dbf"]


def test_a_member_whose_checksum_differs_is_refused():
    data, _ = _archive()
    client = _client(RangeServer(data))
    m = remote_zip.members(URL, client)["a/big.dbf"]
    wrong = remote_zip.Member(m.name, m.header_offset, m.compressed, m.size, m.method, m.crc ^ 1)
    with pytest.raises(ValueError, match="checksum"):
        b"".join(remote_zip.stream(URL, wrong, client, limit=10**8))


def test_a_member_larger_than_the_limit_is_refused_before_reading():
    data, _ = _archive()
    server = RangeServer(data)
    client = _client(server)
    m = remote_zip.members(URL, client)["a/big.dbf"]
    asked = len(server.ranges)
    with pytest.raises(ValueError, match="more than"):
        next(remote_zip.stream(URL, m, client, limit=1000))
    assert len(server.ranges) == asked


def test_a_reader_can_stop_early(monkeypatch):
    monkeypatch.setattr(remote_zip, "PIECE", 64 * 1024)
    data, body = _archive()
    client = _client(RangeServer(data))
    m = remote_zip.members(URL, client)["a/big.dbf"]
    it = remote_zip.stream(URL, m, client, limit=10**8, workers=2)
    first = next(it)
    it.close()
    assert body["a/big.dbf"].startswith(first)


# ------------------------------------------------------------------ shapefiles

def _shp(kind: int, records: list[list[list[tuple[float, float]]] | None]) -> bytes:
    out = []
    for i, parts in enumerate(records, 1):
        if parts is None:
            rec = struct.pack("<i", 0)
        else:
            pts = [p for part in parts for p in part]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            starts, k = [], 0
            for part in parts:
                starts.append(k)
                k += len(part)
            rec = (struct.pack("<i4d2i", kind, min(xs), min(ys), max(xs), max(ys), len(parts), len(pts))
                   + struct.pack(f"<{len(parts)}i", *starts) + struct.pack(f"<{2 * len(pts)}d", *[c for p in pts for c in p]))
        out.append(struct.pack(">2i", i, len(rec) // 2) + rec)
    body = b"".join(out)
    head = struct.pack(">i5ii", 9994, 0, 0, 0, 0, 0, (100 + len(body)) // 2) + struct.pack("<2i4d4d", 1000, kind, 0, 0, 0, 0, 0, 0, 0, 0)
    return head + body


def _dbf(fields: list[tuple[str, str, int]], rows: list[list[str]]) -> bytes:
    rec_len = 1 + sum(w for _, _, w in fields)
    head_len = 32 + 32 * len(fields) + 1
    head = struct.pack("<B3BIHH20x", 3, 26, 11, 29, len(rows), head_len, rec_len)
    desc = b"".join(struct.pack("<11sc4xB15x", n.encode(), t.encode(), w) for n, t, w in fields)
    body = b"".join(b" " + b"".join(v.encode().rjust(w)[:w] for v, (_, _, w) in zip(r, fields)) for r in rows)
    return head + desc + b"\r" + body + b"\x1a"


def _chunks(data: bytes, size: int = 7):
    return (data[i:i + size] for i in range(0, len(data), size))


def test_shp_records_outside_the_box_are_skipped_and_nulls_pass():
    line_in = [[(65.0, 34.0), (65.1, 34.1)]]
    line_out = [[(10.0, 10.0), (10.1, 10.1)]]
    two_parts = [[(66.0, 35.0), (66.1, 35.0)], [(66.2, 35.0), (66.3, 35.1)]]
    data = _shp(3, [line_in, None, line_out, two_parts])
    got = list(read_shp(_chunks(data), keep=lambda b: b[0] < 70 and b[2] > 60))
    assert [s.index for s in got] == [0, 3]
    assert got[1].parts == two_parts


def test_shp_stops_after_the_record_asked_for():
    lines = [[[(60.0 + i, 30.0), (60.5 + i, 30.5)]] for i in range(5)]
    got = list(read_shp(_chunks(_shp(3, lines)), keep=lambda b: True, stop_after=2))
    assert [s.index for s in got] == [0, 1, 2]


def test_shp_with_an_impossible_point_count_is_refused():
    data = bytearray(_shp(3, [[[(65.0, 34.0), (65.1, 34.1)]]]))
    struct.pack_into("<i", data, 100 + 8 + 40, 99)              # the record's point count
    with pytest.raises(ValueError, match="impossible"):
        list(read_shp(_chunks(bytes(data)), keep=lambda b: True))


def test_dbf_rows_come_back_as_numbers_and_text():
    fields = [("HYRIV_ID", "N", 9), ("UPLAND_SKM", "N", 12), ("NAME", "C", 10)]
    data = _dbf(fields, [["40000001", "12.5", "a"], ["40000002", "-999", ""], ["40000003", "3", "c"]])
    got = dict(read_dbf(_chunks(data), ["HYRIV_ID", "UPLAND_SKM", "NAME"], rows=lambda i: i != 2))
    assert got == {0: {"HYRIV_ID": 40000001, "UPLAND_SKM": 12.5, "NAME": "a"},
                   1: {"HYRIV_ID": 40000002, "UPLAND_SKM": -999, "NAME": None}}


def test_dbf_without_an_asked_field_is_refused():
    data = _dbf([("HYRIV_ID", "N", 9)], [["1"]])
    with pytest.raises(ValueError, match="no field"):
        list(read_dbf(_chunks(data), ["HYRIV_ID", "NEXT_DOWN"]))


# ------------------------------------------------------------------ the network

def test_numbering_makes_upstream_and_downstream_ranges():
    #      1   2
    #       \ /
    #        3   4      5 -> 6 (6 leaves the area: 5 is a root of its own)
    #         \ /
    #          7
    down = {1: 3, 2: 3, 3: 7, 4: 7, 7: 0, 5: 6}
    order, size = hydro.number(down)

    def upstream(x):
        return {y for y in down if order[x] <= order[y] < order[x] + size[x]}

    def downstream(x):
        return {y for y in down if order[y] <= order[x] < order[y] + size[y]}

    assert upstream(7) == {1, 2, 3, 4, 7} and upstream(3) == {1, 2, 3} and upstream(1) == {1}
    assert downstream(1) == {1, 3, 7} and downstream(4) == {4, 7} and downstream(5) == {5}
    assert sorted(order.values()) == list(range(len(down)))


def test_a_loop_in_the_network_is_refused():
    with pytest.raises(ValueError, match="loop"):
        hydro.number({1: 2, 2: 1, 3: 0})


def test_border_reaches_that_join_two_inside_reaches_are_kept():
    # 1 -> 2 -> 3 -> 4: 1 and 4 inside the outline, 2 and 3 just outside. 5 -> 6 leaves for good.
    down = {1: 2, 2: 3, 3: 4, 4: None, 5: 6, 6: None}
    assert hydro.bridges({1, 4, 5}, down) == {2, 3}
    assert hydro.bridges({1, 5}, down) == set()


def test_a_basin_ring_set_becomes_one_valid_shape():
    outer = [(60.0, 30.0), (60.0, 31.0), (61.0, 31.0), (61.0, 30.0), (60.0, 30.0)]      # clockwise: an outer ring
    hole = [(60.4, 30.4), (60.6, 30.4), (60.6, 30.6), (60.4, 30.6), (60.4, 30.4)]       # counter-clockwise: a hole
    island = [(62.0, 30.0), (62.0, 30.5), (62.5, 30.5), (62.5, 30.0), (62.0, 30.0)]
    g = hydro.polygon([outer, hole, island])
    assert g.is_valid and g.geom_type == "MultiPolygon"
    assert abs(g.area - (1.0 - 0.04 + 0.25)) < 1e-9


def test_reach_zooms_follow_upstream_area():
    assert hydro._zoom(25000) == 4 and hydro._zoom(300) == 8 and hydro._zoom(12) == hydro.LAST_ZOOM
    assert hydro._zoom(None) == hydro.LAST_ZOOM
