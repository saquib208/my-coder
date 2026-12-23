package com.nemotron.chat.data

import com.google.gson.Gson
import com.nemotron.chat.Keys
import com.nemotron.chat.model.ApiRequest
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.callbackFlow
import okhttp3.Call
import okhttp3.Callback
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import java.io.IOException
import java.util.concurrent.TimeUnit

class ChatRepository {
    private val gson = Gson()

    private val client = OkHttpClient.Builder()
        .connectTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS) // streaming: no read timeout
        .build()

    /**
     * Streams raw SSE lines from the backend.
     * Emits each non-blank line ("data: {...}") as it arrives.
     */
    fun streamChat(auth: String, request: ApiRequest) = callbackFlow<String> {
        val url = Keys.BACKEND_URL.trimEnd('/') + "/v1/chat/completions"
        val body = gson.toJson(request).toRequestBody("application/json".toMediaType())

        val httpRequest = Request.Builder()
            .url(url)
            .header("Authorization", auth)
            .header("Accept", "text/event-stream")
            .post(body)
            .build()

        val call = client.newCall(httpRequest)
        call.enqueue(object : Callback {
            override fun onFailure(call: Call, e: IOException) {
                close(e)
            }

            override fun onResponse(call: Call, response: Response) {
                response.use { res ->
                    if (!res.isSuccessful) {
                        val detail = try {
                            res.body?.string()?.take(300)
                        } catch (e: Exception) {
                            null
                        }
                        close(IOException("Server error ${res.code}: ${detail ?: res.message}"))
                        return
                    }

                    val source = res.body?.source()
                    if (source == null) {
                        close(IOException("Empty response body"))
                        return
                    }

                    source.use { s ->
                        while (true) {
                            val line = try {
                                s.readUtf8LineStrict()
                            } catch (e: Exception) {
                                break
                            }
                            if (line.isNotBlank()) {
                                trySend(line)
                            }
                        }
                    }
                }
                close()
            }
        })

        awaitClose { call.cancel() }
    }
}
