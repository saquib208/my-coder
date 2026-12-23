import os
from typing import Any, Dict, List, Union

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

load_dotenv()

app = FastAPI(title="Nemotron Chat Backend")

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY")
NEMOTRON_URL = os.getenv(
    "NEMOTRON_URL",
    "https://integrate.api.nvidia.com/v1/chat/completions",
)
# Optional: force the model server-side (recommended, so you can change it
# without rebuilding the Android app).
NEMOTRON_MODEL = os.getenv("NEMOTRON_MODEL", "")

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
    return {"service": "nemotron-chat-backend", "status": "ok"}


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


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
