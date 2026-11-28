import { useCallback, useEffect, useState } from "react";
import { speakText, stopSpeaking, subscribeVoices } from "../utils/voice.js";

/**
 * Shared state hook for Web Speech synthesis (`window.speechSynthesis`).
 */
export function useSpeechSettings(lang) {
  const [voices, setVoices] = useState([]);
  const [voiceName, setVoiceName] = useState("");
  const [pitch, setPitch] = useState(1);
  const [rate, setRate] = useState(1);
  const [autoSpeak, setAutoSpeak] = useState(false);

  useEffect(() => {
    const unsubscribe = subscribeVoices((loaded) => setVoices(loaded));
    return () => {
      unsubscribe();
      stopSpeaking();
    };
  }, []);

  const speak = useCallback(
    (text) => speakText(text, { lang, voiceName, pitch, rate }),
    [lang, voiceName, pitch, rate],
  );

  return {
    voices,
    voiceName,
    setVoiceName,
    pitch,
    setPitch,
    rate,
    setRate,
    autoSpeak,
    setAutoSpeak,
    speak,
    stopSpeaking,
  };
}

/**
 * Compact browser SpeechSynthesis controls (auto-speak toggle + voice/pitch/rate).
 */
export default function SpeechControls({ speech, t }) {
  return (
    <div className="speech-controls-bar">
      <label className="speech-auto-toggle">
        <input
          type="checkbox"
          checked={speech.autoSpeak}
          onChange={(e) => speech.setAutoSpeak(e.target.checked)}
        />
        <span>{t("chat.autoSpeak")}</span>
      </label>

      <details className="speech-settings-details">
        <summary>🔊 {t("chat.voiceSettings")}</summary>
        <div className="speech-settings-grid">
          <div className="field">
            <label>{t("chat.voiceLabel")}</label>
            <select
              value={speech.voiceName}
              onChange={(e) => speech.setVoiceName(e.target.value)}
            >
              <option value="">Auto ({speech.voices.length})</option>
              {speech.voices.map((voice) => (
                <option key={`${voice.name}-${voice.lang}`} value={voice.name}>
                  {voice.name} ({voice.lang}){voice.default ? " — DEFAULT" : ""}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label>
              {t("chat.pitchLabel")}: {Number(speech.pitch).toFixed(1)}
            </label>
            <input
              type="range"
              min="0.5"
              max="2"
              step="0.1"
              value={speech.pitch}
              onChange={(e) => speech.setPitch(Number(e.target.value))}
            />
          </div>
          <div className="field">
            <label>
              {t("chat.rateLabel")}: {Number(speech.rate).toFixed(1)}x
            </label>
            <input
              type="range"
              min="0.5"
              max="2"
              step="0.1"
              value={speech.rate}
              onChange={(e) => speech.setRate(Number(e.target.value))}
            />
          </div>
        </div>
      </details>
    </div>
  );
}
