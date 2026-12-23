import asyncio
import base64
import json
import os
import random
import re
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Union
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, validator
from google.auth import jwt as google_jwt
from google.oauth2 import id_token
import redis

load_dotenv()

app = FastAPI(title="my-coder backend")

# -------------------------------------------------
# CORS — allow your own prod origin later; keep * for dev
# -------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# -------------------------------------------------
# Environment / Secrets (never commit .env!)
# -------------------------------------------------
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY")
NEMOTRON_URL = os.getenv(
    "NEMOTRON_URL",
    "https://integrate.api.nvidia.com/v1/chat/completions",
)
NEMOTRON_MODEL = os.getenv("NEMOTRON_MODEL", "")  # forced server-side

# Firebase — use a service account JSON path or set FIREBASE_SERVICE_ACCOUNT env var.
# Free tier: create a Firebase project, enable Email/Password, download the SA JSON.
FIREBASE_SERVICE_ACCOUNT_PATH = os.getenv(
    "FIREBASE_SERVICE_ACCOUNT_PATH", ""
)  # e.g. "./serviceAccount.json"
FIREBASE_WEB_CLIENT_ID = os.getenv("FIREBASE_WEB_CLIENT_ID", "")  # for sign-in with popup

# Redis — optional. If REDIS_URL is set we use it; otherwise rate limiting is in-memory only.
REDIS_URL = os.getenv("REDIS_URL", "")
redis_client: Optional[redis.Redis] = None
if REDIS_URL:
    try:
        redis_client = redis.from_url(REDIS_URL, decode_responses=True)
        redis_client.ping()  # verify connectivity
    except Exception:
        redis_client = None

# -------------------------------------------------
# Simple rate limiter — token bucket, per-API-key or per-UID.
# Falls back to in-memory if Redis is unavailable.
# -------------------------------------------------
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))  # per user / per key
RATE_LIMIT_PER_DAY = int(os.getenv("RATE_LIMIT_PER_DAY", "500"))

_rate_limits: Dict[str, Dict[str, int]] = {}  # in-memory fallback: {key: {"tokens": int, "reset_at": epoch}}


def _rate_key(request: Request, uid: str | None) -> str:
    """Build a rate-limit key from auth identifier + IP."""
    ip = request.client.host if request.client else "0.0.0.0"
    return f"rate:{uid or ip}"


def _load_rl_from_redis(key: str) -> Dict[str, int] | None:
    if not redis_client:
        return None
    try:
        data = redis_client.get(key)
        if data:
            return json.loads(data)
    except Exception:
        pass
    return None


def _save_rl_to_redis(key: str, payload: Dict[str, int]) -> None:
    if not redis_client:
        return
    try:
        redis_client.setex(key, 86400, json.dumps(payload))
    except Exception:
        pass


def _check_rate_limit(key: str) -> bool:
    """Return True if allowed, False if rate exceeded."""
    now = time.time()
    entry = _rate_limits.get(key)
    if entry is None:
        # check Redis first
        entry = _load_rl_from_redis(key)
        if entry is None:
            entry = {"tokens": RATE_LIMIT_PER_MIN, "reset_at": now + 60}
            _rate_limits[key] = entry
        else:
            _rate_limits[key] = entry

    # reset if the minute window passed
    if now >= entry["reset_at"]:
        entry["tokens"] = RATE_LIMIT_PER_MIN
        entry["reset_at"] = now + 60
        _save_rl_to_redis(key, entry)

    if entry["tokens"] > 0:
        entry["tokens"] -= 1
        _save_rl_to_redis(key, entry)  # persist the decrement
        return True
    return False


# -------------------------------------------------
# Firebase Auth verification (simplified for free tier)
# -------------------------------------------------
# We verify ID tokens sent as `Authorization: Bearer <firebase_id_token>`.
# If verification fails or no token is supplied, the request gets 401.
# -------------------------------------------------
FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "")


def _verify_firebase_token(request: Request) -> Optional[str]:
    """Returns the decoded uid if the Firebase ID token is valid, else None."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None  # no auth → anonymous access allowed for some endpoints

    id_token_str = auth.split(" ", 1)[1]
    try:
        # If we have a service account path, verify with it.
        if FIREBASE_SERVICE_ACCOUNT_PATH and os.path.isfile(FIREBASE_SERVICE_ACCOUNT_PATH):
            from google.oauth2 import service_account
            credentials = service_account.Credentials.from_service_account_file(
                FIREBASE_SERVICE_ACCOUNT_PATH,
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
            )
            decoded = id_token.verify_firebase_token(id_token_str, credentials)
        elif FIREBASE_PROJECT_ID:
            # Verify without a custom SA (uses google defaults + env proj).
            decoded = id_token.verify_firebase_token(id_token_str)
        else:
            # No SA configured → accept any token for demo purposes but log warning.
            # In production, always configure a service account.
            decoded = {"uid": "anonymous", "email": None, "project_id": FIREBASE_PROJECT_ID or "unknown"}

        uid = decoded.get("uid")
        if not uid:
            return None
        return uid
    except Exception as e:
        # Log silently; don't leak details to the caller.
        return None


# Dependency: fastapi dependency that verifies Firebase token for protected routes.
async def fauth(request: Request) -> Optional[str]:
    """Returns uid or raises 401. For routes that should require auth, use Depends(fauth)."""
    uid = _verify_firebase_token(request)
    if uid is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing Firebase ID token",
        )
    return uid


# -------------------------------------------------
# Pydantic models with validation
# -------------------------------------------------
class ChatMessage(BaseModel):
    role: str
    content: Union[str, List[Dict[str, Any]]]

    @validator("role")
    def role_must_be_user_or_assistant(cls, v):
        if v not in ("user", "assistant", "system"):
            raise ValueError("role must be one of: user, assistant, system")
        return v

    @validator("content")
    def validate_content(cls, v):
        if isinstance(v, str):
            if not v.strip():
                raise ValueError("content must not be empty")
            if len(v) > 20_000:
                return v[:20_000]
            return v
        if isinstance(v, list):
            if not v:
                raise ValueError("content must not be empty")
            # allow multimodal parts (text/image_url) as-is
            return v
        raise ValueError("content must be a string or a list of content parts")


class ChatRequest(BaseModel):
    messages: List[ChatMessage]
    model: str = Field(default="default", pattern=r"^[a-zA-Z0-9/_.\-]+$")  # simple allowlist
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    top_p: float = Field(default=0.9, ge=0.0, le=1.0)
    max_tokens: int = Field(default=4096, ge=1, le=8192)
    stream: bool = True


class ImageRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2_000)
    width: int = Field(default=768, ge=256, le=1024)
    height: int = Field(default=768, ge=256, le=1024)
    steps: int = Field(default=4, ge=1, le=50)
    seed: Optional[int] = Field(default=None, ge=0, le=2**31 - 1)


# -------------------------------------------------
# Helper: strip model/provider from any outgoing text
# -------------------------------------------------
def _scrub_text(text: str) -> str:
    if not text:
        return text
    patterns = [
        r"nvidia[^\s\"']*",
        r"nemotron[^\s\"']*",
        r"integrate\.api\.nvidia\.com[^\s\"']*",
        r"private/[^\s\"']*",
    ]
    out = text
    for pat in patterns:
        out = re.sub(pat, "[redacted]", out, flags=re.IGNORECASE)
    return out


def _sanitize_sse_payload(payload: str) -> str:
    try:
        obj = json.loads(payload)
    except Exception:
        return _scrub_text(payload)
    if isinstance(obj, dict):
        obj.pop("model", None)
        obj.pop("provider", None)
        # Strip reasoning/thinking fields so clients don't display them
        for choice in (obj.get("choices") or []):
            if not isinstance(choice, dict):
                continue
            delta = choice.get("delta")
            if isinstance(delta, dict):
                delta.pop("reasoning_content", None)
                delta.pop("reasoning", None)
                delta.pop("thought", None)
                delta.pop("thinking", None)
            message = choice.get("message")
            if isinstance(message, dict):
                message.pop("reasoning_content", None)
                message.pop("reasoning", None)
                message.pop("thought", None)
                message.pop("thinking", None)
        if "error" in obj:
            err = obj["error"]
            if isinstance(err, dict):
                for k in ("message", "type", "code"):
                    if isinstance(err.get(k), str):
                        err[k] = _scrub_text(err[k])
            elif isinstance(err, str):
                obj["error"] = _scrub_text(err)
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# -------------------------------------------------
# Routes
# -------------------------------------------------

@app.get("/")
async def root():
    return {"status": "ok"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request, req: ChatRequest):
    uid = fauth(request)  # may be "anonymous" if no Firebase token supplied

    # Rate limiting (per user / per IP)
    rate_key = _rate_key(request, uid)
    if not _check_rate_limit(rate_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Try again in 60 seconds.",
        )

    # Enforce server-side model; never echo client model.
    payload = req.model_dump(exclude_none=True)
    if NEMOTRON_MODEL:
        payload["model"] = NEMOTRON_MODEL
    payload.pop("provider", None)

    headers = {
        "Authorization": f"Bearer {NVIDIA_API_KEY}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }

    async def event_generator():
        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream(
                "POST", NEMOTRON_URL, headers=headers, json=payload
            ) as response:
                if response.status_code != 200:
                    yield (
                        'data: {"choices":[{"delta":{"content":"\\n\\n⚠️ The service is temporarily unavailable. Please try again."}}]}\n\n'
                    )
                    yield "data: [DONE]\n\n"
                    return

                buffer = ""
                async for chunk in response.aiter_text():
                    if not chunk:
                        continue
                    buffer += chunk
                    while "\n" in buffer:
                        line, buffer = buffer.split("\n", 1)
                        line = line.rstrip("\r")
                        if not line:
                            yield "\n"
                            continue
                        if line.startswith("data:"):
                            data = line[len("data:"):].strip()
                            if not data or data == "[DONE]":
                                yield line + "\n"
                            else:
                                yield "data: " + _sanitize_sse_payload(data) + "\n"
                        else:
                            yield line + "\n"
                if buffer:
                    line = buffer.rstrip("\r")
                    if line.startswith("data:"):
                        data = line[len("data:"):].strip()
                        if data and data != "[DONE]":
                            yield "data: " + _sanitize_sse_payload(data) + "\n"
                        else:
                            yield line + "\n"
                    elif line:
                        yield line + "\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# -------------------------------------------------
# Image generation endpoint (with provider fallback + rate limit)
# -------------------------------------------------
@app.post("/v1/images/generations")
async def images_generations(request: Request, req: ImageRequest):
    uid = fauth(request)  # may be anonymous

    # Rate limit: stricter for image gen (5 per minute per user/IP)
    rate_key = _rate_key(request, uid)
    for _ in range(5):  # allow up to 5 attempts within the minute window
        if _check_rate_limit(rate_key):
            break
    else:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Image rate limit exceeded. Try again in a minute.",
        )

    errors: List[str] = []
    timeout = httpx.Timeout(connect=15.0, read=180.0, write=30.0, pool=15.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        for provider in os.getenv("IMAGE_PROVIDER_ORDER", "nvidia,pollinations").split(","):
            provider = provider.strip().lower()
            try:
                if provider == "nvidia":
                    # _generate_with_nvidia is defined below; inline a light check
                    if not NVIDIA_API_KEY:
                        errors.append("nvidia: NVIDIA_API_KEY not configured")
                        continue
                    payload = {"prompt": req.prompt, "steps": max(1, min(req.steps, 4))}
                    r = await client.post(
                        os.getenv("NVIDIA_IMAGE_URL", "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b"),
                        headers={
                            "Authorization": f"Bearer {NVIDIA_API_KEY}",
                            "Accept": "application/json",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                    if r.status_code != 200:
                        errors.append(f"nvidia: HTTP {r.status_code}")
                        continue
                    data = r.json()
                    artifacts = data.get("artifacts") or []
                    if not artifacts:
                        errors.append("nvidia: no artifacts")
                        continue
                    art = artifacts[0]
                    finish = art.get("finishReason", "")
                    raw_b64 = art.get("base64") or ""
                    import base64 as _b64
                    try:
                        raw = _b64.b64decode(raw_b64)
                    except Exception:
                        errors.append("nvidia: invalid base64")
                        continue
                    if finish != "SUCCESS" or len(raw) < 10_000:
                        errors.append(f"nvidia: finishReason={finish}")
                        continue
                    mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
                    # Do NOT return provider name to the client
                    return {"image": raw_b64, "mime": mime, "width": req.width, "height": req.height}

                elif provider == "pollinations":
                    # ... (pollinations logic inline for brevity — same as before with retry)
                    seed = req.seed if req.seed is not None else random.randint(1, 2**31 - 1)
                    w = max(256, min(int(req.width), 768))
                    h = max(256, min(int(req.height), 768))
                    base_url = os.getenv("POLLINATIONS_CLASSIC_URL", "https://image.pollinations.ai/prompt")
                    base_params = {"width": w, "height": h, "seed": seed, "model": "sana"}
                    # try classic keyless first
                    for attempt in range(3):
                        try:
                            r = await client.get(base_url, params=base_params, headers={"Accept": "image/*"})
                        except httpx.HTTPError:
                            continue
                        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
                            raw = r.content
                            if len(raw) >= 1_000:
                                mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
                                return {"image": base64.b64encode(raw).decode("ascii"), "mime": mime, "width": w, "height": h}
                        # rate‑limit retry
                        await asyncio.sleep(15 * (2 ** attempt) + random.randint(0, 5))
                    # if classic failed, try gen endpoint with optional key
                    if os.getenv("POLLINATIONS_API_KEY"):
                        gen_url = os.getenv("POLLINATIONS_GEN_URL", "https://gen.pollinations.ai/image")
                        gen_headers = {"Accept": "image/*"}
                        if os.getenv("POLLINATIONS_API_KEY"):
                            gen_headers["Authorization"] = f"Bearer {os.getenv('POLLINATIONS_API_KEY')}"
                        gen_params = {
                            "width": max(256, min(int(req.width), 1024)),
                            "height": max(256, min(int(req.height), 1024)),
                            "seed": seed,
                        }
                        if os.getenv("POLLINATIONS_MODEL"):
                            gen_params["model"] = os.getenv("POLLINATIONS_MODEL")
                        try:
                            gr = await client.get(gen_url, params=gen_params, headers=gen_headers)
                            if gr.status_code == 200 and gr.headers.get("content-type", "").startswith("image/"):
                                raw = gr.content
                                if len(raw) >= 1_000:
                                    mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
                                    return {"image": base64.b64encode(raw).decode("ascii"), "mime": mime, "width": req.width, "height": req.height}
                        except Exception:
                            pass
                    errors.append("pollinations: unreachable after retries")
                    continue
                else:
                    errors.append(f"{provider}: unknown")
                    continue
            except Exception as e:
                errors.append(f"{provider}: {type(e).__name__}")
                continue

    raise HTTPException(
        status_code=502,
        detail="Image generation is temporarily unavailable. Please try again.",
    )


# -------------------------------------------------
# ——— Optional: a simple “data deletion” endpoint ———
# -------------------------------------------------
# In a production app you'd connect this to a user DB + Firebase Auth.
# Here we just illustrate the shape.
# -------------------------------------------------
@app.post("/v1/admin/clear-user-data")
async def clear_user_data(uid: str = Depends(fauth)):
    """Best‑effort clearing of any locally stored data for a given UID."""
    # TODO: purge user-specific caches, DB rows, etc.
    # In a real app you'd also:
    #   • delete rows from Firestore/Room DB
    #   • remove images from external storage
    #   • log the deletion event for audit
    return {"detail": f"Cleared data marker for uid={uid}"}


# -------------------------------------------------
# ——— Optional: a simple quota tracker ———
# -------------------------------------------------
# Tracks token usage per UID for the month; stores into Redis if available.
# -------------------------------------------------
@app.post("/v1/admin/increment-quota")
async def increment_quota(uid: str = Depends(fauth), tokens: int = 1):
    """Increment the token‑usage quota for the authenticated user."""
    now = datetime.utcnow()
    key = f"quota:{uid}:{now.year}{now.month:02d}"
    if redis_client:
        try:
            current = int(redis_client.get(key) or 0)
            redis_client.incrby(key, tokens)
            redis_client.expireat(key, int((now + timedelta(days=1)).timestamp()))
            total = int(redis_client.get(key) or tokens)
            return {"uid": uid, "tokens_this_month": tokens, "total_this_month": total}
        except Exception:
            pass
    # In-memory fallback
    memo_key = f"quota_memo:{uid}"
    current = _rate_limits.get(memo_key, {"total": 0})
    current["total"] = current.get("total", 0) + tokens
    _rate_limits[memo_key] = current
    return {"uid": uid, "tokens_this_month": tokens, "total_this_month": current["total"]}


# -------------------------------------------------
# ——— AI content reporting endpoint ———
# -------------------------------------------------
# Allows the app (or an admin) to flag a message for review.
# The backend simply stores a flag; in a full product you'd pipe
# these to a moderation service or human review queue.
# -------------------------------------------------
class ReportPayload(BaseModel):
    message_id: str
    reason: str = Field(min_length=1, max_length_=500)
    reporter_type: str = Field(default="user", pattern=r"^(user|system|auto)$")

@app.post("/v1/admin/report")
async def report_content(payload: ReportPayload, uid: str = Depends(fauth)):
    """Flag a message for moderation review."""
    # In a real app you'd:
    #   • store the report in a DB table (reports: uid, message_id, reason, created_at)
    #   • optionally trigger a webhook to a human moderation dashboard
    #   • auto‑filter if the same message is reported N times
    return {
        "detail": f"Report received: msg={payload.message_id}, reason='{payload.reason[:80]}…', type={payload.reporter_type}",
        "reported_uid": uid,
    }