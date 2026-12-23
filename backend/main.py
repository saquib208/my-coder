import asyncio
import base64
import os
import random
import re
import time
from typing import Any, Dict, List, Optional, Union
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(title="my-coder backend")

# Allow browser-based clients (e.g. web previews) to call the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY")
NEMOTRON_URL = os.getenv(
    "NEMOTRON_URL",
    "https://integrate.api.nvidia.com/v1/chat/completions",
)
# Optional: force the model server-side (recommended, so you can change it
# without rebuilding the Android app).
NEMOTRON_MODEL = os.getenv("NEMOTRON_MODEL", "")

# --- Image generation configuration -----------------------------------------
# Provider order: tried left to right until one returns a usable image.
# "nvidia" = FLUX via NVIDIA NIM (needs NVIDIA_API_KEY).
# "pollinations" = free, keyless fallback (https://pollinations.ai).
IMAGE_PROVIDER_ORDER = [
    p.strip().lower()
    for p in os.getenv("IMAGE_PROVIDER_ORDER", "nvidia,pollinations").split(",")
    if p.strip()
]
NVIDIA_IMAGE_URL = os.getenv(
    "NVIDIA_IMAGE_URL",
    "https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b",
)
# Optional Pollinations API key (free at https://enter.pollinations.ai) unlocks
# higher rate limits, up to 1024px and more models. Without it we use the
# keyless "classic" endpoint (768px max, ~1 image / 45s per IP).
POLLINATIONS_API_KEY = os.getenv("POLLINATIONS_API_KEY", "")
POLLINATIONS_CLASSIC_URL = os.getenv(
    "POLLINATIONS_CLASSIC_URL", "https://image.pollinations.ai/prompt"
)
POLLINATIONS_GEN_URL = os.getenv(
    "POLLINATIONS_GEN_URL", "https://gen.pollinations.ai/image"
)
POLLINATIONS_MODEL = os.getenv("POLLINATIONS_MODEL", "")

if not NVIDIA_API_KEY:
    raise RuntimeError("Set NVIDIA_API_KEY in environment or .env")


class Message(BaseModel):
    role: str
    # Text, or OpenAI-style content parts for vision: [{"type":"text",...},{"type":"image_url",...}]
    content: Union[str, List[Dict[str, Any]]]


class ChatRequest(BaseModel):
    messages: List[Message]
    model: str = "nvidia/nemotron-3-5-super-120b-vl"
    temperature: float = 0.7
    top_p: float = 0.9
    max_tokens: int = 4096
    stream: bool = True


@app.get("/")
async def root():
    return {"service": "my-coder-backend", "status": "ok"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/v1/chat/completions")
async def chat_completions(req: ChatRequest):
    headers = {
        "Authorization": f"Bearer {NVIDIA_API_KEY}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }

    payload = req.model_dump(exclude_none=True)
    if NEMOTRON_MODEL:
        payload["model"] = NEMOTRON_MODEL

    timeout = httpx.Timeout(connect=30.0, read=None, write=60.0, pool=None)

    async def event_generator():
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST", NEMOTRON_URL, headers=headers, json=payload
            ) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode("utf-8", "replace")
                    msg = f"Upstream error {response.status_code}: {body[:400]}"
                    # Send an SSE chunk with the error text so the app shows it.
                    escaped = msg.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
                    yield (
                        'data: {"choices":[{"delta":{"content":"\\n\\n⚠️ '
                        + escaped
                        + '"}}]}\n\n'
                    )
                    return

                async for chunk in response.aiter_text():
                    if chunk:
                        yield chunk

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disable proxy buffering (nginx/Render)
        },
    )


class ImageRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    width: int = 1024
    height: int = 1024
    steps: int = 4
    seed: Optional[int] = None


class ImageResponse(BaseModel):
    image: str  # base64-encoded image bytes (no data: prefix)
    mime: str
    provider: str
    width: int
    height: int


class ImageGenerationError(Exception):
    pass


async def _generate_with_nvidia(
    prompt: str, width: int, height: int, steps: int, seed: Optional[int], client: httpx.AsyncClient
) -> ImageResponse:
    if not NVIDIA_API_KEY:
        raise ImageGenerationError("NVIDIA_API_KEY is not configured")
    # The hosted FLUX endpoint currently accepts only prompt + steps.
    payload: Dict[str, Any] = {"prompt": prompt, "steps": max(1, min(steps, 4))}
    try:
        r = await client.post(
            NVIDIA_IMAGE_URL,
            headers={
                "Authorization": f"Bearer {NVIDIA_API_KEY}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            json=payload,
        )
    except httpx.HTTPError as e:
        raise ImageGenerationError(f"NVIDIA request failed: {e}") from e

    if r.status_code != 200:
        raise ImageGenerationError(f"NVIDIA HTTP {r.status_code}: {r.text[:200]}")

    try:
        artifacts = r.json().get("artifacts") or []
    except ValueError as e:
        raise ImageGenerationError("NVIDIA returned invalid JSON") from e
    if not artifacts:
        raise ImageGenerationError("NVIDIA returned no image")

    artifact = artifacts[0]
    finish = artifact.get("finishReason", "")
    raw_b64 = artifact.get("base64") or ""
    try:
        raw = base64.b64decode(raw_b64)
    except Exception as e:
        raise ImageGenerationError("NVIDIA returned invalid base64") from e

    # Known NVIDIA-side issue: FLUX endpoints return finishReason
    # CONTENT_FILTERED with a tiny all-black JPEG for every prompt. Treat any
    # non-SUCCESS result or suspiciously small payload as a provider failure so
    # the next provider in the chain gets a chance.
    if finish != "SUCCESS":
        raise ImageGenerationError(f"NVIDIA finishReason={finish or 'unknown'}")
    if len(raw) < 10_000:
        raise ImageGenerationError("NVIDIA returned an empty/placeholder image")

    mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return ImageResponse(
        image=raw_b64, mime=mime, provider="nvidia", width=width, height=height
    )


def _retry_after_seconds(text: str) -> Optional[int]:
    m = re.search(r"[Rr]etry after\s+(\d+)\s*s", text)
    return int(m.group(1)) if m else None


async def _generate_with_pollinations(
    prompt: str, width: int, height: int, seed: Optional[int], client: httpx.AsyncClient
) -> ImageResponse:
    seed = seed if seed is not None else random.randint(1, 2**31 - 1)
    headers = {"Accept": "image/*"}
    use_key = bool(POLLINATIONS_API_KEY)

    if use_key:
        w = max(256, min(int(width), 1024))
        h = max(256, min(int(height), 1024))
        url = f"{POLLINATIONS_GEN_URL}/{quote(prompt, safe='')}"
        params: Dict[str, Any] = {"width": w, "height": h, "seed": seed}
        if POLLINATIONS_MODEL:
            params["model"] = POLLINATIONS_MODEL
        headers["Authorization"] = f"Bearer {POLLINATIONS_API_KEY}"
    else:
        # Keyless classic endpoint: max 768px, "sana" model is fast and reliable.
        w = max(256, min(int(width), 768))
        h = max(256, min(int(height), 768))
        url = f"{POLLINATIONS_CLASSIC_URL}/{quote(prompt, safe='')}"
        params = {"width": w, "height": h, "seed": seed, "model": "sana"}

    last_error = "unknown error"
    for attempt in range(2):
        try:
            r = await client.get(url, params=params, headers=headers)
        except httpx.HTTPError as e:
            raise ImageGenerationError(f"Pollinations request failed: {e}") from e

        ctype = r.headers.get("content-type", "")
        if r.status_code == 200 and ctype.startswith("image/"):
            raw = r.content
            if len(raw) < 1_000:
                raise ImageGenerationError("Pollinations returned an empty image")
            mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
            return ImageResponse(
                image=base64.b64encode(raw).decode("ascii"),
                mime=mime,
                provider="pollinations",
                width=w,
                height=h,
            )

        body = r.text[:400].replace("\n", " ")
        last_error = f"Pollinations HTTP {r.status_code}: {body}"
        if attempt == 0:
            wait = _retry_after_seconds(body)
            if wait is None and "at its limit" in body.lower():
                wait = 10
            if wait is not None and wait <= 20:
                await asyncio.sleep(max(wait, 1) + 1)
                continue
        break

    raise ImageGenerationError(last_error)


@app.post("/v1/images/generations")
async def images_generations(req: ImageRequest):
    prompt = req.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt must not be empty")

    errors: List[str] = []
    timeout = httpx.Timeout(connect=15.0, read=180.0, write=30.0, pool=15.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        for provider in IMAGE_PROVIDER_ORDER:
            try:
                if provider == "nvidia":
                    return await _generate_with_nvidia(
                        prompt, req.width, req.height, req.steps, req.seed, client
                    )
                if provider == "pollinations":
                    return await _generate_with_pollinations(
                        prompt, req.width, req.height, req.seed, client
                    )
                errors.append(f"{provider}: unknown provider")
            except ImageGenerationError as e:
                errors.append(f"{provider}: {e}")
            except Exception as e:  # keep the chain alive on unexpected errors
                errors.append(f"{provider}: {type(e).__name__}: {e}")

    raise HTTPException(
        status_code=502,
        detail="Image generation failed. " + " | ".join(errors)[:600],
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
