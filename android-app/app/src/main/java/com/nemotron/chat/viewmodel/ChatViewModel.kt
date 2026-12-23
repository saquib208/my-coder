package com.nemotron.chat.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.google.gson.JsonParser
import com.nemotron.chat.Keys
import com.nemotron.chat.data.ChatRepository
import com.nemotron.chat.model.ApiMessage
import com.nemotron.chat.model.ApiRequest
import com.nemotron.chat.model.ChatMessage
import com.nemotron.chat.model.ContentPart
import com.nemotron.chat.model.ImageUrl
import com.nemotron.chat.util.ImageUtils
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

class ChatViewModel(app: Application) : AndroidViewModel(app) {
    private val repository = ChatRepository()

    private val _messages = MutableStateFlow<List<ChatMessage>>(emptyList())
    val messages = _messages.asStateFlow()

    private val _isSending = MutableStateFlow(false)
    val isSending = _isSending.asStateFlow()

    private val _error = MutableStateFlow<String?>(null)
    val error = _error.asStateFlow()

    fun sendMessage(text: String, imageUri: String?, conversationId: String) {
        if (text.isBlank() && imageUri == null) return
        if (_isSending.value) return

        _error.value = null
        _isSending.value = true

        val userMsg = ChatMessage(
            conversationId = conversationId,
            role = "user",
            content = text.trim(),
            imageUrl = imageUri
        )
        _messages.update { it + userMsg }

        viewModelScope.launch {
            try {
                val app = getApplication<Application>()
                val apiMessages = _messages.value.map { msg ->
                    val content: Any = if (msg.role == "user" && msg.imageUrl != null) {
                        val dataUrl = ImageUtils.encodeUriToDataUrl(app, msg.imageUrl)
                        if (dataUrl != null) {
                            listOf(
                                ContentPart(
                                    type = "text",
                                    text = msg.content.ifBlank { "Describe this image." }
                                ),
                                ContentPart(
                                    type = "image_url",
                                    imageUrl = ImageUrl(url = dataUrl)
                                )
                            )
                        } else {
                            msg.content
                        }
                    } else {
                        msg.content
                    }
                    ApiMessage(role = msg.role, content = content)
                }

                val request = ApiRequest(messages = apiMessages, model = Keys.MODEL)

                var assistantText = ""
                var assistantId: String? = null

                repository.streamChat(
                    auth = "Bearer ${Keys.BACKEND_API_KEY}",
                    request = request
                ).collect { line ->
                    val delta = parseSseDelta(line)
                    if (delta.isNotEmpty()) {
                        assistantText += delta
                        if (assistantId == null) {
                            val newMsg = ChatMessage(
                                conversationId = conversationId,
                                role = "assistant",
                                content = ""
                            )
                            assistantId = newMsg.id
                            _messages.update { it + newMsg }
                        }
                        val id = assistantId
                        _messages.update { list ->
                            list.map { if (it.id == id) it.copy(content = assistantText) else it }
                        }
                    }
                }
            } catch (e: Exception) {
                _error.value = e.message ?: "Something went wrong"
            } finally {
                _isSending.value = false
            }
        }
    }

    fun clearError() {
        _error.value = null
    }

    /** Parses one SSE line from an OpenAI-compatible stream and returns the text delta. */
    private fun parseSseDelta(line: String): String {
        val trimmed = line.trim()
        if (!trimmed.startsWith("data:")) return ""
        val payload = trimmed.removePrefix("data:").trim()
        if (payload.isEmpty() || payload == "[DONE]") return ""

        return try {
            val obj = JsonParser.parseString(payload).asJsonObject
            val choices = obj.getAsJsonArray("choices") ?: return ""
            if (choices.size() == 0) return ""
            val delta = choices[0].asJsonObject.getAsJsonObject("delta") ?: return ""
            if (delta.has("content") && !delta.get("content").isJsonNull) {
                delta.get("content").asString
            } else {
                ""
            }
        } catch (e: Exception) {
            ""
        }
    }
}
