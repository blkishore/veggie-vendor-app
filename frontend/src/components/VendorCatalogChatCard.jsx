import { useRef, useState } from "react";
import { api, todayISO } from "../api.js";
import InfoHint from "./InfoHint.jsx";
import SpeechControls, { useSpeechSettings } from "./SpeechControls.jsx";
import { getLocalizedName, useLanguage } from "../context/LanguageContext.jsx";
import { startVoiceCapture } from "../utils/voice.js";

/**
 * Shared Vendor AI Chat & Voice Assistant for instant daily produce & category updates.
 * Typing an input like "thakali 10 kilo, urulakelangu 10kilo" and hitting Enter immediately
 * updates the catalog and today's daily stock when `autoApply` is enabled.
 */
export default function VendorCatalogChatCard({
  vendorId,
  stockDate,
  compact = false,
  onApplied,
  onCategoryDetected,
}) {
  const { lang, t } = useLanguage();
  const [chatInput, setChatInput] = useState("");
  const [autoApply, setAutoApply] = useState(true);
  const [chatListening, setChatListening] = useState(false);
  const [chatTranscribing, setChatTranscribing] = useState(false);
  const [chatParsing, setChatParsing] = useState(false);
  const [chatApplying, setChatApplying] = useState(false);
  const [chatMessages, setChatMessages] = useState([]);
  const [pendingChatItems, setPendingChatItems] = useState([]);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const chatRecorderRef = useRef(null);
  const speech = useSpeechSettings(lang);
  const effectiveDate = stockDate || todayISO();

  async function submitChatText(rawText) {
    const msg = (rawText ?? chatInput).trim();
    if (!msg || !vendorId) return;
    setError(null);
    setNotice(null);
    setChatParsing(true);
    setChatMessages((prev) => [...prev, { role: "user", text: msg }]);
    if (!rawText) setChatInput("");

    try {
      const res = await api.vendorChatCatalog(vendorId, {
        message: msg,
        apply: autoApply,
        date: effectiveDate,
      });

      const returnedItems = res.items || [];
      setChatMessages((prev) => [
        ...prev,
        { role: "assistant", text: res.reply, items: returnedItems },
      ]);

      if (autoApply && (res.applied_count || 0) > 0) {
        setPendingChatItems([]);
        setNotice(res.reply);
        if (onCategoryDetected && returnedItems[0]?.category) {
          onCategoryDetected(returnedItems[0].category);
        }
        if (onApplied) await onApplied(res);
      } else if (!autoApply) {
        setPendingChatItems(returnedItems);
      } else {
        setPendingChatItems([]);
      }

      if (speech.autoSpeak && res.reply) {
        speech.speak(res.reply);
      }
    } catch (chatError) {
      setError(chatError.message);
    } finally {
      setChatParsing(false);
    }
  }

  function handleChatVoice() {
    if (chatListening && chatRecorderRef.current) {
      chatRecorderRef.current.stop();
      return;
    }
    setError(null);
    chatRecorderRef.current = startVoiceCapture({
      lang,
      transcribeFn: api.transcribeVoice,
      onStart: () => setChatListening(true),
      onTranscribing: (flag) => setChatTranscribing(flag),
      onEnd: () => {
        setChatListening(false);
        setChatTranscribing(false);
        chatRecorderRef.current = null;
      },
      onError: (msg) => setError(msg),
      onTranscript: (transcript) => {
        const nextText = chatInput ? `${chatInput}, ${transcript}` : transcript;
        setChatInput(nextText);
        submitChatText(nextText);
      },
    });
  }

  async function handleApplyChatItems() {
    if (pendingChatItems.length === 0 || !vendorId) return;
    setError(null);
    setNotice(null);
    setChatApplying(true);
    try {
      const res = await api.vendorChatCatalog(vendorId, {
        items: pendingChatItems,
        apply: true,
        date: effectiveDate,
      });
      setPendingChatItems([]);
      setChatMessages((prev) => [
        ...prev,
        { role: "assistant", text: res.reply },
      ]);
      if (speech.autoSpeak && res.reply) {
        speech.speak(res.reply);
      }
      setNotice(res.reply);
      if (onApplied) await onApplied(res);
    } catch (applyError) {
      setError(applyError.message);
    } finally {
      setChatApplying(false);
    }
  }

  return (
    <section className="card" aria-labelledby={compact ? "vendor-quick-chat-heading" : "vendor-chat-heading"}>
      <div className="section-title-row" style={{ marginBottom: "6px" }}>
        <h4 id={compact ? "vendor-quick-chat-heading" : "vendor-chat-heading"} className="heading-with-hint">
          <span>💬 {t("chat.vendorTitle")}</span>
          <InfoHint title={t("chat.vendorTitle")} text={t("hint.vendorChat")} />
        </h4>
        <label className="checkbox-row" style={{ margin: 0, fontSize: "12.5px" }}>
          <input
            type="checkbox"
            checked={autoApply}
            onChange={(e) => setAutoApply(e.target.checked)}
          />
          <span>{t("chat.autoUpdateOnEnter")}</span>
        </label>
      </div>
      <p className="helper-text">{t("chat.vendorSub")}</p>
      {!compact && <SpeechControls speech={speech} t={t} />}

      {error && <div className="status-message error" role="alert" style={{ marginTop: "8px" }}>{error}</div>}
      {notice && <div className="status-message success" role="status" style={{ marginTop: "8px" }}>{notice}</div>}

      {chatMessages.length > 0 && (
        <div className="chat-thread" aria-live="polite" style={{ marginTop: "10px" }}>
          {(compact ? chatMessages.slice(-4) : chatMessages).map((msg, idx) => (
            <div key={idx} className={`chat-bubble ${msg.role}`}>
              <div className="chat-bubble-row">
                <div>{msg.text}</div>
                {msg.role === "assistant" && msg.text && (
                  <button
                    type="button"
                    className="ghost chat-speak-btn"
                    aria-label={t("chat.speakReply")}
                    onClick={() => speech.speak(msg.text)}
                  >
                    🔊 {t("chat.speakReply")}
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {pendingChatItems.length > 0 && (
        <div className="chat-items-preview" style={{ marginTop: "10px", marginBottom: "14px" }}>
          {pendingChatItems.map((it, idx) => {
            const action = it.action || "upsert";
            const badgeClass =
              action === "pause"
                ? "cancelled"
                : action === "resume" || !it.is_new_product
                  ? "confirmed"
                  : "pending";
            const badgeLabel =
              action === "pause"
                ? t("chat.actionPause")
                : action === "resume"
                  ? t("chat.actionResume")
                  : it.is_new_product
                    ? t("chat.newBadge")
                    : t("chat.existingBadge");
            return (
              <div key={`${it.name}-${idx}`} className="chat-item-row">
                <div style={{ flex: "1 1 180px" }}>
                  <div className="product-name">{getLocalizedName(it, lang)}</div>
                  <div className="order-actions" style={{ marginTop: "4px" }}>
                    <span className={`status-pill ${badgeClass}`}>{badgeLabel}</span>
                    {it.category && <span className="status-pill">{it.category}</span>}
                    {it.price_source && (
                      <span className="status-pill">
                        {it.price_source === "live_web" ? "🌐 Live price" : "📊 Market rate"}
                      </span>
                    )}
                  </div>
                </div>
                {action !== "pause" && (
                  <div className="order-actions">
                    <input
                      aria-label={t("products.pricePerUnit")}
                      className="form-control"
                      style={{ width: "92px" }}
                      type="number"
                      min="0"
                      step="0.5"
                      placeholder="₹"
                      value={it.price ?? ""}
                      onChange={(e) => {
                        const val = e.target.value;
                        setPendingChatItems((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, price: val === "" ? null : Number(val) } : row))
                        );
                      }}
                    />
                    <input
                      aria-label={t("products.availableStock")}
                      className="form-control"
                      style={{ width: "86px" }}
                      type="number"
                      min="0"
                      step="0.5"
                      placeholder={it.unit || "kg"}
                      value={it.stock ?? ""}
                      onChange={(e) => {
                        const val = e.target.value;
                        setPendingChatItems((prev) =>
                          prev.map((row, i) => (i === idx ? { ...row, stock: val === "" ? null : Number(val) } : row))
                        );
                      }}
                    />
                    <span className="small-note">{it.unit || "kg"}</span>
                  </div>
                )}
              </div>
            );
          })}
          <div className="button-row">
            <button
              type="button"
              className="primary"
              disabled={chatApplying}
              onClick={handleApplyChatItems}
            >
              {chatApplying && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
              {chatApplying
                ? t("chat.addingAll")
                : pendingChatItems.some((it) => it.action === "pause" || it.action === "resume")
                  ? t("chat.applyActions")
                  : t("chat.addAllCatalog")}
            </button>
            <button
              type="button"
              className="ghost"
              disabled={chatApplying}
              onClick={() => setPendingChatItems([])}
            >
              {t("common.clear")}
            </button>
          </div>
        </div>
      )}

      <form
        onSubmit={(event) => {
          event.preventDefault();
          submitChatText();
        }}
        className="gallery-form"
        style={{ marginTop: "10px" }}
      >
        <input
          aria-label={t("chat.vendorTitle")}
          placeholder={t("chat.vendorPlaceholder")}
          value={chatInput}
          onChange={(event) => setChatInput(event.target.value)}
        />
        <button className="primary" type="submit" disabled={chatParsing || chatTranscribing || !chatInput.trim()}>
          {chatParsing && <span className="loading-spinner inline-spinner" aria-hidden="true" />}
          {chatParsing
            ? t("chat.sending")
            : autoApply
              ? t("chat.sendAndUpdate")
              : t("chat.send")}
        </button>
        <button
          className="ghost"
          type="button"
          disabled={chatParsing || chatTranscribing}
          onClick={handleChatVoice}
        >
          🎤 {chatTranscribing
            ? t("chat.transcribing")
            : chatListening
              ? t("chat.stopListening")
              : t("customer.speakList")}
        </button>
      </form>
    </section>
  );
}
