package com.nemotron.chat.util

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.Base64
import java.io.ByteArrayOutputStream
import java.io.File

object ImageUtils {
    /**
     * Reads a local image URI, downsizes it to max 1024px, compresses to JPEG
     * and returns a base64 data URL suitable for OpenAI-style vision APIs.
     */
    fun encodeUriToDataUrl(context: Context, uriString: String): String? {
        return try {
            val uri = Uri.parse(uriString)
            val resolver = context.contentResolver

            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            resolver.openInputStream(uri)?.use { input ->
                BitmapFactory.decodeStream(input, null, bounds)
            }
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null

            val maxDim = 1024
            var sample = 1
            while (bounds.outWidth / sample > maxDim || bounds.outHeight / sample > maxDim) {
                sample *= 2
            }

            val opts = BitmapFactory.Options().apply { inSampleSize = sample }
            val bitmap: Bitmap = resolver.openInputStream(uri)?.use { input ->
                BitmapFactory.decodeStream(input, null, opts)
            } ?: return null

            val out = ByteArrayOutputStream()
            bitmap.compress(Bitmap.CompressFormat.JPEG, 85, out)
            bitmap.recycle()

            val b64 = Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
            "data:image/jpeg;base64,$b64"
        } catch (e: Exception) {
            null
        }
    }

    /** Decodes base64 image bytes from the backend and saves them to app storage. Returns a file:// URI. */
    fun saveBase64Image(context: Context, base64: String, mime: String): String? {
        return try {
            val bytes = Base64.decode(base64, Base64.DEFAULT)
            if (bytes.isEmpty()) return null
            val ext = if (mime.contains("png", ignoreCase = true)) "png" else "jpg"
            val dir = File(context.filesDir, "generated").apply { mkdirs() }
            val file = File(dir, "img_${System.currentTimeMillis()}.$ext")
            file.writeBytes(bytes)
            Uri.fromFile(file).toString()
        } catch (e: Exception) {
            null
        }
    }
}
