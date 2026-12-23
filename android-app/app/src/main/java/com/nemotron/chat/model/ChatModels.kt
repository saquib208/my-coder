package com.nemotron.chat.model

import com.google.gson.annotations.SerializedName
import java.util.UUID

data class ChatMessage(
    val id: String = UUID.randomUUID().toString(),
    val role: String, // "user" | "assistant"
    val content: String,
    val reasoning: String = "", // streamed reasoning_content from the model, if any
    val imageUrl: String? = null, // local content:// URI for display
    val createdAt: Long = System.currentTimeMillis()
)

data class Conversation(
    val id: String = UUID.randomUUID().toString(),
    val title: String = "New chat",
    val messages: List<ChatMessage> = emptyList(),
    val createdAt: Long = System.currentTimeMillis(),
    val updatedAt: Long = System.currentTimeMillis()
)

/** Message sent to the backend. content is String, or List<ContentPart> for vision. */
data class ApiMessage(
    val role: String,
    val content: Any
)

data class ContentPart(
    val type: String, // "text" | "image_url"
    val text: String? = null,
    @SerializedName("image_url")
    val imageUrl: ImageUrl? = null
)

data class ImageUrl(val url: String) // data:image/jpeg;base64,...

data class ApiRequest(
    val messages: List<ApiMessage>,
    val model: String,
    val temperature: Float = 0.7f,
    val top_p: Float = 0.9f,
    val max_tokens: Int = 4096,
    val stream: Boolean = true
)
