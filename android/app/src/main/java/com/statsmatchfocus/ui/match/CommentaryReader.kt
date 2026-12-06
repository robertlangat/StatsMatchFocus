package com.statsmatchfocus.ui.match

import android.content.Context
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.util.Locale

/**
 * Reads text commentary aloud with the phone's installed text-to-speech engine.
 *
 * Labelled in the UI as "Read aloud (device text-to-speech)". It is not called
 * "AI-free": the voice comes from whichever TTS engine the user has installed,
 * and common engines use neural (machine-learned) voices. No audio or text is
 * sent anywhere by this class.
 */
class CommentaryReader(context: Context) : TextToSpeech.OnInitListener {
    private val tts = TextToSpeech(context.applicationContext, this)
    private val _ready = MutableStateFlow(false)
    val ready: StateFlow<Boolean> = _ready
    private val _speaking = MutableStateFlow(false)
    val speaking: StateFlow<Boolean> = _speaking

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) {
            tts.language = Locale.getDefault()
            tts.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                override fun onStart(utteranceId: String?) { _speaking.value = true }
                override fun onDone(utteranceId: String?) { if (utteranceId == LAST) _speaking.value = false }
                @Deprecated("Deprecated in Java")
                override fun onError(utteranceId: String?) { _speaking.value = false }
            })
            _ready.value = true
        }
    }

    /** Speaks [lines] in order, replacing anything currently being read. */
    fun read(lines: List<String>) {
        if (!_ready.value || lines.isEmpty()) return
        lines.forEachIndexed { i, line ->
            val id = if (i == lines.lastIndex) LAST else "line-$i"
            tts.speak(line, if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, id)
        }
    }

    fun stop() {
        tts.stop()
        _speaking.value = false
    }

    fun shutdown() = tts.shutdown()

    private companion object {
        const val LAST = "last"
    }
}
