"""Anvaya main backend.

Access modes, in priority order per request:
1. Session key — the user connected their own Sarvam API key via
   POST /access/key. It is held only in server memory (see
   app.services.access), selected by the X-Anvaya-Session header, and
   expires after a short TTL. Mode: "developer".
2. Developer server key — SARVAM_API_KEY in the backend environment
   (local development). Mode: "developer".
3. Free Preview — no key at all. Live endpoints return a clean,
   labelled demo_fallback (never a faked live result) and count
   against a backend-enforced per-IP daily allowance; once it is
   exhausted the API answers 429 quota + unlock:true so the frontend
   can invite the user to connect their own key.

A key value and request text are never logged or returned; responses
carry at most a masked identifier ("••••" + last 4).
"""

import os
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.models import (
    CompanionChatRequest,
    ExtractRequest,
    LanguageCode,
    ReadAloudRequest,
    SpeakRequest,
    StoryCreate,
    TranslateRequest,
)
from app.services import access, emotion, family, world
from app.services import db as _db, storage as _storage
import logging as _logging
_log=_logging.getLogger('anvaya')
from app.services.questions import next_question
from app.services.sarvam import (
    LANGUAGES,
    SarvamLanguageUnsupported,
    SarvamNotConfigured,
    batch_transcribe,
    categorize_sarvam_error,
    companion_chat,
    create_own_voice,
    delete_own_voice,
    dictate_audio,
    extract_memory_with_sarvam_llm,
    products_status,
    read_aloud_with_bulbul,
    read_letter_with_vision,
    speak_own_voice,
    transcribe_with_saaras,
    translate_with_mayura,
    validate_api_key,
)
from app.services.stories import list_stories, save_story

app = FastAPI(
    title="Anvaya — Family Story Keeper API",
    description=(
        "Consent-first family stories powered by Saaras, Sarvam 105B, "
        "Mayura and Bulbul."
    ),
    version="0.6.0-main",
)

# Local development only: the premium frontend is served as static files
# (e.g. python -m http.server) on a different port than this API.
# Add the real deployed frontend origin here before any public deploy;
# never use "*" once real family data is involved.
_LOCAL_ORIGINS = [
    f"http://{host}:{port}"
    for host in ("127.0.0.1", "localhost")
    for port in (3000, 5173, 5500, 8000, 8080)
]
_PAGES_ORIGINS = ["https://saiscripts001.github.io",
                  "https://rohithyalla718-pixel.github.io"]
_EXTRA_ORIGINS = [o.strip() for o in os.environ.get(
    "ANVAYA_CORS_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_LOCAL_ORIGINS + _PAGES_ORIGINS + _EXTRA_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", access.SESSION_HEADER,
                   "X-World-Session", "Authorization"],
    expose_headers=["X-Anvaya-Mode", "X-Anvaya-Free-Remaining"],
)

_global_hits={}
from app.services import ratelimit as _ratelimit
_SENSITIVE={ "/p0/join":"ANVAYA_JOIN_RATE_LIMIT_PER_MINUTE",
 "/p0/families":"ANVAYA_CREATE_RATE_LIMIT_PER_MINUTE",
 "/access/key":"ANVAYA_KEY_RATE_LIMIT_PER_MINUTE"}
def _rate_ip(request):
    # X-Forwarded-For only when operator opts in (trusted proxy); else socket IP.
    if os.environ.get("ANVAYA_TRUST_PROXY")=="1":
        xff=request.headers.get("x-forwarded-for","").split(",")[0].strip()
        if xff: return xff
    return request.client.host if request.client else "unknown"
@app.middleware("http")
async def _harden(request, call_next):
    import time as _t
    if request.url.path!="/health":
        ip=_rate_ip(request)
        limit=int(os.environ.get("ANVAYA_GLOBAL_RATE_LIMIT_PER_MINUTE","240"))
        ok,retry,_=_ratelimit.check("global:"+ip,limit,60)
        if ok and request.url.path in _SENSITIVE:
            slim=int(os.environ.get(_SENSITIVE[request.url.path],"10"))
            ok,retry,_=_ratelimit.check("sensitive:"+request.url.path+":"+ip,slim,60)
        if not ok:
            return JSONResponse({"error":{"title":"Please wait a moment","message":"Too many requests. Please try again shortly.","retry":True}},status_code=429,headers={"Retry-After":str(retry)})
    t0=_t.time(); resp=await call_next(request)
    resp.headers["X-Content-Type-Options"]="nosniff"; resp.headers["Referrer-Policy"]="no-referrer"
    resp.headers["X-Frame-Options"]="DENY"
    if not request.url.path.startswith(("/docs","/redoc")):
        resp.headers["Content-Security-Policy"]="default-src 'none'; frame-ancestors 'none'"
    resp.headers["Permissions-Policy"]="camera=(), geolocation=(), payment=()"
    if request.url.scheme=="https" or request.headers.get("x-forwarded-proto")=="https":
        resp.headers["Strict-Transport-Security"]="max-age=31536000; includeSubDomains"
    _log.info("%s %s %s %.0fms",request.method,request.url.path,resp.status_code,(_t.time()-t0)*1000)
    return resp
from app.p0_routes import router as _p0_router  # noqa: E402
app.include_router(_p0_router)
from app.ai_routes import router as _ai_router  # noqa: E402
app.include_router(_ai_router)
from app.family_ai_routes import router as _family_ai_router
from app.anvi_routes import router as _anvi_router  # noqa: E402
app.include_router(_family_ai_router)
app.include_router(_anvi_router)
from app.research_routes import router as _research_router  # noqa: E402
app.include_router(_research_router)
from app.push_routes import router as _push_router  # noqa: E402
app.include_router(_push_router)
from app.experience_routes import router as _exp_router  # noqa: E402
app.include_router(_exp_router)
from app.personal_routes import router as _personal_router  # noqa: E402
app.include_router(_personal_router)
from app.calendar_routes import router as _calendar_router  # noqa: E402
app.include_router(_calendar_router)
from app.final_routes import router as _final_router  # noqa: E402
app.include_router(_final_router)
from app.master_routes import router as _master_router  # noqa: E402
app.include_router(_master_router)

# --- Polished errors for the Living Family World -----------------------
# Every /world error is {error: {title, message, retry}} — never raw
# validation or exception text. Non-world routes keep FastAPI's
# existing error shape exactly.


def _world_error(status_code: int, title: str, message: str,
                 retry: bool = True) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"title": title, "message": message,
                           "retry": retry}},
    )


@app.exception_handler(world.WorldError)
def _world_error_handler(request: Request,
                         exc: world.WorldError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code,
                        content=exc.payload())


@app.exception_handler(emotion.EmotionError)
def _emotion_error_handler(request: Request,
                           exc: emotion.EmotionError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code,
                        content=exc.payload())


@app.exception_handler(RequestValidationError)
def _validation_error_handler(request: Request,
                              exc: RequestValidationError) -> JSONResponse:
    if request.url.path.startswith(("/world", "/emotion")):
        return _world_error(
            422, "Please check that and try again",
            "Something in that request was not quite right. "
            "Please check it and try again.")
    return JSONResponse(status_code=422,
                        content={"detail": jsonable_encoder(exc.errors())})


@app.exception_handler(StarletteHTTPException)
def _http_error_handler(request: Request,
                        exc: StarletteHTTPException) -> JSONResponse:
    if request.url.path.startswith(("/world", "/emotion")):
        titles = {401: "Please sign in again", 403: "Not available",
                  404: "Not found", 405: "Not available",
                  410: "No longer available"}
        return _world_error(
            exc.status_code,
            titles.get(exc.status_code, "Something went wrong"),
            "That could not be done just now. Please try again.",
            retry=exc.status_code not in (403, 404, 410))
    return JSONResponse(status_code=exc.status_code,
                        content={"detail": exc.detail},
                        headers=getattr(exc, "headers", None))


@app.exception_handler(Exception)
def _unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Never leak internals; log type+path only (no bodies/keys).
    print(f"unhandled {type(exc).__name__} {request.method} {request.url.path}")
    return JSONResponse(status_code=500, content={"error": {
        "title": "Something went wrong",
        "message": "Anvaya could not finish that just now. Nothing was sent — please try again.",
        "retry": True}, "live": False})

MAX_AUDIO_BYTES = 25 * 1024 * 1024


def _demo_fallback(error: str, message: str, status_code: int,
                   **extra) -> JSONResponse:
    """Clean JSON the frontend labels as demo fallback — never a raw 500,
    never a faked live result, never any key material."""
    return JSONResponse(
        status_code=status_code,
        content={"error": error, "demo_fallback": True,
                 "message": message, **extra},
    )


# --- Usage protection -------------------------------------------------
# In-memory only (single-process demo backend): a per-IP rate limit and
# a global daily cap on Sarvam-backed calls, so a shared demo link can
# never burn the developer's key. Counts only — no IPs are persisted,
# no request text or key material is stored or logged. The client IP
# comes from the socket, never from a spoofable X-Forwarded-For header.
# Calls on a user's own session key skip the daily cap (their quota,
# not the developer's) but keep the per-IP rate limit.
_usage_lock = threading.Lock()
_request_times: dict[str, deque] = defaultdict(deque)
_daily: dict[str, int] = {}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def reset_usage_limits() -> None:
    """Clear in-memory usage counters (used by tests)."""
    with _usage_lock:
        _request_times.clear(); _global_hits.clear()
        _daily.clear()
    _ratelimit.reset()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _check_usage(request: Request, count_daily: bool = True) -> JSONResponse | None:
    """Return a clean 429 demo_fallback when a limit is hit, else None.

    A request that passes is counted immediately, so failed upstream
    calls still count against the cap (they may still cost credits).
    """
    per_minute = _env_int("ANVAYA_RATE_LIMIT_PER_MINUTE", 30)
    daily_cap = _env_int("ANVAYA_DAILY_SARVAM_LIMIT", 300)
    ip = _client_ip(request)
    now = time.monotonic()
    today = datetime.now(timezone.utc).date().isoformat()
    with _usage_lock:
        times = _request_times[ip]
        while times and now - times[0] >= 60:
            times.popleft()
        if len(times) >= per_minute:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": "60"},
                content={
                    "error": "rate_limit_exceeded",
                    "category": "quota",
                    "demo_fallback": True,
                    "message": (
                        "That was a lot of requests in one minute. "
                        "Anvaya is resting in demo mode for a moment — "
                        "please try again shortly."
                    ),
                },
            )
        if count_daily and _daily.get(today, 0) >= daily_cap:
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": "3600"},
                content={
                    "error": "daily_limit_reached",
                    "category": "quota",
                    "demo_fallback": True,
                    "message": (
                        "Today's live Sarvam demo limit is reached, so "
                        "Anvaya stays in demo mode. Please try again "
                        "tomorrow."
                    ),
                },
            )
        times.append(now)
        if count_daily:
            _daily[today] = _daily.get(today, 0) + 1
    return None


# --- Access resolution --------------------------------------------------

@dataclass
class AccessContext:
    """Who pays for this request's Sarvam call, and in which mode."""

    mode: str  # "developer" | "free_preview"
    source: str | None  # "session" | "server" | None
    api_key: str | None
    scope: str | None  # session id | "env" | None (Free Preview)
    session_id: str | None = None
    free_preview: dict | None = None  # allowance after consuming an attempt


def _resolve_access(request: Request) -> AccessContext:
    """Session header first, then the server key, else Free Preview.

    An unknown or expired session id is simply ignored — it falls
    through to the server key / Free Preview, never an error that
    could leak whether a session exists.
    """
    session_id = request.headers.get(access.SESSION_HEADER)
    entry = access.get_session(session_id)
    if entry is not None:
        return AccessContext(
            mode="developer", source="session", api_key=entry.api_key,
            scope=session_id, session_id=session_id,
        )
    env_key = os.environ.get("SARVAM_API_KEY")
    if env_key:
        return AccessContext(
            mode="developer", source="server", api_key=env_key, scope="env",
        )
    return AccessContext(
        mode="free_preview", source=None, api_key=None, scope=None,
    )


def _begin_live(request: Request) -> tuple[AccessContext, JSONResponse | None]:
    """Gate one live Sarvam-backed call.

    Applies the rate/daily limits and, in Free Preview, consumes one
    attempt from the per-IP allowance. Exhausted Free Preview answers
    429 quota + unlock:true and Sarvam is never called.
    """
    ctx = _resolve_access(request)
    ip = _client_ip(request)
    if ctx.mode == "free_preview":
        allowance = access.free_preview_status(ip)
        if allowance["remaining"] <= 0:
            return ctx, _free_preview_exhausted(allowance)
    limited = _check_usage(request, count_daily=ctx.source != "session")
    if limited is not None:
        return ctx, limited
    if ctx.mode == "free_preview":
        ctx.free_preview = access.consume_free_preview(ip)
        if ctx.free_preview is None:  # lost a race for the last attempt
            return ctx, _free_preview_exhausted(access.free_preview_status(ip))
    return ctx, None


def _free_preview_exhausted(allowance: dict) -> JSONResponse:
    return _demo_fallback(
        "free_preview_exhausted",
        "Your Free Preview is finished for today. Connect your own "
        "Sarvam API key to unlock live Anvaya — it stays only in this "
        "session and is never saved.",
        429,
        category="quota",
        mode="free_preview",
        unlock=True,
        free_preview=allowance,
        free_remaining=0,
    )


# HTTP status per safe error category for live-call failures.
_CATEGORY_STATUS = {
    "invalid_key": 401,
    "quota": 429,
    "connection": 502,
    "service_unavailable": 503,
    "unsupported": 503,
    "malformed": 502,
    "not_configured": 503,
}


def _live_failure(ctx: AccessContext, feature: str, exc: BaseException,
                  error: str, message: str) -> JSONResponse:
    """Record the feature failure and answer a clean demo fallback.

    Only this feature is marked failed — the others stay usable.
    """
    category = categorize_sarvam_error(exc)
    if category == "unsupported":
        access.record_feature(ctx.scope, feature, "unavailable", category)
    elif ctx.scope is not None:
        access.record_feature(ctx.scope, feature, "failed", category)
    extra = {"category": category, "mode": ctx.mode}
    if ctx.free_preview is not None:
        extra["free_preview"] = ctx.free_preview
        extra["free_remaining"] = ctx.free_preview["remaining"]
        extra["unlock"] = ctx.free_preview["remaining"] <= 0
    return _demo_fallback(error, message, _CATEGORY_STATUS.get(category, 502),
                          **extra)


def _live_success(ctx: AccessContext, feature: str, result):
    """Mark the feature working; tag dict results with mode/allowance."""
    access.record_feature(ctx.scope, feature, "working", None)
    if isinstance(result, dict):
        result = {**result, "mode": ctx.mode}
        if ctx.free_preview is not None:
            result["free_preview"] = ctx.free_preview
            result["free_remaining"] = ctx.free_preview["remaining"]
    return result


# --- Health / catalogue -------------------------------------------------


@app.get("/")
def root() -> dict:
    return {"product": "Anvaya", "status": "ok",
            "message": "Anvaya backend is running. Open the family home:",
            "frontend": "https://saiscripts001.github.io/sarvam-telugu-voice/frontend/",
            "health": "/health"}


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    from fastapi.responses import Response
    return Response(status_code=204)


@app.get("/health")
def health(request: Request) -> dict:
    ctx = _resolve_access(request)
    configured = ctx.mode == "developer"
    return {
        "status": "ok",
        "product": "Anvaya",
        "team": "Team Anvaya",
        "sarvam_configured": configured, **_db.status(), **_storage.status(),
        # "demo" = no key, labelled demo fallbacks only.
        # "developer" = a session key or the server key is connected.
        "mode": "developer" if configured else "demo",
        "access_mode": ctx.mode,
        "products": products_status(configured=configured),
    }


@app.get("/products/status")
def get_products_status(request: Request) -> dict:
    ctx = _resolve_access(request)
    configured = ctx.mode == "developer"
    return {
        "mode": "developer" if configured else "demo",
        "access_mode": ctx.mode,
        "sarvam_configured": configured, **_db.status(), **_storage.status(),
        "products": products_status(configured=configured),
    }


@app.get("/languages")
def languages() -> dict:
    return {"languages": LANGUAGES}


@app.get("/questions/next")
def get_next_question(language_code: LanguageCode = "te-IN", index: int = 0) -> dict:
    return {
        "language_code": language_code,
        "question": next_question(language_code, index),
    }


# --- Access: connect / remove / status ----------------------------------
# Bodies are parsed by hand, not with a pydantic model: validation
# error responses echo the submitted input, and a submitted API key
# must never appear in any response.

_ACCESS_FAILURES = {
    "invalid_key": (
        401, "invalid_api_key",
        "That Sarvam API key was not accepted. Please check the key "
        "and try again — Anvaya stays in Free Preview meanwhile.",
    ),
    "quota": (
        429, "quota_exceeded",
        "That key has reached its Sarvam limit just now. Anvaya stays "
        "in Free Preview — please try again later.",
    ),
    "connection": (
        502, "connection_failed",
        "Anvaya could not reach Sarvam to check that key. Please check "
        "the connection and try again — Free Preview is still on.",
    ),
    "service_unavailable": (
        503, "service_unavailable",
        "Sarvam is unavailable just now, so the key could not be "
        "checked. Anvaya stays in Free Preview — please try again soon.",
    ),
}


def _access_payload(request: Request, ctx: AccessContext) -> dict:
    entry = access.get_session(ctx.session_id) if ctx.session_id else None
    return {
        "connected": ctx.mode == "developer",
        "provider": access.PROVIDER,
        "mode": ctx.mode,
        "source": ctx.source,
        # Only a session key is ever masked back; the server key's
        # last-4 is not disclosed to clients.
        "connected_at": entry.connected_at if entry else None,
        "masked_identifier": entry.masked_identifier if entry else None,
        "free_preview": access.free_preview_status(_client_ip(request)),
        "features": access.features_payload(ctx.scope, ctx.mode == "developer"),
    }


@app.post("/access/key")
async def connect_key(request: Request):
    """Validate a user-supplied Sarvam key and keep it session-only.

    Validation is one tiny Mayura translate using only that key. On
    success the key is stored in server memory under a random session
    id (returned once, sent back as X-Anvaya-Session) and expires
    after the session TTL. On failure nothing is stored and the error
    is a clean category — the key is never echoed or logged.
    """
    limited = _check_usage(request, count_daily=False)
    if limited is not None:
        return limited
    try:
        body = await request.json()
    except Exception:
        body = None
    api_key = body.get("api_key") if isinstance(body, dict) else None
    if (
        not isinstance(api_key, str)
        or not 8 <= len(api_key.strip()) <= 512
        or any(ch.isspace() for ch in api_key.strip())
    ):
        status, error, message = _ACCESS_FAILURES["invalid_key"]
        ctx = _resolve_access(request)
        return _demo_fallback(
            error, message, status,
            category="invalid_key", connected=False, mode=ctx.mode,
            free_preview=access.free_preview_status(_client_ip(request)),
        )
    api_key = api_key.strip()
    try:
        validate_api_key(api_key)
    except Exception as exc:  # category only — never the message/key
        category = categorize_sarvam_error(exc)
        if category not in _ACCESS_FAILURES:
            category = "service_unavailable"
        status, error, message = _ACCESS_FAILURES[category]
        ctx = _resolve_access(request)
        return _demo_fallback(
            error, message, status,
            category=category, connected=False, mode=ctx.mode,
            free_preview=access.free_preview_status(_client_ip(request)),
        )
    # Rotating keys: drop any previous session this client held.
    access.delete_session(request.headers.get(access.SESSION_HEADER))
    session_id, entry = access.create_session(api_key)
    # The validation translate just proved Mayura works on this key.
    access.record_feature(session_id, "mayura", "working", None)
    ctx = AccessContext(
        mode="developer", source="session", api_key=None,
        scope=session_id, session_id=session_id,
    )
    return {
        **_access_payload(request, ctx),
        "session_id": session_id,
        "expires_at": datetime.fromtimestamp(
            entry.expires_at, tz=timezone.utc).isoformat(),
        "expires_in_seconds": access.session_ttl_seconds(),
    }


@app.delete("/access/key")
def disconnect_key(request: Request) -> dict:
    """Remove the session key immediately; fall back to Free Preview
    (or to the developer server key where one is configured)."""
    access.delete_session(request.headers.get(access.SESSION_HEADER))
    ctx = _resolve_access(request)
    return _access_payload(request, ctx)


@app.get("/access/status")
def access_status(request: Request) -> dict:
    """Current mode, masked identity, Free Preview allowance, and
    feature-level status. Makes no live Sarvam call."""
    return _access_payload(request, _resolve_access(request))


@app.post("/access/test")
async def access_test(request: Request):
    """Developer-only tiny live test of one feature.

    Hidden (404) unless ANVAYA_DEV_TESTING=1. Returns feature, model,
    status, a safe error category and timing — never any secret, and
    never the generated content itself.
    """
    if os.environ.get("ANVAYA_DEV_TESTING") != "1":
        return _demo_fallback(
            "not_found", "That page is not available.", 404,
            category="unsupported",
        )
    try:
        body = await request.json()
    except Exception:
        body = None
    feature = body.get("feature") if isinstance(body, dict) else None
    spec = access.FEATURES.get(feature) if isinstance(feature, str) else None
    if spec is None:
        return _demo_fallback(
            "unknown_feature", "Please choose a feature to test.", 422,
            category="unsupported",
            features=sorted(access.FEATURES),
        )
    ctx = _resolve_access(request)
    base = {
        "feature": feature,
        "model": spec["model"],
        "implemented": spec["implemented"],
        "mode": ctx.mode,
    }
    if not spec["implemented"]:
        return {**base, "status": spec["idle_status"], "time_ms": 0,
                "error": None, "category": None, "note": spec["note"]}
    if feature in ("vision", "dictate", "own_voice"):
        # Honest: these need a real letter/audio sample; this endpoint
        # takes none — test them through their own flows instead.
        return {**base, "status": "not_tested", "time_ms": 0,
                "error": None, "category": None,
                "note": "Needs a real sample file; test through the "
                        "letter, long-story or own-voice flow instead."}
    if feature == "saaras":
        # Honest: a transcription test needs a real audio sample, and
        # this endpoint takes none — so Saaras stays not_tested here.
        return {**base, "status": "not_tested", "time_ms": 0,
                "error": None, "category": None,
                "note": "Needs a real audio sample; test Saaras through "
                        "the transcribe flow instead."}
    if ctx.api_key is None:
        return {**base, "status": "unavailable", "time_ms": 0,
                "error": "No Sarvam key is connected.",
                "category": "not_configured",
                "note": "Connect a session key (or set the server key) "
                        "before running live feature tests."}
    limited = _check_usage(request, count_daily=ctx.source != "session")
    if limited is not None:
        return limited
    started = time.perf_counter()
    try:
        if feature == "mayura":
            translate_with_mayura("Hello", "en-IN", "te-IN",
                                  api_key=ctx.api_key)
        elif feature == "companion":
            companion_chat(
                [{"role": "user", "content": "Hello"}],
                "en-IN", None, api_key=ctx.api_key,
            )
        elif feature == "bulbul":
            audio = read_aloud_with_bulbul("Hello", "en-IN",
                                           api_key=ctx.api_key)
            if not audio:
                raise RuntimeError("Bulbul returned no audio")
    except Exception as exc:
        category = categorize_sarvam_error(exc)
        access.record_feature(ctx.scope, feature, "failed", category)
        return {**base, "status": "failed",
                "time_ms": round((time.perf_counter() - started) * 1000),
                "error": "The live test failed; see category.",
                "category": category, "note": spec["note"]}
    access.record_feature(ctx.scope, feature, "working", None)
    return {**base, "status": "working",
            "time_ms": round((time.perf_counter() - started) * 1000),
            "error": None, "category": None, "note": spec["note"]}


# --- Live Sarvam endpoints ----------------------------------------------


async def _transcribe(request: Request, audio: UploadFile,
                      language_code: str, consent_confirmed: bool):
    """Shared Saaras logic for /stories/transcribe and /transcribe."""
    if not consent_confirmed:
        raise HTTPException(status_code=403, detail="Consent is required before transcription")
    if language_code != "unknown" and language_code not in LANGUAGES:
        raise HTTPException(status_code=422, detail="That language is not supported yet.")
    audio_bytes = await audio.read(MAX_AUDIO_BYTES + 1)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="The recording was empty. Please try again.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=413,
            detail="That recording is too long. Please keep it under a few minutes.",
        )
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = transcribe_with_saaras(
            audio_bytes, audio.filename or "story.wav", language_code,
            api_key=ctx.api_key,
        )
    except SarvamNotConfigured as exc:
        return _live_failure(
            ctx, "saaras", exc, "sarvam_not_configured",
            "Live listening is not switched on yet. Your recording stays with you — please type the words for now.",
        )
    except Exception as exc:
        return _live_failure(
            ctx, "saaras", exc, "sarvam_unavailable",
            "We could not hear that clearly. Please try again closer to the phone.",
        )
    return _live_success(ctx, "saaras", result)


@app.post("/stories/transcribe")
async def transcribe_story(
    request: Request,
    audio: UploadFile = File(...),
    language_code: str = Form("unknown"),
    consent_confirmed: bool = Form(...),
):
    return await _transcribe(request, audio, language_code, consent_confirmed)


@app.post("/transcribe")
async def transcribe_alias(
    request: Request,
    audio: UploadFile = File(...),
    language_code: str = Form("unknown"),
    consent_confirmed: bool = Form(...),
):
    """Short alias of /stories/transcribe — same consent requirement."""
    return await _transcribe(request, audio, language_code, consent_confirmed)


@app.post("/stories/extract")
def extract_story(payload: ExtractRequest, request: Request):
    # Consent is enforced by the model: consent_confirmed must be true.
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = extract_memory_with_sarvam_llm(
            payload.transcript,
            payload.language_code,
            payload.family_member,
            api_key=ctx.api_key,
        )
    except SarvamNotConfigured as exc:
        return _live_failure(
            ctx, "companion", exc, "sarvam_not_configured",
            "Live understanding is not switched on yet, so Anvaya kept a demo memory on this device only.",
        )
    except Exception as exc:
        return _live_failure(
            ctx, "companion", exc, "sarvam_unavailable",
            "Anvaya could not understand that just now, so it kept a demo memory on this device only.",
        )
    return _live_success(ctx, "companion", result)


@app.post("/stories", status_code=201)
def create_story(payload: StoryCreate):
    # Consent is enforced by the model: consent_confirmed must be true.
    return save_story(payload)


@app.get("/stories")
def get_stories():
    return {"stories": list_stories()}


def _speak(request: Request, text: str, language_code: str):
    """Shared Bulbul logic for /stories/read-aloud and /speak."""
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        audio = read_aloud_with_bulbul(text, language_code, api_key=ctx.api_key)
    except SarvamLanguageUnsupported as exc:
        # Bulbul has no Urdu voice today (Sarvam docs, checked 26 Dec 2026).
        # The browser voice reads it instead, labelled as demo in the UI.
        return _live_failure(
            ctx, "bulbul", exc, "language_not_supported_by_sarvam_tts",
            "Live read-aloud is not available in this language yet. The browser voice will read it as a demo.",
        )
    except SarvamNotConfigured as exc:
        return _live_failure(
            ctx, "bulbul", exc, "sarvam_not_configured",
            "Live read-aloud is not switched on yet. The browser voice will read it as a demo.",
        )
    except Exception as exc:
        return _live_failure(
            ctx, "bulbul", exc, "sarvam_unavailable",
            "Read-aloud could not be prepared just now. The browser voice will read it as a demo.",
        )
    _live_success(ctx, "bulbul", None)
    headers = {"X-Anvaya-Mode": ctx.mode}
    if ctx.free_preview is not None:
        headers["X-Anvaya-Free-Remaining"] = str(ctx.free_preview["remaining"])
    return Response(content=audio, media_type="audio/wav", headers=headers)


@app.post("/stories/read-aloud")
def read_aloud(payload: ReadAloudRequest, request: Request):
    return _speak(request, payload.text, payload.language_code)


@app.post("/speak")
def speak(payload: SpeakRequest, request: Request):
    """Short alias of /stories/read-aloud (Bulbul audio/wav)."""
    return _speak(request, payload.text, payload.language_code)


@app.post("/translate")
def translate(payload: TranslateRequest, request: Request):
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = translate_with_mayura(
            payload.text,
            payload.source_language_code,
            payload.target_language_code,
            api_key=ctx.api_key,
        )
    except SarvamNotConfigured as exc:
        return _live_failure(
            ctx, "mayura", exc, "sarvam_not_configured",
            "Live translation is not switched on yet, so Anvaya kept your words as they are in demo mode.",
        )
    except Exception as exc:
        return _live_failure(
            ctx, "mayura", exc, "sarvam_unavailable",
            "Translation could not be prepared just now. Your words are unchanged — please try again.",
        )
    return _live_success(ctx, "mayura", result)


@app.post("/companion/chat")
def companion(payload: CompanionChatRequest, request: Request):
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = companion_chat(
            [message.model_dump() for message in payload.messages],
            payload.language_code,
            payload.context,
            purpose=payload.purpose,
            api_key=ctx.api_key,
        )
    except SarvamNotConfigured as exc:
        return _live_failure(
            ctx, "companion", exc, "sarvam_not_configured",
            "The live Companion is not switched on yet. Anvaya's demo companion will keep you company instead.",
        )
    except Exception as exc:
        return _live_failure(
            ctx, "companion", exc, "sarvam_unavailable",
            "The Companion could not reply just now. Please try again in a moment.",
        )
    return _live_success(ctx, "companion", result)


# --- Vision / Dictate / Batch / Own Voice ------------------------------
# Consent first, session key or server key, labelled demo fallback in
# Free Preview. Voice Agents stay upcoming (setup-gated) — no endpoint
# here pretends to place a family call.

async def _read_upload(file: UploadFile, max_bytes: int) -> bytes:
    data = await file.read(max_bytes + 1)
    if not data:
        raise HTTPException(status_code=400,
                            detail="That file was empty. Please try again.")
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail="That file is too large. Please choose a smaller one.")
    return data


def _require_consent(consent_confirmed: bool) -> None:
    if not consent_confirmed:
        raise HTTPException(
            status_code=403,
            detail="Consent is required before Anvaya uses this.")


@app.post("/vision/read")
async def vision_read(
    request: Request,
    file: UploadFile = File(...),
    language_code: str = Form("en-IN"),
    consent_confirmed: bool = Form(...),
):
    """Read a family letter/photo/PDF aloud-ready text (async job)."""
    _require_consent(consent_confirmed)
    if language_code not in LANGUAGES:
        raise HTTPException(status_code=422,
                            detail="That language is not supported yet.")
    data = await _read_upload(file, 25 * 1024 * 1024)
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = read_letter_with_vision(
            data, file.filename or "letter.jpg", language_code,
            api_key=ctx.api_key)
    except Exception as exc:
        return _live_failure(
            ctx, "vision", exc, "vision_unavailable",
            "Anvaya could not read that letter just now. "
            "Your photo stays with you — please try a clearer one.")
    return _live_success(ctx, "vision", {**result, "live": True})


@app.post("/dictate")
async def dictate(
    request: Request,
    file: UploadFile = File(...),
    language_code: str = Form("en-IN"),
    long_form: bool = Form(False),
    consent_confirmed: bool = Form(...),
):
    """Finished text from a spoken story (clip, or job when long)."""
    _require_consent(consent_confirmed)
    if language_code not in LANGUAGES:
        raise HTTPException(status_code=422,
                            detail="That language is not supported yet.")
    data = await _read_upload(file, 100 * 1024 * 1024)
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = dictate_audio(
            data, file.filename or "story.webm", language_code,
            api_key=ctx.api_key, long_form=long_form)
    except Exception as exc:
        return _live_failure(
            ctx, "dictate", exc, "dictate_unavailable",
            "Anvaya could not finish that story just now. "
            "Your recording stays with you — please try again.")
    return _live_success(ctx, "dictate", {**result, "live": True})


@app.post("/batch/transcribe")
async def batch_transcribe_endpoint(
    request: Request,
    file: UploadFile = File(...),
    language_code: str = Form("unknown"),
    consent_confirmed: bool = Form(...),
):
    """Long-story batch transcription (up to hours, job flow)."""
    _require_consent(consent_confirmed)
    if language_code != "unknown" and language_code not in LANGUAGES:
        raise HTTPException(status_code=422,
                            detail="That language is not supported yet.")
    data = await _read_upload(file, 100 * 1024 * 1024)
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = batch_transcribe(
            data, file.filename or "story.webm", language_code,
            api_key=ctx.api_key)
    except Exception as exc:
        return _live_failure(
            ctx, "saaras", exc, "batch_unavailable",
            "Anvaya could not transcribe that long story just now. "
            "Your recording stays with you — please try again.")
    return _live_success(ctx, "saaras", {**result, "live": True})


@app.post("/voices/create")
async def voices_create(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form("My voice"),
    language_code: str = Form("en-IN"),
    consent_confirmed: bool = Form(...),
):
    """Create a consented own voice (beta). Consent is mandatory."""
    _require_consent(consent_confirmed)
    if language_code not in LANGUAGES:
        raise HTTPException(status_code=422,
                            detail="That language is not supported yet.")
    data = await _read_upload(file, 50 * 1024 * 1024)
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = create_own_voice(
            data, file.filename or "voice.wav", name, language_code,
            api_key=ctx.api_key)
    except SarvamLanguageUnsupported as exc:
        return _live_failure(
            ctx, "own_voice", exc, "language_not_supported_by_own_voice",
            "Your own voice cannot speak Urdu yet. "
            "The browser voice will read it as a demo.")
    except Exception as exc:
        return _live_failure(
            ctx, "own_voice", exc, "own_voice_unavailable",
            "Anvaya could not create your voice just now. "
            "Nothing was saved — please try a clearer 10–15 second clip.")
    return _live_success(ctx, "own_voice", {**result, "live": True})


@app.post("/voices/clone")
async def voices_clone(request: Request):
    """Preview speech in a consented own voice. Body parsed by hand."""
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        body = {}
    voice_id = str(body.get("voice_id") or "")
    text = str(body.get("text") or "")
    language_code = str(body.get("language_code") or "en-IN")
    if not voice_id or not text or language_code not in LANGUAGES:
        raise HTTPException(status_code=422,
                            detail="A voice, some words and a language are needed.")
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        audio = speak_own_voice(voice_id, text, language_code,
                                api_key=ctx.api_key)
    except SarvamLanguageUnsupported as exc:
        return _live_failure(
            ctx, "own_voice", exc, "language_not_supported_by_own_voice",
            "Your own voice cannot speak Urdu yet. "
            "The browser voice will read it as a demo.")
    except Exception as exc:
        return _live_failure(
            ctx, "own_voice", exc, "own_voice_unavailable",
            "Anvaya could not speak in your voice just now. "
            "Your words are safe — please try again.")
    _live_success(ctx, "own_voice", None)
    return Response(content=audio, media_type="audio/wav",
                    headers={"X-Anvaya-Mode": ctx.mode})


@app.delete("/voices/{voice_id}")
def voices_delete(voice_id: str, request: Request):
    """Delete a saved own voice immediately (frees the workspace slot)."""
    ctx, blocked = _begin_live(request)
    if blocked is not None:
        return blocked
    try:
        result = delete_own_voice(voice_id, api_key=ctx.api_key)
    except Exception as exc:
        return _live_failure(
            ctx, "own_voice", exc, "own_voice_delete_unavailable",
            "Anvaya could not delete that voice just now. "
            "Please try again in a little while.")
    return _live_success(ctx, "own_voice", {**result, "live": True})


# --- Entire Family Connection Architecture (demo) -----------------------
# In-memory fictional demo store (see app.services.family): every
# member matters equally, circles are optional with independent
# visibility, private items are never visible to others or circles,
# and sharing always carries owner / approved recipients / scope /
# purpose and can be revoked by the owner at any time. No Sarvam
# call, no key and no persisted data is involved in these endpoints.


def _family_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except family.FamilyError as exc:
        raise HTTPException(status_code=exc.status_code,
                            detail=exc.detail) from exc


@app.get("/family")
def family_overview() -> dict:
    return family.overview()


@app.get("/family/members")
def family_members() -> dict:
    return {"demo": True, "demo_note": family.DEMO_NOTE,
            "principle": family.PRINCIPLE,
            "members": family.list_members()}


@app.post("/family/members", status_code=201)
def family_create_member(payload: family.MemberCreate) -> dict:
    return _family_call(family.create_member, payload)


@app.get("/family/members/{member_id}")
def family_member(member_id: str) -> dict:
    return _family_call(family.get_member, member_id)


@app.get("/family/relationships")
def family_relationships(member_id: str | None = None) -> dict:
    return {"demo": True,
            "relationships": _family_call(
                family.list_relationships, member_id)}


@app.post("/family/relationships", status_code=201)
def family_create_relationship(
        payload: family.RelationshipCreate) -> dict:
    return _family_call(family.create_relationship, payload)


@app.get("/family/circles")
def family_circles(viewer_id: str | None = None) -> dict:
    return {"demo": True, "circles_are_optional": True,
            "circles": _family_call(family.list_circles, viewer_id)}


@app.post("/family/circles", status_code=201)
def family_create_circle(payload: family.CircleCreate) -> dict:
    return _family_call(family.create_circle, payload)


@app.get("/family/circles/{circle_id}")
def family_circle(circle_id: str,
                  viewer_id: str | None = None) -> dict:
    return _family_call(family.get_circle, circle_id, viewer_id)


@app.post("/family/circles/{circle_id}/members")
def family_add_circle_member(
        circle_id: str, payload: family.CircleMemberAdd) -> dict:
    return _family_call(family.add_circle_member, circle_id, payload)


@app.get("/family/capabilities")
def family_capabilities() -> dict:
    return {"demo": True, "principle": family.PRINCIPLE,
            "capabilities": family.list_capabilities()}


@app.get("/family/items")
def family_items(viewer_id: str,
                 context: str | None = None) -> dict:
    return {"demo": True, "viewer_id": viewer_id, "context": context,
            "items": _family_call(family.list_items, viewer_id,
                                  context)}


@app.post("/family/items", status_code=201)
def family_create_item(payload: family.ItemCreate) -> dict:
    return _family_call(family.create_item, payload)


@app.get("/family/items/{item_id}")
def family_item(item_id: str, viewer_id: str) -> dict:
    return _family_call(family.get_item, item_id, viewer_id)


@app.post("/family/items/{item_id}/share")
def family_share_item(item_id: str,
                      payload: family.ItemShare) -> dict:
    return _family_call(family.share_item, item_id, payload)


@app.post("/family/items/{item_id}/revoke")
def family_revoke_item(item_id: str,
                       payload: family.ItemRevoke) -> dict:
    return _family_call(family.revoke_item, item_id, payload)


@app.get("/family/context/{member_id}")
def family_context(member_id: str) -> dict:
    return _family_call(family.member_context, member_id)


@app.get("/family/companion/suggestions")
def family_companion_suggestions(member_id: str = "sai") -> dict:
    return _family_call(family.companion_suggestions, member_id)


# --- Living Family World (demo identity) -------------------------------
# Persistent-ish demo identity (see app.services.world): in-memory +
# backend/data/world_demo.json, clearly labelled demo everywhere.
# Invitations (code / WhatsApp link / QR payload, revocable,
# expiring), session restore / lock / sign out, shared-device
# profiles (name / relationship / avatar initial only), demo-
# verification profile switching that locks the previous session,
# personalisation preferences, permission-aware universal search
# (Telugu + English, private items only for their owner), demo
# devices and a privacy summary. Bodies are parsed by hand so every
# error stays polished {error: {title, message, retry}} JSON.


async def _world_body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        body = None
    if body is None:
        return {}
    if not isinstance(body, dict):
        raise world.WorldError(
            422, "Please check that and try again",
            "Something in that request was not quite right. "
            "Please check it and try again.")
    return body


def _world_token(request: Request, body: dict | None = None) -> str:
    body = body or {}
    for field in ("session_token", "token", "previous_session_token",
                  "current_session_token"):
        value = body.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    header = request.headers.get("X-World-Session")
    if header and header.strip():
        return header.strip()
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


@app.get("/world")
def world_overview() -> dict:
    return world.overview()


@app.post("/world/families", status_code=201)
async def world_create_family(request: Request) -> dict:
    return world.create_family(await _world_body(request))


@app.post("/world/invitations", status_code=201)
async def world_create_invitation(request: Request) -> dict:
    return world.create_invitation(await _world_body(request))


@app.post("/world/invitations/{code}/revoke")
async def world_revoke_invitation(code: str, request: Request) -> dict:
    return world.revoke_invitation(code, await _world_body(request))


@app.post("/world/join", status_code=201)
async def world_join(request: Request) -> dict:
    return world.join_family(await _world_body(request))


@app.get("/world/session/{token}")
def world_restore_session(token: str) -> dict:
    return world.restore_session(token)


@app.post("/world/lock")
async def world_lock(request: Request) -> dict:
    body = await _world_body(request)
    return world.lock_session(_world_token(request, body))


@app.post("/world/signout")
async def world_signout(request: Request) -> dict:
    body = await _world_body(request)
    return world.signout_session(_world_token(request, body))


@app.get("/world/families/{family_id}/profiles")
def world_family_profiles(family_id: str) -> dict:
    return world.family_profiles(family_id)


@app.post("/world/switch")
async def world_switch(request: Request) -> dict:
    body = await _world_body(request)
    return world.switch_profile(body, _world_token(request, body))


@app.get("/world/members/{member_id}/preferences")
def world_get_preferences(member_id: str) -> dict:
    return world.get_preferences(member_id)


@app.put("/world/members/{member_id}/preferences")
async def world_update_preferences(member_id: str,
                                   request: Request) -> dict:
    return world.update_preferences(member_id,
                                    await _world_body(request))


@app.get("/world/search")
def world_search(q: str = "", member_id: str | None = None,
                 viewer_id: str | None = None,
                 type: str | None = None,
                 date_from: str | None = None,
                 date_to: str | None = None) -> dict:
    return world.search(q=q, member_id=member_id or viewer_id,
                        type_=type, date_from=date_from,
                        date_to=date_to)


@app.get("/world/members/{member_id}/devices")
def world_list_devices(member_id: str, request: Request,
                       session_token: str | None = None) -> dict:
    return world.list_devices(
        member_id, session_token or _world_token(request))


@app.post("/world/devices/{device_id}/revoke")
async def world_revoke_device(device_id: str,
                              request: Request) -> dict:
    return world.revoke_device(device_id, await _world_body(request))


@app.get("/world/members/{member_id}/privacy-summary")
def world_privacy_summary(member_id: str) -> dict:
    return world.privacy_summary(member_id)


@app.get("/world/privacy-summary")
def world_privacy_summary_alias(member_id: str) -> dict:
    return world.privacy_summary(member_id)


# --- Emotional upgrade (demo) ------------------------------------------
# In-memory, demo-labelled emotional store (see
# app.services.emotion): A Voice from Home, Remember Us?, Things I
# Never Said, One Question Between Generations, traditions, same-
# moment activities, voluntary missions, family conversations,
# presence profiles, personalisation and journeys 1-4. Private items
# are owner-only with an identical polished 404 for missing and
# not-visible items; sharing always carries owner / recipients /
# scope / purpose and is revocable; there is no guilt, ranking,
# delivery/read receipt or faked live presence anywhere.
#
# Sarvam is used only through the existing adapters above, and only
# when the caller explicitly asks for a translation
# (request_translation: true with a target_language_code) and a key
# is connected. Otherwise translation is labelled demo/unavailable
# and the original words stand unchanged — never fabricated. Bodies
# are parsed by hand so every error stays polished JSON and no key
# material can be echoed.


async def _emotion_body(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception:
        body = None
    return emotion.clean_body(body)


def _emotion_translation(request: Request, body: dict) -> dict | None:
    """Finished translation result for the emotion service, or None.

    Live only via the existing Mayura adapter on a connected key;
    any failure becomes a labelled demo entry with a safe category
    only — never raw provider error text, never a faked translation.
    """
    if body.get("request_translation") is not True:
        return None
    target = body.get("target_language_code") \
        or body.get("target_language")
    text = next((body[field] for field in
                 ("original_text", "text", "body", "transcript",
                  "answer")
                 if isinstance(body.get(field), str)
                 and body[field].strip()), None)
    if not isinstance(target, str) or target not in LANGUAGES \
            or text is None:
        return None  # the service then asks for the translation
    source = body.get("language_code") or body.get("language") \
        or body.get("source_language_code") or "en-IN"
    if source not in LANGUAGES or source == target:
        return {"translated_text": None,
                "target_language_code": target,
                "status": "demo_unavailable", "live": False,
                "model": None,
                "note": "Demo mode: no live translation was made, "
                        "so the original words stand as they are."}
    ctx = _resolve_access(request)
    if ctx.api_key is None:
        return {"translated_text": None,
                "target_language_code": target,
                "status": "demo_unavailable", "live": False,
                "model": None,
                "note": "Demo mode: connect a Sarvam key for live "
                        "translation. The original words stand as "
                        "they are."}
    if _check_usage(request,
                    count_daily=ctx.source != "session") is not None:
        return {"translated_text": None,
                "target_language_code": target,
                "status": "demo_unavailable", "live": False,
                "model": None, "category": "quota",
                "note": "Live translation is resting just now, so "
                        "the original words stand as they are."}
    try:
        result = translate_with_mayura(text, source, target,
                                       api_key=ctx.api_key)
    except Exception as exc:  # category only — never the message
        category = categorize_sarvam_error(exc)
        access.record_feature(ctx.scope, "mayura", "failed", category)
        return {"translated_text": None,
                "target_language_code": target,
                "status": "demo_unavailable", "live": False,
                "model": None, "category": category,
                "note": "Live translation could not be prepared "
                        "just now, so the original words stand "
                        "as they are."}
    access.record_feature(ctx.scope, "mayura", "working", None)
    return {"translated_text": result["translated_text"],
            "target_language_code": target,
            "status": "live", "live": True,
            "model": result.get("model"),
            "note": "Live translation; the original words above "
                    "are unchanged."}


@app.get("/emotion")
def emotion_overview() -> dict:
    return emotion.overview()


@app.get("/emotion/journeys")
def emotion_journeys() -> dict:
    return emotion.list_journeys()


@app.get("/emotion/journeys/{journey_id}")
def emotion_journey(journey_id: str) -> dict:
    return emotion.get_journey(journey_id)


@app.get("/emotion/members")
def emotion_members() -> dict:
    return emotion.list_presence_profiles()


@app.get("/emotion/members/{member_id}/presence")
def emotion_get_presence(member_id: str) -> dict:
    return emotion.get_presence(member_id)


@app.put("/emotion/members/{member_id}/presence")
async def emotion_update_presence(member_id: str,
                                  request: Request) -> dict:
    return emotion.update_presence(member_id,
                                   await _emotion_body(request))


@app.get("/emotion/circles")
def emotion_circles(viewer_id: str | None = None) -> dict:
    return emotion.list_circles(viewer_id)


@app.get("/emotion/members/{member_id}/personalization")
def emotion_get_personalization(member_id: str) -> dict:
    return emotion.get_personalization(member_id)


@app.post("/emotion/members/{member_id}/personalization/preview")
async def emotion_preview_personalization(member_id: str,
                                          request: Request) -> dict:
    return emotion.preview_personalization(
        member_id, await _emotion_body(request))


@app.put("/emotion/members/{member_id}/personalization")
async def emotion_update_personalization(member_id: str,
                                         request: Request) -> dict:
    return emotion.update_personalization(
        member_id, await _emotion_body(request))


# A Voice from Home + collections

@app.get("/emotion/voice-from-home")
def emotion_list_voice(viewer_id: str,
                       collection_id: str | None = None) -> dict:
    return emotion.list_voice_messages(viewer_id, collection_id)


@app.post("/emotion/voice-from-home", status_code=201)
async def emotion_create_voice(request: Request) -> dict:
    body = await _emotion_body(request)
    return emotion.create_voice_message(
        body, translation=_emotion_translation(request, body))


@app.get("/emotion/voice-from-home/{message_id}")
def emotion_get_voice(message_id: str, viewer_id: str) -> dict:
    return emotion.get_voice_message(message_id, viewer_id)


@app.post("/emotion/voice-from-home/{message_id}/reply")
async def emotion_reply_voice(message_id: str,
                              request: Request) -> dict:
    return emotion.reply_to_voice_message(
        message_id, await _emotion_body(request))


@app.post("/emotion/voice-from-home/{message_id}/translations")
async def emotion_translate_voice(message_id: str,
                                  request: Request) -> dict:
    body = await _emotion_body(request)
    return emotion.add_voice_translation(
        message_id, body,
        translation=_emotion_translation(request, body))


@app.delete("/emotion/voice-from-home/{message_id}")
def emotion_delete_voice(message_id: str, owner_id: str) -> dict:
    return emotion.delete_voice_message(message_id, owner_id)


@app.get("/emotion/collections")
def emotion_list_collections(viewer_id: str) -> dict:
    return emotion.list_collections(viewer_id)


@app.post("/emotion/collections", status_code=201)
async def emotion_create_collection(request: Request) -> dict:
    return emotion.create_collection(await _emotion_body(request))


@app.get("/emotion/collections/{collection_id}")
def emotion_get_collection(collection_id: str,
                           viewer_id: str) -> dict:
    return emotion.get_collection(collection_id, viewer_id)


@app.post("/emotion/collections/{collection_id}/messages")
async def emotion_add_to_collection(collection_id: str,
                                    request: Request) -> dict:
    return emotion.add_to_collection(
        collection_id, await _emotion_body(request))


# Remember Us?

@app.get("/emotion/memories")
def emotion_list_memories(viewer_id: str) -> dict:
    return emotion.list_memories(viewer_id)


@app.get("/emotion/remember-us")
def emotion_remember_us(viewer_id: str) -> dict:
    return emotion.list_memories(viewer_id)


@app.post("/emotion/memories", status_code=201)
async def emotion_create_memory(request: Request) -> dict:
    return emotion.create_memory(await _emotion_body(request))


@app.get("/emotion/memories/{memory_id}")
def emotion_get_memory(memory_id: str, viewer_id: str) -> dict:
    return emotion.get_memory(memory_id, viewer_id)


@app.post("/emotion/memories/{memory_id}/versions", status_code=201)
async def emotion_add_memory_version(memory_id: str,
                                     request: Request) -> dict:
    return emotion.add_memory_version(
        memory_id, await _emotion_body(request))


@app.post("/emotion/memories/{memory_id}/versions/{version_id}/approve")
async def emotion_approve_memory_version(memory_id: str,
                                         version_id: str,
                                         request: Request) -> dict:
    return emotion.decide_memory_version(
        memory_id, version_id, await _emotion_body(request),
        approve=True)


@app.post("/emotion/memories/{memory_id}/versions/{version_id}/decline")
async def emotion_decline_memory_version(memory_id: str,
                                         version_id: str,
                                         request: Request) -> dict:
    return emotion.decide_memory_version(
        memory_id, version_id, await _emotion_body(request),
        approve=False)


@app.get("/emotion/memories/{memory_id}/questions")
def emotion_memory_questions(memory_id: str,
                             viewer_id: str) -> dict:
    return emotion.memory_questions(memory_id, viewer_id)


# Things I Never Said

@app.get("/emotion/never-said")
def emotion_list_drafts(owner_id: str) -> dict:
    return emotion.list_drafts(owner_id)


@app.post("/emotion/never-said", status_code=201)
async def emotion_create_draft(request: Request) -> dict:
    return emotion.create_draft(await _emotion_body(request))


@app.get("/emotion/never-said/{draft_id}")
def emotion_get_draft(draft_id: str, viewer_id: str) -> dict:
    return emotion.get_draft(draft_id, viewer_id)


@app.put("/emotion/never-said/{draft_id}")
async def emotion_update_draft(draft_id: str,
                               request: Request) -> dict:
    return emotion.update_draft(draft_id,
                                await _emotion_body(request))


@app.post("/emotion/never-said/{draft_id}/send")
async def emotion_send_draft(draft_id: str,
                             request: Request) -> dict:
    return emotion.send_draft(draft_id,
                              await _emotion_body(request))


@app.delete("/emotion/never-said/{draft_id}")
def emotion_delete_draft(draft_id: str, owner_id: str) -> dict:
    return emotion.delete_draft(draft_id, owner_id)


# One Question Between Generations + time machine

@app.get("/emotion/generation-questions")
def emotion_list_generation(viewer_id: str) -> dict:
    return emotion.list_generation_questions(viewer_id)


@app.post("/emotion/generation-questions", status_code=201)
async def emotion_create_generation(request: Request) -> dict:
    return emotion.create_generation_question(
        await _emotion_body(request))


@app.get("/emotion/generation-questions/{question_id}")
def emotion_get_generation(question_id: str,
                           viewer_id: str) -> dict:
    return emotion.get_generation_question(question_id, viewer_id)


@app.post("/emotion/generation-questions/{question_id}/answer")
async def emotion_answer_generation(question_id: str,
                                    request: Request) -> dict:
    body = await _emotion_body(request)
    return emotion.answer_generation_question(
        question_id, body,
        translation=_emotion_translation(request, body))


@app.post(
    "/emotion/generation-questions/{question_id}/approve-time-machine")
async def emotion_approve_time_machine(question_id: str,
                                       request: Request) -> dict:
    return emotion.decide_time_machine(
        question_id, await _emotion_body(request), approve=True)


@app.post(
    "/emotion/generation-questions/{question_id}/keep-between-us")
async def emotion_keep_between_us(question_id: str,
                                  request: Request) -> dict:
    return emotion.decide_time_machine(
        question_id, await _emotion_body(request), approve=False)


@app.get("/emotion/time-machine")
def emotion_time_machine(viewer_id: str) -> dict:
    return emotion.list_time_machine(viewer_id)


# Our Little Traditions

@app.get("/emotion/traditions")
def emotion_list_traditions(viewer_id: str) -> dict:
    return emotion.list_traditions(viewer_id)


@app.post("/emotion/traditions", status_code=201)
async def emotion_create_tradition(request: Request) -> dict:
    return emotion.create_tradition(await _emotion_body(request))


@app.get("/emotion/traditions/{tradition_id}")
def emotion_get_tradition(tradition_id: str,
                          viewer_id: str) -> dict:
    return emotion.get_tradition(tradition_id, viewer_id)


@app.post("/emotion/traditions/{tradition_id}/contributions",
          status_code=201)
async def emotion_add_contribution(tradition_id: str,
                                   request: Request) -> dict:
    return emotion.add_tradition_contribution(
        tradition_id, await _emotion_body(request))


@app.post(
    "/emotion/traditions/{tradition_id}/contributions/"
    "{contribution_id}/approve")
async def emotion_approve_contribution(tradition_id: str,
                                       contribution_id: str,
                                       request: Request) -> dict:
    return emotion.approve_tradition_contribution(
        tradition_id, contribution_id,
        await _emotion_body(request))


# Same Moment Together + voluntary missions

@app.get("/emotion/same-moment")
def emotion_list_activities(viewer_id: str) -> dict:
    return emotion.list_activities(viewer_id)


@app.post("/emotion/same-moment", status_code=201)
async def emotion_create_activity(request: Request) -> dict:
    return emotion.create_activity(await _emotion_body(request))


@app.get("/emotion/same-moment/{activity_id}")
def emotion_get_activity(activity_id: str,
                         viewer_id: str) -> dict:
    return emotion.get_activity(activity_id, viewer_id)


@app.post("/emotion/same-moment/{activity_id}/respond")
async def emotion_respond_activity(activity_id: str,
                                   request: Request) -> dict:
    return emotion.respond_to_activity(
        activity_id, await _emotion_body(request))


@app.get("/emotion/missions")
def emotion_list_missions(viewer_id: str) -> dict:
    return emotion.list_missions(viewer_id)


@app.post("/emotion/missions", status_code=201)
async def emotion_create_mission(request: Request) -> dict:
    return emotion.create_mission(await _emotion_body(request))


@app.get("/emotion/missions/{mission_id}")
def emotion_get_mission(mission_id: str, viewer_id: str) -> dict:
    return emotion.get_mission(mission_id, viewer_id)


@app.post("/emotion/missions/{mission_id}/join")
async def emotion_join_mission(mission_id: str,
                               request: Request) -> dict:
    return emotion.join_mission(mission_id,
                                await _emotion_body(request))


@app.post("/emotion/missions/{mission_id}/leave")
async def emotion_leave_mission(mission_id: str,
                                request: Request) -> dict:
    return emotion.leave_mission(mission_id,
                                 await _emotion_body(request))


@app.post("/emotion/missions/{mission_id}/done")
async def emotion_done_mission(mission_id: str,
                               request: Request) -> dict:
    return emotion.done_mission(mission_id,
                                await _emotion_body(request))


# Family conversations + search

@app.get("/emotion/conversations")
def emotion_list_conversations(viewer_id: str) -> dict:
    return emotion.list_conversations(viewer_id)


@app.post("/emotion/conversations", status_code=201)
async def emotion_create_conversation(request: Request) -> dict:
    return emotion.create_conversation(
        await _emotion_body(request))


@app.get("/emotion/conversations/{conversation_id}")
def emotion_get_conversation(conversation_id: str,
                             viewer_id: str) -> dict:
    return emotion.get_conversation(conversation_id, viewer_id)


@app.post("/emotion/conversations/{conversation_id}/messages",
          status_code=201)
async def emotion_add_message(conversation_id: str,
                              request: Request) -> dict:
    body = await _emotion_body(request)
    return emotion.add_conversation_message(
        conversation_id, body,
        translation=_emotion_translation(request, body))


@app.post(
    "/emotion/conversations/{conversation_id}/messages/"
    "{message_id}/translations")
async def emotion_translate_message(conversation_id: str,
                                    message_id: str,
                                    request: Request) -> dict:
    body = await _emotion_body(request)
    return emotion.add_message_translation(
        conversation_id, message_id, body,
        translation=_emotion_translation(request, body))


@app.get("/emotion/conversations/{conversation_id}/search")
def emotion_search_conversation(conversation_id: str,
                                viewer_id: str,
                                q: str = "") -> dict:
    return emotion.search_conversation(conversation_id, viewer_id, q)


@app.get("/emotion/search")
def emotion_search(viewer_id: str, q: str = "") -> dict:
    return emotion.search_emotion(viewer_id, q)


# Sharing consent (owner / recipients / scope / purpose / revoke)

@app.post("/emotion/sharing/{kind}/{item_id}/share")
async def emotion_share_item(kind: str, item_id: str,
                             request: Request) -> dict:
    return emotion.share_item(kind, item_id,
                              await _emotion_body(request))


@app.post("/emotion/sharing/{kind}/{item_id}/revoke")
async def emotion_revoke_item(kind: str, item_id: str,
                              request: Request) -> dict:
    return emotion.revoke_item(kind, item_id,
                               await _emotion_body(request))
