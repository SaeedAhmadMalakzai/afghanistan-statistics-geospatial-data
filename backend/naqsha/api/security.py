"""Password hashing, signed session cookies, per-IP rate limits and security headers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from ..core.config import ADMIN_PASSWORD_HASH, PUBLIC, SESSION_SECRET

COOKIE = "naqsha_admin"
SESSION_SECONDS = 8 * 3600
SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(password: str, stored: str = ADMIN_PASSWORD_HASH) -> bool:
    try:
        kind, salt_b64, dk_b64 = stored.split("$")
    except ValueError:
        return False
    if kind != "scrypt":
        return False
    dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), **SCRYPT)
    return hmac.compare_digest(dk, base64.b64decode(dk_b64))


def _sign(payload: bytes) -> str:
    return hmac.new(SESSION_SECRET.encode(), payload, hashlib.sha256).hexdigest()


def _sid_hash(sid: str) -> str:
    return hashlib.sha256(sid.encode()).hexdigest()


def make_session(actor: str = "admin") -> str:
    """Start a server-side session and return its signed cookie value.

    The cookie carries a random id; the database keeps only the id's hash, so sign-out (or an operator)
    can end the session even if someone copied the cookie."""
    from . import db
    sid = secrets.token_urlsafe(32)
    expires = int(time.time()) + SESSION_SECONDS
    with db.conn() as c:
        c.execute("DELETE FROM meta.admin_session WHERE expires_at < now() - interval '30 days'")
        c.execute("INSERT INTO meta.admin_session (sid_hash, actor, expires_at) VALUES (%s, %s, to_timestamp(%s))",
                  (_sid_hash(sid), actor, expires))
    body = base64.urlsafe_b64encode(json.dumps({"a": actor, "e": expires, "s": sid}).encode())
    return body.decode() + "." + _sign(body)


def _session_id(token: str | None) -> str | None:
    """The session id inside a cookie whose signature and expiry are valid; None otherwise."""
    if not token or "." not in token or not SESSION_SECRET:
        return None
    body, sig = token.rsplit(".", 1)
    # Compared as bytes: compare_digest raises on non-ASCII text, and a cookie is whatever a client sends.
    if not hmac.compare_digest(sig.encode(), _sign(body.encode()).encode()):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(body.encode()))
    except ValueError:
        return None
    sid = data.get("s") if isinstance(data, dict) else None
    return sid if isinstance(sid, str) and data.get("e", 0) > time.time() else None


def read_session(token: str | None) -> str | None:
    from . import db
    sid = _session_id(token)
    if not sid:
        return None
    row = db.one("SELECT actor FROM meta.admin_session WHERE sid_hash=%s AND revoked_at IS NULL AND expires_at > now()",
                 (_sid_hash(sid),))
    return row["actor"] if row else None


def revoke_session(token: str | None) -> bool:
    from . import db
    sid = _session_id(token)
    if not sid:
        return False
    with db.conn() as c:
        return c.execute("UPDATE meta.admin_session SET revoked_at=now() WHERE sid_hash=%s AND revoked_at IS NULL",
                         (_sid_hash(sid),)).rowcount == 1


def require_admin(request: Request) -> str:
    actor = read_session(request.cookies.get(COOKIE))
    if not actor:
        raise HTTPException(401, "Sign in required")
    if request.method != "GET" and request.headers.get("x-naqsha") != "1":
        raise HTTPException(403, "Missing request header")  # CSRF guard alongside SameSite=Strict
    return actor


LIMITS = [("/api/admin/login", 8, 300), ("/api/ask", 40, 60), ("/api/export", 30, 60), ("/api/", 900, 60),
          ("/tiles/", 6000, 60), ("/terrain/", 3000, 60), ("/glyphs/", 600, 60), ("/sprites/", 120, 60)]


def client_ip(request: Request) -> str:
    """The address a request is counted under.

    Locally that is the socket peer. The public copy sits behind Vercel's proxy, where the peer is the proxy
    itself: there the platform writes the caller's address into x-real-ip and overwrites whatever a client
    sent under that name, so the header can be trusted there and nowhere else."""
    if PUBLIC:
        ip = (request.headers.get("x-real-ip") or "").strip()
        if ip:
            return ip
    return request.client.host if request.client else "?"


def caller_key(ip: str) -> str:
    """What one caller is counted under: an IPv4 address, or the /64 an IPv6 address sits in.

    A home line or a phone is handed a whole IPv6 /64, so counting single addresses there would give one
    caller as many allowances as it cares to use."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip[:64]
    if address.version == 4:
        return str(address)
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network((int(address) >> 64 << 64, 64)))


MAX_TRACKED = 20_000   # (rule, caller) pairs kept before quiet ones are dropped
PRUNE_EVERY = 5.0      # seconds between two passes over the table, however many requests arrive
QUIET_AFTER = 300.0    # a caller not seen for this long is forgotten


class RateLimit(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self.lock = Lock()
        self.pruned_at = 0.0

    def _prune(self, now: float) -> None:
        """Forget quiet callers; if the table is still over its cap, forget the ones seen longest ago.

        Runs at most once in PRUNE_EVERY seconds: a pass reads the whole table, and a flood of new addresses
        must not buy one pass per request."""
        self.pruned_at = now
        for key in [k for k, v in self.hits.items() if not v or now - v[-1] > QUIET_AFTER]:
            del self.hits[key]
        over = len(self.hits) - MAX_TRACKED
        if over > 0:
            for key in sorted(self.hits, key=lambda k: self.hits[k][-1])[:over]:
                del self.hits[key]

    def allow(self, prefix: str, limit: int, window: float, ip: str, now: float) -> bool:
        with self.lock:
            if len(self.hits) > MAX_TRACKED and now - self.pruned_at >= PRUNE_EVERY:
                self._prune(now)
            q = self.hits[(prefix, caller_key(ip))]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        rule = next((r for r in LIMITS if path.startswith(r[0])), None)
        if rule and not self.allow(rule[0], rule[1], rule[2], client_ip(request), time.monotonic()):
            return JSONResponse({"detail": "Too many requests. Please wait a moment."}, status_code=429,
                                headers={"Retry-After": str(rule[2])})
        return await call_next(request)


def has_control_characters(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


class RejectControlCharacters(BaseHTTPMiddleware):
    """Answers 400 to a path or query that carries a control character (a NUL byte, a line break).

    No name, code or search word has one. The database refuses a NUL inside text and a URL library refuses a
    line break, so without this such a request ended as a server error."""
    async def dispatch(self, request: Request, call_next):
        # The path as the server decoded it: request.url is rebuilt through a URL parser that drops line breaks.
        parts = [request.scope.get("path", ""), *(part for pair in request.query_params.multi_items() for part in pair)]
        if any(has_control_characters(part) for part in parts):
            return JSONResponse({"type": "about:blank", "title": "Invalid request", "status": 400}, status_code=400)
        return await call_next(request)


# The public copy's routing hands every request to one function and passes the rest of the path along under this
# name (deploy/vercel/vercel.json: "/api/:path*"). It is the platform's, not the caller's; a test keeps the name
# and the routing file the same.
PLATFORM_QUERY = "path"


def declared_query_names(route: object) -> set[str]:
    """The query parameters a route reads, its dependencies' included."""
    names: set[str] = set()
    todo = [getattr(route, "dependant", None)]
    while todo:
        dependant = todo.pop()
        if dependant is None:
            continue
        names.update(param.alias for param in dependant.query_params)
        todo.extend(dependant.dependencies)
    return names


def declared_query_only(request: Request) -> None:
    """Answers 400 when a request carries a query parameter its route does not read.

    The CDN in front of the public copy keeps one answer per address. Without this, the same question with
    ?x=1, ?x=2, ... would each be a new address: asked again of the database, or fetched again upstream."""
    known = declared_query_names(request.scope.get("route"))
    sent = [name for name, _ in request.query_params.multi_items() if name not in known]
    if PUBLIC and sent == [PLATFORM_QUERY]:   # the platform's own parameter comes once; a second one is the caller's
        return
    if sent:
        raise HTTPException(400, "Unknown query parameter")


# wasm-unsafe-eval lets the RTL text shaper (WebAssembly) compile; it does not allow JavaScript eval.
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'wasm-unsafe-eval'; "
       "worker-src 'self' blob:; child-src blob:; connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'; "
       "base-uri 'self'; form-action 'self'")


# The public copy's static pages are served by the CDN, not by this process, so deploy/vercel/vercel.json
# repeats these headers; a test keeps the two the same.
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
}


# The public copy is a snapshot: its answers change only when a new copy is published, and each deployment
# starts with an empty CDN cache. So the CDN may keep an answer for a few minutes and serve it while it asks
# again, which takes most repeated questions away from the function and the database. Browsers still ask
# every time (max-age=0). The health check is never kept: it has to say what is true now.
PUBLIC_API_CACHE = "public, max-age=0, s-maxage=300, stale-while-revalidate=600"
NEVER_CACHED = ("/api/health",)


def public_cache_header(method: str, path: str, status: int, present: str | None) -> str | None:
    """The Cache-Control value the public copy adds to an answer, or None to leave the answer as it is."""
    if present or method != "GET" or status != 200 or not path.startswith("/api/"):
        return None
    return "no-store" if path in NEVER_CACHED else PUBLIC_API_CACHE


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        resp = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            resp.headers.setdefault(name, value)
        if PUBLIC:
            cache = public_cache_header(request.method, request.url.path, resp.status_code, resp.headers.get("cache-control"))
            if cache:
                resp.headers["Cache-Control"] = cache
        return resp
