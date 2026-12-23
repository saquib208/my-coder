# my-coder — Android App + Free Backend

ChatGPT/Claude-style Android chat app powered by **Nemotron 3.5 Super VL** via NVIDIA NIM.

```
Android app (Kotlin + Jetpack Compose)
        │ HTTPS + SSE streaming
        ▼
Backend (Python FastAPI)   ← NVIDIA API key lives ONLY here
        │
        ▼
NVIDIA NIM API (Nemotron 3.5 Super VL)
```

## What you need (all free)

- Windows PC with Android Studio
- GitHub account (free)
- Render account (free) — or Cloud Run / Hugging Face Spaces
- Your NVIDIA API key

---

## 1. Start the backend locally (5 minutes)

```powershell
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# edit .env and paste your NVIDIA_API_KEY
python main.py
```

Open http://localhost:8000/health → should show `{"status":"ok"}`.

Test chat:

```powershell
curl -N -X POST http://localhost:8000/v1/chat/completions ^
  -H "Content-Type: application/json" ^
  -d "{\"messages\":[{\"role\":\"user\",\"content\":\"Hello!\"}],\"stream\":true}"
```

You should see SSE lines like `data: {"choices":[{"delta":{"content":"..."}}]}` streaming.

> **Important:** In `backend/.env`, set `NEMOTRON_MODEL` to the **exact model id** shown on your NVIDIA account/model page. The default in the code (`nvidia/nemotron-3-5-super-120b-vl`) is a placeholder.

---

## 2. Deploy the backend for FREE on Render

1. Push this project (or just the `backend/` folder) to a GitHub repo.
   Make sure `backend/.env` is NOT committed (it's in `.gitignore`).
2. Go to https://dashboard.render.com → **New +** → **Web Service**.
3. Connect your GitHub repo.
4. Settings:
   - Root Directory: `backend`
   - Runtime: Python
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - Instance Type: **Free**
5. Environment variables:
   - `NVIDIA_API_KEY` = your key
   - `NEMOTRON_MODEL` = your exact model id
   - `NEMOTRON_URL` = `https://integrate.api.nvidia.com/v1/chat/completions`
6. Click **Create Web Service** and wait for deploy.
7. Open `https://YOUR-SERVICE.onrender.com/health` → `{"status":"ok"}`.

**Free tier caveat:** Render's free service spins down after ~15 minutes of no traffic. The next request takes ~30–60 seconds to wake it. The app handles this (no read timeout, shows "Nemotron is thinking…").

### Free alternatives (all have Dockerfile in `backend/`)

| Host | Notes |
|------|-------|
| **Google Cloud Run** | Free tier, scale-to-zero, cold start a few seconds, needs card verification |
| **Hugging Face Spaces** | Create Docker Space, upload `backend/`, set secrets |
| **Koyeb** | Free web service |
| **Oracle Cloud Always Free** | Always-on ARM VM, more setup |

---

## 3. Open and run the Android app on Windows

1. Install **Android Studio** (free): https://developer.android.com/studio
2. In Android Studio: **File → Open** → select `android-app/`.
3. Let Gradle sync (first time downloads dependencies).
4. Edit `app/src/main/java/com/nemotron/chat/Keys.kt`:
   ```kotlin
   const val BACKEND_URL = "https://YOUR-SERVICE.onrender.com"
   ```
   (For emulator + local backend only: `http://10.0.2.2:8000` — requires cleartext traffic; easiest to use the deployed HTTPS URL.)
5. **Tools → Device Manager → Create device** → Pixel 7 → API 34 system image.
6. Start the emulator, then press **Run** (Shift+F10).

### Build the APK to install on a real phone

**Build → Build Bundle(s) / APK(s) → Build APK(s)**  
Output: `android-app/app/build/outputs/apk/debug/app-debug.apk`

Share/install it for free via **GitHub Releases** (or direct APK sideload). Google Play has a one-time $25 fee.

---

## 4. Current features

- Real-time token streaming (including the model's reasoning, shown in italic while it thinks)
- Nemotron 3.5 VL vision: pick an image from gallery, it is resized + base64-sent as `image_url`
- **Image generation**: tap the brush icon (or type `/image <prompt>`) and the backend creates an image and shows it in the chat
- **Code blocks**: fenced code in answers renders in a monospace block with a Copy button; whole answers can be copied too
- **ChatGPT-style UI**: user bubbles on the right, assistant answers with avatar on the left, suggestion cards on an empty chat
- **Chat history**: conversations are saved on the device; open the drawer (phone) or sidebar (tablet) to switch chats or start a new one
- **Stop button** while a response or image is being generated
- Dark/light theme (follows system)
- Claude-like bubbles + typing indicator
- Adaptive layout: sidebar on tablets/wide screens, compact chat on phones
- Auto-scroll while streaming

### Image generation providers

`POST /v1/images/generations` with `{"prompt": "..."}` returns base64 image data.
The backend tries providers in order (`IMAGE_PROVIDER_ORDER`, default `nvidia,pollinations`):

1. **nvidia** - FLUX via NVIDIA NIM. *As of Dec 2026 NVIDIA's hosted FLUX endpoints
   return `CONTENT_FILTERED` + a blank image for every prompt (known NVIDIA-side bug),
   so the backend detects that and falls through automatically.*
2. **pollinations** - free, no API key needed. Keyless limits: 768px, ~1 image / 45s per IP.
   Set `POLLINATIONS_API_KEY` (free at https://enter.pollinations.ai) to remove the limits
   and use `POLLINATIONS_MODEL=flux`.

## 5. Next features (in order)

1. Room DB conversation history + sidebar list
2. Syntax highlighting for code blocks
3. System prompt / settings screen (temperature, max tokens, model)
4. Auth (Firebase Auth) so only your app can call the backend
5. Stop generation / regenerate buttons

## Security notes

- Never put the NVIDIA API key in the Android app. It lives only in Render env vars.
- Rotate your key immediately if it was ever pasted in a public chat/repo.
- The starter backend accepts any `Authorization` header; add real auth before sharing the app.
