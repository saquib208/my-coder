package com.nemotron.chat.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.google.gson.JsonParser
import com.nemotron.chat.Keys
import com.nemotron.chat.data.ChatRepository
import com.nemotron.chat.data.ConversationStore
import com.nemotron.chat.model.ApiMessage
import com.nemotron.chat.model.ApiRequest
import com.nemotron.chat.model.ChatMessage
import com.nemotron.chat.model.ContentPart
import com.nemotron.chat.model.Conversation
import com.nemotron.chat.model.ImageUrl
import com.nemotron.chat.util.ImageUtils
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.IOException

class ChatViewModel(app: Application) : AndroidViewModel(app) {
    private val repository = ChatRepository()
    private val store = ConversationStore(app)

    private val _conversations = MutableStateFlow<List<Conversation>>(emptyList())
    val conversations = _conversations.asStateFlow()

    private val _activeConversationId = MutableStateFlow("")
    val activeConversationId = _activeConversationId.asStateFlow()

    private val _messages = MutableStateFlow<List<ChatMessage>>(emptyList())
    val messages = _messages.asStateFlow()

    private val _isSending = MutableStateFlow(false)
    val isSending = _isSending.asStateFlow()

    private val _isGeneratingImage = MutableStateFlow(false)
    val isGeneratingImage = _isGeneratingImage.asStateFlow()

    private val _error = MutableStateFlow<String?>(null)
    val error = _error.asStateFlow()

    private var streamJob: Job? = null
    private var imageGenJob: Job? = null

    init {
        val saved = store.load().sortedByDescending { it.updatedAt }
        if (saved.isEmpty()) {
            val fresh = Conversation()
            _conversations.value = listOf(fresh)
            _activeConversationId.value = fresh.id
        } else {
            _conversations.value = saved
            _activeConversationId.value = saved.first().id
            _messages.value = saved.first().messages
        }
    }

    /** Saves the active chat into the conversation list (most recent first) and to disk. */
    private fun persist() {
        val id = _activeConversationId.value
        val msgs = _messages.value
        val title = msgs.firstOrNull { it.role == "user" }?.content
            ?.trim()
            ?.replace('\n', ' ')
            ?.take(42)
            ?.ifBlank { null }
            ?: "New chat"
        _conversations.update { list ->
            val existing = list.firstOrNull { it.id == id }
            val updated = (existing ?: Conversation(id = id)).copy(
                title = title,
                messages = msgs,
                updatedAt = System.currentTimeMillis()
            )
            listOf(updated) + list.filter { it.id != id }
        }
        store.save(_conversations.value)
    }

    fun newConversation() {
        if (_isSending.value) return
        val fresh = Conversation()
        _conversations.update { listOf(fresh) + it }
        _activeConversationId.value = fresh.id
        _messages.value = emptyList()
        store.save(_conversations.value)
    }

    fun selectConversation(id: String) {
        if (_isSending.value || id == _activeConversationId.value) return
        val conv = _conversations.value.firstOrNull { it.id == id } ?: return
        _activeConversationId.value = conv.id
        _messages.value = conv.messages
    }

    fun sendMessage(text: String, imageUri: String?) {
        val trimmed = text.trim()
        if (trimmed.isEmpty() && imageUri == null) return
        if (_isSending.value) return

        // "/image <prompt>" or "/img <prompt>" generates an image instead of chatting.
        if (imageUri == null) {
            val cmd = Regex("^/(?:image|img)\\s+(.+)$", RegexOption.IGNORE_CASE).matchEntire(trimmed)
            if (cmd != null) {
                generateImage(cmd.groupValues[1])
                return
            }
        }

        _error.value = null
        _isSending.value = true

        val userMsg = ChatMessage(
            role = "user",
            content = trimmed,
            imageUrl = imageUri
        )
        _messages.update { it + userMsg }
        persist()

        streamJob = viewModelScope.launch {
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
                var assistantReasoning = ""
                var assistantId: String? = null

                repository.streamChat(
                    auth = "Bearer ${Keys.BACKEND_API_KEY}",
                    request = request
                ).collect { line ->
                    val delta = parseSseDelta(line) ?: return@collect
                    assistantText += delta.content
                    assistantReasoning += delta.reasoning
                    if (assistantId == null) {
                        val newMsg = ChatMessage(
                            role = "assistant",
                            content = ""
                        )
                        assistantId = newMsg.id
                        _messages.update { it + newMsg }
                    }
                    val id = assistantId
                    _messages.update { list ->
                        list.map {
                            if (it.id == id) {
                                it.copy(content = assistantText, reasoning = assistantReasoning)
                            } else {
                                it
                            }
                        }
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _error.value = e.message ?: "Something went wrong"
            } finally {
                streamJob = null
                _isSending.value = false
                persist()
            }
        }
    }

    /** Stops the current response stream (like the stop button in ChatGPT). */
    fun stopGeneration() {
        streamJob?.cancel()
        streamJob = null
        _isSending.value = false
        _isGeneratingImage.value = false
        persist()
    }

    /** Generates an image from a text prompt using the backend and appends it to the chat. */
    fun generateImage(prompt: String) {
        val clean = prompt.trim()
        if (clean.isEmpty() || _isSending.value) return

        _error.value = null
        _isSending.value = true
        _isGeneratingImage.value = true

        _messages.update {
            it + ChatMessage(
                role = "user",
                content = clean
            )
        }
        persist()

        streamJob = viewModelScope.launch {
            try {
                val app = getApplication<Application>()
                val generated = repository.generateImage(
                    auth = "Bearer ${Keys.BACKEND_API_KEY}",
                    prompt = clean
                )
                val imagePath = ImageUtils.saveBase64Image(app, generated.base64, generated.mime)
                    ?: throw IOException("Could not save the generated image")
                _messages.update {
                    it + ChatMessage(
                        role = "assistant",
                        content = "Created this image for: $clean",
                        imageUrl = imagePath
                    )
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _error.value = e.message ?: "Image generation failed"
            } finally {
                streamJob = null
                _isGeneratingImage.value = false
                _isSending.value = false
                persist()
            }
        }
    }

    fun clearError() {
        _error.value = null
    }


    fun deleteMessage(messageId: String) {
        _messages.update { list -> list.filterNot { it.id == messageId } }
        persist()
    }

    fun clearChat() {
        if (_isSending.value) return
        _messages.value = emptyList()
        persist()
    }

    fun deleteConversation(id: String) {
        val remaining = _conversations.value.filterNot { it.id == id }
        _conversations.value = remaining
        if (_activeConversationId.value == id) {
            val next = remaining.firstOrNull()
            if (next != null) {
                _activeConversationId.value = next.id
                _messages.value = next.messages
            } else {
                newConversation()
            }
        }
        persist()
    }

    fun regenerateLastResponse() {
        if (_isSending.value) return
        val msgs = _messages.value.toMutableList()
        // drop trailing assistant messages
        while (msgs.isNotEmpty() && msgs.last().role == "assistant") {
            msgs.removeAt(msgs.lastIndex)
        }
        val lastUserIdx = msgs.indexOfLast { it.role == "user" }
        if (lastUserIdx == -1) return
        val lastUser = msgs.removeAt(lastUserIdx)
        _messages.value = msgs
        persist()
        sendMessage(lastUser.content, lastUser.imageUrl)
    }

    private data class SseDelta(val content: String = "", val reasoning: String = "")

    /** Parses one SSE line from an OpenAI-compatible stream into text + reasoning deltas. */
    private fun parseSseDelta(line: String): SseDelta? {
        val trimmed = line.trim()
        if (!trimmed.startsWith("data:")) return null
        val payload = trimmed.removePrefix("data:").trim()
        if (payload.isEmpty() || payload == "[DONE]") return null

        return try {
            val obj = JsonParser.parseString(payload).asJsonObject
            val choices = obj.getAsJsonArray("choices") ?: return null
            if (choices.size() == 0) return null
            val delta = choices[0].asJsonObject.getAsJsonObject("delta") ?: return null
            val content =
                if (delta.has("content") && !delta.get("content").isJsonNull) {
                    delta.get("content").asString
                } else {
                    ""
                }
            val reasoning =
                if (delta.has("reasoning_content") && !delta.get("reasoning_content").isJsonNull) {
                    delta.get("reasoning_content").asString
                } else {
                    ""
                }
            if (content.isEmpty() && reasoning.isEmpty()) null else SseDelta(content, reasoning)
        } catch (e: Exception) {
            null
        }
    }
}
