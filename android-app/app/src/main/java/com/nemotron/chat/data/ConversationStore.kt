package com.nemotron.chat.data

import android.content.Context
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import com.nemotron.chat.model.Conversation
import java.io.File

/** Persists all conversations as a JSON file in the app's private storage. */
class ConversationStore(context: Context) {
    private val file = File(context.filesDir, "conversations.json")
    private val gson = Gson()

    fun load(): List<Conversation> {
        return try {
            if (!file.exists()) return emptyList()
            val type = object : TypeToken<List<Conversation>>() {}.type
            val list: List<Conversation>? = gson.fromJson(file.readText(), type)
            list ?: emptyList()
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun save(conversations: List<Conversation>) {
        try {
            val tmp = File(file.parentFile, "conversations.json.tmp")
            tmp.writeText(gson.toJson(conversations))
            if (file.exists()) file.delete()
            tmp.renameTo(file)
        } catch (e: Exception) {
            // Best-effort; in-memory state remains intact.
        }
    }
}
