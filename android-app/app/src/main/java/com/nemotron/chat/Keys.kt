package com.nemotron.chat

object Keys {
    /**
     * Your deployed backend URL (Render / Cloud Run / etc.).
     * Use http://10.0.2.2:8000 ONLY when testing against a backend running
     * on the same Windows PC (10.0.2.2 = host machine from Android emulator).
     * Must be HTTPS for real devices / emulators unless you allow cleartext.
     */
    const val BACKEND_URL = "https://my-coder-rs9n.onrender.com"

    /** Optional auth token checked by your backend. Leave as-is for the starter. */
    const val BACKEND_API_KEY = "starter-key"

    /** Sent to the backend; backend can override it with NEMOTRON_MODEL env var. */
    const val MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
}
