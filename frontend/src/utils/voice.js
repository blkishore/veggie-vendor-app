const LANG_TO_BCP47 = {
  en: "en-IN",
  ta: "ta-IN",
  hi: "hi-IN",
};

/**
 * Resolve an app language code ('en', 'ta', 'hi') to a BCP-47 speech locale.
 */
export function resolveSpeechLocale(lang = "en") {
  return LANG_TO_BCP47[lang] || "en-IN";
}

/**
 * Fallback browser SpeechRecognition helper.
 */
export function startSpeechRecognition({ lang = "en", onTranscript, onError, onStart, onEnd }) {
  const SpeechRecognition =
    typeof window !== "undefined" && (window.SpeechRecognition || window.webkitSpeechRecognition);
  if (!SpeechRecognition) {
    onError?.("Voice input isn't supported in this browser. You can type directly.");
    return null;
  }
  const recognition = new SpeechRecognition();
  recognition.lang = resolveSpeechLocale(lang);
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  onStart?.();

  recognition.onresult = (event) => {
    const transcript = event.results?.[0]?.[0]?.transcript || "";
    if (transcript) {
      onTranscript?.(transcript);
    }
    onEnd?.();
  };
  recognition.onerror = () => {
    onEnd?.();
    onError?.("Could not capture voice audio. Check microphone permissions and try again.");
  };
  recognition.onend = () => onEnd?.();
  recognition.start();
  return {
    stop: () => {
      try {
        recognition.stop();
      } catch {
        // ignore stop errors when already closed
      }
    },
  };
}

/**
 * Record audio via MediaRecorder and transcribe via backend Groq Whisper (`transcribeFn`),
 * gracefully falling back to browser SpeechRecognition if MediaRecorder is unavailable
 * or if the backend reports `voice_unavailable` (HTTP 503).
 */
export function startVoiceCapture({
  lang = "en",
  transcribeFn,
  onStart,
  onTranscribing,
  onTranscript,
  onError,
  onEnd,
  maxDurationMs = 9000,
}) {
  const canRecord =
    typeof window !== "undefined" &&
    typeof navigator !== "undefined" &&
    navigator.mediaDevices?.getUserMedia &&
    typeof window.MediaRecorder !== "undefined" &&
    typeof transcribeFn === "function";

  if (!canRecord) {
    return startSpeechRecognition({ lang, onTranscript, onError, onStart, onEnd });
  }

  let recorder = null;
  let stream = null;
  let timeoutId = null;
  let stopped = false;

  const cleanupStream = () => {
    if (timeoutId) {
      clearTimeout(timeoutId);
      timeoutId = null;
    }
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
      stream = null;
    }
  };

  const stop = () => {
    if (stopped) return;
    stopped = true;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch {
        cleanupStream();
        onEnd?.();
      }
    } else {
      cleanupStream();
      onEnd?.();
    }
  };

  navigator.mediaDevices
    .getUserMedia({ audio: true })
    .then((mediaStream) => {
      if (stopped) {
        mediaStream.getTracks().forEach((track) => track.stop());
        onEnd?.();
        return;
      }
      stream = mediaStream;
      const mimeTypes = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
      const supportedType = mimeTypes.find((type) => window.MediaRecorder.isTypeSupported?.(type));
      recorder = supportedType
        ? new window.MediaRecorder(mediaStream, { mimeType: supportedType })
        : new window.MediaRecorder(mediaStream);

      const chunks = [];
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          chunks.push(event.data);
        }
      };

      recorder.onstop = async () => {
        cleanupStream();
        const blobType = recorder?.mimeType || supportedType || "audio/webm";
        const blob = new Blob(chunks, { type: blobType });
        if (!blob.size) {
          onEnd?.();
          onError?.("No audio captured. Please speak closer to the mic and try again.");
          return;
        }
        onTranscribing?.(true);
        try {
          const result = await transcribeFn(blob, lang);
          const text = String(result?.text || "").trim();
          if (text) {
            onTranscript?.(text);
          } else {
            onError?.("Could not hear words clearly. Please try again or type.");
          }
        } catch (err) {
          if (err?.status === 503 || err?.code === "voice_unavailable") {
            onTranscribing?.(false);
            onEnd?.();
            startSpeechRecognition({ lang, onTranscript, onError, onStart, onEnd });
            return;
          }
          onError?.(err?.message || "Voice transcription failed.");
        } finally {
          onTranscribing?.(false);
          onEnd?.();
        }
      };

      recorder.onerror = () => {
        cleanupStream();
        onEnd?.();
        onError?.("Microphone recording failed. Check microphone permissions.");
      };

      onStart?.();
      recorder.start();
      timeoutId = setTimeout(() => stop(), maxDurationMs);
    })
    .catch(() => {
      cleanupStream();
      startSpeechRecognition({ lang, onTranscript, onError, onStart, onEnd });
    });

  return { stop };
}

/**
 * Return available Web Speech synthesis voices safely (empty array outside browser).
 */
export function getAvailableVoices() {
  if (typeof window === "undefined" || !window.speechSynthesis?.getVoices) {
    return [];
  }
  return window.speechSynthesis.getVoices() || [];
}

/**
 * Subscribe to browser `speechSynthesis.onvoiceschanged` updates.
 * Returns an unsubscribe callback.
 */
export function subscribeVoices(callback) {
  if (typeof window === "undefined" || !window.speechSynthesis) {
    return () => {};
  }
  const synth = window.speechSynthesis;
  const emit = () => callback?.(synth.getVoices() || []);
  emit();
  const prevHandler = synth.onvoiceschanged;
  const handler = () => {
    if (typeof prevHandler === "function") prevHandler();
    emit();
  };
  if ("onvoiceschanged" in synth) {
    synth.onvoiceschanged = handler;
  }
  return () => {
    if (synth.onvoiceschanged === handler) {
      synth.onvoiceschanged = prevHandler || null;
    }
  };
}

/**
 * Pick the best voice matching preferredName first, then app language, then default.
 */
export function pickVoice(voices = [], lang = "en", preferredName = "") {
  if (!Array.isArray(voices) || voices.length === 0) return null;
  if (preferredName) {
    const exact = voices.find((v) => v.name === preferredName);
    if (exact) return exact;
  }
  const locale = resolveSpeechLocale(lang).toLowerCase();
  const shortLang = locale.split("-")[0];
  return (
    voices.find((v) => String(v.lang || "").toLowerCase() === locale) ||
    voices.find((v) => String(v.lang || "").toLowerCase().startsWith(`${shortLang}-`)) ||
    voices.find((v) => String(v.lang || "").toLowerCase() === shortLang) ||
    voices.find((v) => v.default) ||
    voices[0]
  );
}

/**
 * Stop any ongoing speechSynthesis playback.
 */
export function stopSpeaking() {
  if (typeof window !== "undefined" && window.speechSynthesis?.cancel) {
    window.speechSynthesis.cancel();
  }
}

/**
 * Speak text aloud using `window.speechSynthesis` and `SpeechSynthesisUtterance`.
 */
export function speakText(
  text,
  { lang = "en", voiceName = "", pitch = 1, rate = 1, onStart, onEnd, onError } = {}
) {
  const clean = String(text || "").trim();
  if (
    !clean ||
    typeof window === "undefined" ||
    !window.speechSynthesis ||
    typeof window.SpeechSynthesisUtterance === "undefined"
  ) {
    return null;
  }
  const synth = window.speechSynthesis;
  synth.cancel();

  const utterThis = new window.SpeechSynthesisUtterance(clean);
  const voices = getAvailableVoices();
  const selectedVoice = pickVoice(voices, lang, voiceName);
  if (selectedVoice) {
    utterThis.voice = selectedVoice;
    utterThis.lang = selectedVoice.lang;
  } else {
    utterThis.lang = resolveSpeechLocale(lang);
  }
  const numericPitch = Number(pitch);
  const numericRate = Number(rate);
  utterThis.pitch = Number.isFinite(numericPitch) ? Math.min(2, Math.max(0.5, numericPitch)) : 1;
  utterThis.rate = Number.isFinite(numericRate) ? Math.min(2, Math.max(0.5, numericRate)) : 1;

  utterThis.onstart = () => onStart?.();
  utterThis.onend = () => onEnd?.();
  utterThis.onerror = () => onError?.();
  synth.speak(utterThis);
  return utterThis;
}
