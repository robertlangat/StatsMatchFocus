package com.statsmatchfocus.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

class ApiException(val code: Int, message: String) : IOException(message)

/**
 * Talks only to the StatsMatchFocus backend. Sports-data and push credentials
 * live on the server; the app never sees them.
 */
class ApiClient(baseUrl: String, private val client: OkHttpClient = defaultClient()) {
    private val base: HttpUrl = baseUrl.toHttpUrl()

    fun url(path: String, query: Map<String, String?> = emptyMap()): HttpUrl {
        val builder = base.newBuilder()
        path.trim('/').split('/').filter { it.isNotEmpty() }.forEach { builder.addPathSegment(it) }
        query.forEach { (k, v) -> if (!v.isNullOrBlank()) builder.addQueryParameter(k, v) }
        return builder.build()
    }

    suspend fun get(path: String, query: Map<String, String?> = emptyMap()): String = withContext(Dispatchers.IO) {
        val request = Request.Builder().url(url(path, query)).get().build()
        client.newCall(request).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw ApiException(resp.code, "HTTP ${resp.code}")
            body
        }
    }

    suspend fun put(path: String, json: String): String = withContext(Dispatchers.IO) {
        val request = Request.Builder().url(url(path))
            .put(json.toRequestBody("application/json".toMediaType())).build()
        client.newCall(request).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw ApiException(resp.code, "HTTP ${resp.code}")
            body
        }
    }

    companion object {
        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(15, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .build()

        fun friendlyError(e: Throwable): String = when (e) {
            is ApiException -> when (e.code) {
                404 -> "Not found"
                503 -> "Data is temporarily unavailable"
                in 500..599 -> "The server had a problem"
                else -> "Request failed (${e.code})"
            }
            is IOException -> "No connection to StatsMatchFocus"
            else -> e.message ?: "Something went wrong"
        }
    }
}
