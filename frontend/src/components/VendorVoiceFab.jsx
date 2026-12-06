import { useRef, useState } from "react";
import { api } from "../api.js";
import { useLanguage } from "../context/LanguageContext.jsx";
import { startVoiceCapture } from "../utils/voice.js";

export default function VendorVoiceFab({ vendorId, onStockUpdated }) {
  const { lang, t } = useLanguage();
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [applying, setApplying] = useState(false);
  const [toast, setToast] = useState(null);
  const recorderRef = useRef(null);

  if (!vendorId) return null;

  function handleToggleMic() {
    if (listening && recorderRef.current) {
      recorderRef.current.stop();
      return;
    }
    setToast(null);
    recorderRef.current = startVoiceCapture({
      lang,
      transcribeFn: api.transcribeVoice,
      onStart: () => setListening(true),
      onTranscribing: (flag) => setTranscribing(flag),
      onEnd: () => {
        setListening(false);
        setTranscribing(false);
        recorderRef.current = null;
      },
      onError: (msg) => setToast({ type: "error", text: msg }),
      onTranscript: async (transcript) => {
        if (!transcript) return;
        setApplying(true);
        try {
          const res = await api.vendorChatCatalog(vendorId, {
            message: transcript,
            apply: true,
          });
          setToast({ type: "success", text: res?.reply || transcript });
          if (onStockUpdated) await onStockUpdated();
        } catch (err) {
          setToast({ type: "error", text: err.message });
        } finally {
          setApplying(false);
        }
      },
    });
  }

  return (
    <div className="vendor-voice-fab-wrap">
      {toast && (
        <div
          className={`vendor-voice-toast ${toast.type === "error" ? "is-error" : "is-success"}`}
          role="status"
        >
          <span>{toast.text}</span>
          <button
            type="button"
            className="text-button"
            aria-label={t("common.close")}
            onClick={() => setToast(null)}
          >
            ✕
          </button>
        </div>
      )}
      <button
        type="button"
        className={`vendor-voice-fab${listening ? " is-recording" : ""}`}
        onClick={handleToggleMic}
        disabled={transcribing || applying}
        aria-label={t("voice.quickEntryAria")}
        title={t("voice.quickEntryAria")}
      >
        <span aria-hidden="true">{listening ? "⏹️" : transcribing || applying ? "⏳" : "🎤"}</span>
        <span>
          {listening
            ? t("chat.stopListening")
            : transcribing || applying
              ? t("chat.transcribing")
              : t("voice.quickEntryShort")}
        </span>
      </button>
    </div>
  );
}
