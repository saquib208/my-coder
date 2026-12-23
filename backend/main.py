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
        async with httpx.AsyncClient(timeout=90.0) as client:
            last_err_body = ""
            last_status = 0
            for attempt in range(2):
                async with client.stream(
                    "POST", NEMOTRON_URL, headers=headers, json=payload
                ) as response:
                    if response.status_code != 200:
                        last_err_body = (await response.aread()).decode("utf-8", errors="ignore")
                        last_status = response.status_code
                        if last_status >= 500 and attempt == 0:
                            await asyncio.sleep(1.0)
                            continue
                        msg = "The service is temporarily unavailable. Please try again."
                        low = last_err_body.lower()
                        if "content safety screening is temporarily unavailable" in low:
                            msg = "Image analysis is temporarily unavailable right now. Please try again in a moment."
                        elif last_status == 400:
                            msg = "The request could not be processed. Please try a different image or prompt."
                        elif last_status == 401 or last_status == 403:
                            msg = "The service is not authorized right now. Please try again later."
                        yield (
                            'data: {"choices":[{"delta":{"content":"\\n\\n⚠️ ' + msg + '"}}]}\n\n'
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
                    return

            # should not reach here
            yield 'data: {"choices":[{"delta":{"content":"\\n\\n⚠️ The service is temporarily unavailable. Please try again."}}]}\n\n'
            yield "data: [DONE]\n\n"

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

    # Rate limit: stricter for image gen
    rate_key = _rate_key(request, uid)
    allowed = False
    for _ in range(5):
        if _check_rate_limit(rate_key):
            allowed = True
            break
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Image rate limit exceeded. Try again in a minute.",
        )

    errors: List[str] = []
    prompt = (req.prompt or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt is required")

    timeout = httpx.Timeout(connect=15.0, read=120.0, write=30.0, pool=15.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        providers = [p.strip().lower() for p in os.getenv("IMAGE_PROVIDER_ORDER", "nvidia,pollinations").split(",") if p.strip()]
        for provider in providers:
            try:
                if provider == "nvidia":
                    if not NVIDIA_API_KEY:
                        errors.append("nvidia: NVIDIA_API_KEY not configured")
                        continue
                    payload = {"prompt": prompt, "width": max(256, min(int(req.width), 1024)), "height": max(256, min(int(req.height), 1024))}
                    r = await client.post(
                        os.getenv("NVIDIA_IMAGE_URL", "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.1-dev"),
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
                    # Support both artifacts format and b64_json/data formats
                    image_b64 = None
                    mime = "image/jpeg"
                    artifacts = data.get("artifacts") or []
                    if artifacts:
                        art = artifacts[0] or {}
                        finish = art.get("finishReason", "")
                        image_b64 = art.get("base64")
                        if finish and finish != "SUCCESS":
                            errors.append(f"nvidia: finishReason={finish}")
                            continue
                    if not image_b64:
                        # try openai-like shape
                        items = data.get("data") or []
                        if items and isinstance(items[0], dict):
                            image_b64 = items[0].get("b64_json")
                    if not image_b64:
                        errors.append("nvidia: no image data")
                        continue
                    try:
                        raw = base64.b64decode(image_b64)
                    except Exception:
                        errors.append("nvidia: invalid base64")
                        continue
                    if len(raw) < 1000:
                        errors.append("nvidia: image too small")
                        continue
                    if raw[:8] == b"\x89PNG\r\n\x1a\n":
                        mime = "image/png"
                    return {"image": image_b64, "mime": mime, "width": req.width, "height": req.height}

                elif provider == "pollinations":
                    seed = random.randint(1, 2**31 - 1)
                    w = max(256, min(int(req.width), 1024))
                    h = max(256, min(int(req.height), 1024))
                    model = os.getenv("POLLINATIONS_MODEL", "flux")
                    encoded_prompt = quote(prompt, safe="")
                    # Prefer gen.pollinations.ai when key is available
                    api_key = os.getenv("POLLINATIONS_API_KEY", "").strip()
                    if api_key:
                        url = f"https://gen.pollinations.ai/image/{encoded_prompt}"
                        params = {
                            "width": w,
                            "height": h,
                            "seed": seed,
                            "model": model,
                            "nologo": "true",
                            "enhance": "false",
                        }
                        headers = {"Accept": "image/*", "Authorization": f"Bearer {api_key}"}
                        try:
                            r = await client.get(url, params=params, headers=headers)
                        except httpx.HTTPError as e:
                            errors.append("pollinations: request failed")
                            r = None
                        if r is not None:
                            ctype = (r.headers.get("content-type") or "").lower()
                            if r.status_code == 200 and ctype.startswith("image/") and len(r.content) >= 1000:
                                raw = r.content
                                mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
                                return {"image": base64.b64encode(raw).decode("ascii"), "mime": mime, "width": w, "height": h}
                            errors.append(f"pollinations: HTTP {r.status_code}")

                    # Fallback: classic endpoint (no key)
                    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}"
                    params = {
                        "width": w,
                        "height": h,
                        "seed": seed,
                        "model": model,
                        "nologo": "true",
                        "enhance": "false",
                    }
                    headers = {"Accept": "image/*"}
                    last_status = None
                    for attempt in range(3):
                        try:
                            r = await client.get(url, params=params, headers=headers)
                        except httpx.HTTPError:
                            last_status = "error"
                            await asyncio.sleep(1.5 * (attempt + 1))
                            continue
                        last_status = r.status_code
                        ctype = (r.headers.get("content-type") or "").lower()
                        if r.status_code == 200 and ctype.startswith("image/") and len(r.content) >= 1000:
                            raw = r.content
                            mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
                            return {"image": base64.b64encode(raw).decode("ascii"), "mime": mime, "width": w, "height": h}
                        if r.status_code in (429, 500, 502, 503, 504):
                            await asyncio.sleep(2 * (attempt + 1))
                            continue
                        break
                    errors.append(f"pollinations: HTTP {last_status}")

            except Exception as e:
                errors.append(f"{provider}: failed")
                continue

    # Do not leak provider/model details to client
    raise HTTPException(status_code=502, detail="Image generation failed. Please try again.")
