"""Read members of a large remote zip archive with HTTP range requests, decompressing as the bytes arrive.

HydroATLAS is published as global archives of 1.5 to 4 GB, too large for this machine's line and disk. Only a few
members are read, and only as far as they are needed: first the archive's directory (a few kilobytes at its end),
then a member's bytes as a stream that the caller can stop early. Nothing of the archive is written to disk.

figshare's download address redirects to a storage address signed for ten seconds, so every request starts again
from the published address. A transfer that breaks is resumed from the byte it reached. This line gives each
connection about 100 KB/s, so a long member can be fetched as pieces over a few connections at once; the pieces are
still decompressed in order, as they would be from one stream.
"""
from __future__ import annotations

import io
import struct
import time
import zipfile
import zlib
from collections import deque
from collections.abc import Iterator
from contextlib import closing
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass

import httpx

from .framework import http

CHUNK = 1 << 16
LOCAL_HEADER = struct.Struct("<4s5H3I2H")   # signature, version, flags, method, time, date, crc, sizes, name, extra
LOCAL_SIGNATURE = b"PK\x03\x04"
STORED, DEFLATED = 0, 8
MAX_RESUMES = 8
PIECE = 2 << 20              # bytes per range request when a member is fetched over several connections
PIECE_TRIES = 5              # attempts per piece, with a pause that doubles from one second


@dataclass(frozen=True)
class Member:
    name: str
    header_offset: int
    compressed: int
    size: int
    method: int
    crc: int


class _RangeFile(io.RawIOBase):
    """A read-only, seekable view of a remote file for `zipfile`, one range request per read."""

    def __init__(self, client: httpx.Client, url: str):
        self.client, self.url, self.pos = client, url, 0
        self.size = int(self._get(0, 0).headers["content-range"].rsplit("/", 1)[1])

    def _get(self, first: int, last: int) -> httpx.Response:
        r = self.client.get(self.url, headers={"Range": f"bytes={first}-{last}"})
        if r.status_code != 206:
            raise ValueError(f"the server answered a range request with {r.status_code}, not 206")
        return r

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def readinto(self, buf) -> int:
        n = min(len(buf), self.size - self.pos)
        if n <= 0:
            return 0
        data = self._get(self.pos, self.pos + n - 1).content[:n]
        buf[:len(data)] = data
        self.pos += len(data)
        return len(data)


def members(url: str, client: httpx.Client | None = None) -> dict[str, Member]:
    """The archive's members, read from its directory without downloading the archive."""
    own = client is None
    client = client or http()
    try:
        with zipfile.ZipFile(io.BufferedReader(_RangeFile(client, url), buffer_size=CHUNK)) as z:
            return {i.filename: Member(i.filename, i.header_offset, i.compress_size, i.file_size, i.compress_type, i.CRC)
                    for i in z.infolist()}
    finally:
        if own:
            client.close()


def _single(client: httpx.Client, url: str, start: int, length: int, name: str) -> Iterator[bytes]:
    """Bytes [start, start + length) over one connection, resumed where a broken transfer stopped."""
    got = resumes = 0
    while got < length:
        try:
            with client.stream("GET", url, headers={"Range": f"bytes={start + got}-{start + length - 1}"}) as r:
                if r.status_code != 206:
                    raise ValueError(f"{name}: the server answered a range request with {r.status_code}")
                for raw in r.iter_raw(CHUNK):
                    raw = raw[:length - got]
                    got += len(raw)
                    yield raw
        except (httpx.TransportError, httpx.RemoteProtocolError):
            resumes += 1
            if resumes > MAX_RESUMES:
                raise


def _piece(client: httpx.Client, url: str, first: int, last: int, name: str) -> bytes:
    for attempt in range(PIECE_TRIES):
        try:
            r = client.get(url, headers={"Range": f"bytes={first}-{last}"})
            if r.status_code != 206:
                raise ValueError(f"{name}: the server answered a range request with {r.status_code}")
            if len(r.content) == last - first + 1:
                return r.content
        except (httpx.TransportError, httpx.RemoteProtocolError):
            if attempt == PIECE_TRIES - 1:
                raise
        time.sleep(2 ** attempt)
    raise ValueError(f"{name}: a piece kept arriving short")


def _pieces(client: httpx.Client, url: str, start: int, length: int, name: str, workers: int) -> Iterator[bytes]:
    """Bytes [start, start + length) as pieces fetched over `workers` connections, yielded in order.

    At most one piece more than there are connections is asked for ahead of the reader, so a reader that stops
    early leaves little fetched for nothing.
    """
    offsets = iter(range(0, length, PIECE))
    pool = ThreadPoolExecutor(workers, thread_name_prefix="remote-zip")
    ahead: deque[Future] = deque()

    def ask() -> None:
        off = next(offsets, None)
        if off is not None:
            ahead.append(pool.submit(_piece, client, url, start + off, start + min(off + PIECE, length) - 1, name))

    try:
        for _ in range(workers + 1):
            ask()
        while ahead:
            data = ahead.popleft().result()
            ask()
            yield data
    finally:
        for f in ahead:
            f.cancel()
        pool.shutdown(wait=False, cancel_futures=True)


def stream(url: str, m: Member, client: httpx.Client | None = None, *, limit: int,
           workers: int = 1) -> Iterator[bytes]:
    """The member's bytes, decompressed as they arrive. Stop iterating to stop the transfer.

    `limit` is the most bytes the caller will accept; a member that says it is larger is refused before any of it
    is read. When the member is read to its end, its size and checksum must match the archive's directory.
    With `workers` above one the member is fetched as pieces over that many connections at once.
    """
    if m.method not in (STORED, DEFLATED):
        raise ValueError(f"{m.name}: compression method {m.method} is not read here")
    if m.size > limit:
        raise ValueError(f"{m.name} is {m.size:,} bytes, more than the {limit:,} this reader accepts")
    own = client is None
    client = client or http()
    try:
        head = client.get(url, headers={"Range": f"bytes={m.header_offset}-{m.header_offset + LOCAL_HEADER.size - 1}"})
        if head.status_code != 206 or len(head.content) < LOCAL_HEADER.size:
            raise ValueError(f"{m.name}: the member's header could not be read")
        sig, *_, name_len, extra_len = LOCAL_HEADER.unpack(head.content[:LOCAL_HEADER.size])
        if sig != LOCAL_SIGNATURE:
            raise ValueError(f"{m.name}: no member header at the offset the directory gives")
        start = m.header_offset + LOCAL_HEADER.size + name_len + extra_len
        inflate = zlib.decompressobj(-15) if m.method == DEFLATED else None
        out = crc = 0
        source = (_pieces(client, url, start, m.compressed, m.name, workers) if workers > 1
                  else _single(client, url, start, m.compressed, m.name))
        with closing(source):
            for raw in source:
                data = inflate.decompress(raw) if inflate else raw
                out += len(data)
                if out > m.size:
                    raise ValueError(f"{m.name} holds more bytes than the archive's directory says")
                crc = zlib.crc32(data, crc)
                if data:
                    yield data
        if inflate:
            tail = inflate.flush()
            out += len(tail)
            crc = zlib.crc32(tail, crc)
            if tail:
                yield tail
        if out != m.size or crc != m.crc:
            raise ValueError(f"{m.name}: the bytes read do not match the archive's size and checksum")
    finally:
        if own:
            client.close()
