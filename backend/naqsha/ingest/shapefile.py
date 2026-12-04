"""Read a shapefile's geometry (.shp) and attribute table (.dbf) from a stream of bytes, one record at a time.

Used with `remote_zip.stream`, so a member of a remote archive is read as it arrives and never stored. Only line
and polygon records are read (the two kinds HydroATLAS holds). A record whose bounding box misses the area of
interest is skipped without decoding its points.
"""
from __future__ import annotations

import struct
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass

NULL, POLYLINE, POLYGON = 0, 3, 5
FILE_CODE = 9994
HEADER = 100
BBOX = struct.Struct("<4d")
MAX_RECORD_BYTES = 64 * 2**20        # one record larger than this is not a river reach or a basin


class _Bytes:
    """Exact-size reads from an iterator of chunks."""

    def __init__(self, chunks: Iterable[bytes]):
        self.it, self.buf, self.done = iter(chunks), bytearray(), 0

    def read(self, n: int) -> bytes:
        while len(self.buf) < n:
            try:
                self.buf += next(self.it)
            except StopIteration:
                break
        out = bytes(self.buf[:n])
        del self.buf[:n]
        self.done += len(out)
        return out


@dataclass(frozen=True)
class Shape:
    index: int                      # 0-based, the same as the record's row in the .dbf
    bbox: tuple[float, float, float, float]
    parts: list[list[tuple[float, float]]]


def read_shp(chunks: Iterable[bytes], keep: Callable[[tuple[float, float, float, float]], bool],
             stop_after: int | None = None) -> Iterator[Shape]:
    """Line and polygon records whose bounding box `keep` accepts. Stops after record `stop_after` if given."""
    s = _Bytes(chunks)
    head = s.read(HEADER)
    if len(head) < HEADER or struct.unpack(">i", head[:4])[0] != FILE_CODE:
        raise ValueError("not a shapefile")
    kind = struct.unpack("<i", head[32:36])[0]
    if kind not in (POLYLINE, POLYGON):
        raise ValueError(f"shape type {kind} is not read here")
    index = -1
    while True:
        rec = s.read(8)
        if not rec:
            return
        if len(rec) < 8:
            raise ValueError("the shapefile ends inside a record header")
        index += 1
        if stop_after is not None and index > stop_after:
            return
        n = struct.unpack(">i", rec[4:8])[0] * 2
        if not 4 <= n <= MAX_RECORD_BYTES:
            raise ValueError(f"record {index} has an impossible length")
        body = s.read(n)
        if len(body) < n:
            raise ValueError(f"the shapefile ends inside record {index}")
        t = struct.unpack("<i", body[:4])[0]
        if t == NULL:
            continue
        if t != kind or n < 44:
            raise ValueError(f"record {index} is not of the file's shape type")
        bbox = BBOX.unpack(body[4:36])
        if not keep(bbox):
            continue
        n_parts, n_points = struct.unpack("<2i", body[36:44])
        if n_parts < 1 or n_points < 2 or 44 + 4 * n_parts + 16 * n_points != n:
            raise ValueError(f"record {index} has an impossible number of parts or points")
        starts = list(struct.unpack(f"<{n_parts}i", body[44:44 + 4 * n_parts])) + [n_points]
        xy = struct.unpack(f"<{2 * n_points}d", body[44 + 4 * n_parts:])
        pts = list(zip(xy[0::2], xy[1::2]))
        if any(not 0 <= starts[i] < starts[i + 1] <= n_points for i in range(n_parts)):
            raise ValueError(f"record {index} has parts out of order")
        yield Shape(index, bbox, [pts[starts[i]:starts[i + 1]] for i in range(n_parts)])


def read_dbf(chunks: Iterable[bytes], fields: Iterable[str], rows: Callable[[int], bool] | None = None,
             stop_after: int | None = None) -> Iterator[tuple[int, dict]]:
    """(row, values) for the rows `rows` accepts, with only the named fields; numbers come back as numbers."""
    s = _Bytes(chunks)
    head = s.read(32)
    if len(head) < 32:
        raise ValueError("not a dBase table")
    count, head_len, rec_len = struct.unpack("<IHH", head[4:12])
    if head_len < 33 or rec_len < 2 or (head_len - 33) % 32:
        raise ValueError("the dBase header is not one this reader understands")
    desc = s.read(head_len - 32)
    cols, at = {}, 1
    for i in range(0, len(desc) - 1, 32):
        d = desc[i:i + 32]
        name = d[:11].split(b"\0", 1)[0].decode("ascii", "replace").strip()
        cols[name] = (at, d[16], chr(d[11]))
        at += d[16]
    if at != rec_len:
        raise ValueError("the dBase fields do not add up to the record length")
    want = {f: cols[f] for f in fields if f in cols}
    missing = set(fields) - set(want)
    if missing:
        raise ValueError(f"the table has no field {sorted(missing)[0]}")
    last = count - 1 if stop_after is None else min(stop_after, count - 1)
    for row in range(last + 1):
        rec = s.read(rec_len)
        if len(rec) < rec_len:
            raise ValueError(f"the table ends inside row {row}")
        if rows is not None and not rows(row):
            continue
        out = {}
        for f, (off, width, kind) in want.items():
            raw = rec[off:off + width].decode("latin-1").strip()
            if kind in "NF":
                try:
                    v = float(raw) if raw else None
                except ValueError:
                    v = None
                out[f] = int(v) if v is not None and v.is_integer() and "." not in raw else v
            else:
                out[f] = raw or None
        yield row, out
