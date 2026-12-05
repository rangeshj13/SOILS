"use client";

/**
 * Voice in and out, using what the phone's browser already has (no app download, no server cost):
 *  - speech to text: Web Speech API (Chrome on Android supports en-IN, ta-IN, hi-IN)
 *  - text to speech: speechSynthesis, for reading answers aloud
 * Both are hidden where the browser doesn't support them.
 */
import { useCallback, useEffect, useRef, useState } from "react";

const LOCALES = { en: "en-IN", ta: "ta-IN", hi: "hi-IN" };

function Recognition() {
  if (typeof window === "undefined") return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

/**
 * @param {string} lang  en | ta | hi
 * @param {(text: string, final: boolean) => void} onText  called with the words heard so far
 */
export function useSpeechInput(lang, onText) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const recRef = useRef(null);
  const onTextRef = useRef(onText);
  onTextRef.current = onText;

  useEffect(() => setSupported(Boolean(Recognition())), []);

  const stop = useCallback(() => recRef.current?.stop(), []);

  const start = useCallback(() => {
    const Rec = Recognition();
    if (!Rec || listening) return;
    const rec = new Rec();
    rec.lang = LOCALES[lang] || "en-IN";
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;
    rec.onresult = (e) => {
      let text = "";
      let final = false;
      for (const r of e.results) {
        text += r[0].transcript;
        final = final || r.isFinal;
      }
      onTextRef.current(text.trim(), final);
    };
    rec.onerror = (e) => {
      // "no-speech" and "aborted" are normal; others (not-allowed, network) are shown
      if (e.error !== "no-speech" && e.error !== "aborted") setError(e.error);
    };
    rec.onend = () => setListening(false);
    recRef.current = rec;
    setError("");
    setListening(true);
    try {
      rec.start();
    } catch {
      setListening(false);
    }
  }, [lang, listening]);

  useEffect(() => () => recRef.current?.abort(), []);

  return { supported, listening, error, start, stop };
}

/** Read text aloud in the farmer's language. Returns {supported, speaking, speak, cancel}. */
export function useSpeechOutput(lang) {
  const [supported, setSupported] = useState(false);
  const [speakingId, setSpeakingId] = useState(null);

  useEffect(() => {
    setSupported(typeof window !== "undefined" && "speechSynthesis" in window);
    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
    };
  }, []);

  const cancel = useCallback(() => {
    window.speechSynthesis.cancel();
    setSpeakingId(null);
  }, []);

  const speak = useCallback((id, text) => {
    const synth = window.speechSynthesis;
    synth.cancel();
    // Don't read out citation markers like [1]
    const clean = text.replace(/\[\d+\]/g, "").replace(/[*#_]/g, " ");
    const u = new SpeechSynthesisUtterance(clean);
    u.lang = LOCALES[lang] || "en-IN";
    const voice = synth.getVoices().find((v) => v.lang?.toLowerCase().startsWith(u.lang.slice(0, 2).toLowerCase()));
    if (voice) u.voice = voice;
    u.rate = 0.95;
    u.onend = u.onerror = () => setSpeakingId(null);
    setSpeakingId(id);
    synth.speak(u);
  }, [lang]);

  return { supported, speakingId, speak, cancel };
}
