"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import ChatMessage from "@/components/ChatMessage";
import Icon from "@/components/Icon";
import OnlineStatus from "@/components/OnlineStatus";
import { ApiError, getConversation, sendFeedback, streamAsk } from "@/lib/api";
import { authEnabled, signOut } from "@/lib/auth";
import { clearFarmer, getFarmer } from "@/lib/farmer";
import { useT } from "@/lib/i18n";
import { dequeue, enqueue, readQueue } from "@/lib/offlineQueue";
import { useSpeechInput, useSpeechOutput } from "@/lib/voice";

const CONV_KEY = "soils_conversation";

const newId = () =>
  typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;

export default function ChatPage() {
  const router = useRouter();
  const { t, lang } = useT();
  const [farmer, setFarmer] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const convRef = useRef(null);
  const flushing = useRef(false);
  const endRef = useRef(null);
  const voiceLang = farmer?.language || lang;
  const mic = useSpeechInput(voiceLang, (text) => setInput(text));
  const speech = useSpeechOutput(voiceLang);

  const setConversation = (id) => {
    convRef.current = id;
    try {
      id ? localStorage.setItem(CONV_KEY, id) : localStorage.removeItem(CONV_KEY);
    } catch {}
  };

  const patch = (key, value, changes) =>
    setMessages((ms) => ms.map((m) => (m[key] === value ? { ...m, ...changes } : m)));

  /** Ask the backend and stream the answer into a new bot bubble. Throws on network failure. */
  const runStream = useCallback(async (f, clientId, question) => {
    const botKey = `bot-${clientId}`;
    setMessages((ms) => [...ms, { key: botKey, role: "assistant", content: "", streaming: true }]);
    try {
      await streamAsk(
        { farmer_id: f.id, question, conversation_id: convRef.current, client_id: clientId },
        (ev) => {
          if (ev.type === "start") setConversation(ev.conversation_id);
          else if (ev.type === "token")
            setMessages((ms) => ms.map((m) => (m.key === botKey ? { ...m, content: m.content + ev.text } : m)));
          else if (ev.type === "done")
            patch("key", botKey, { streaming: false, messageId: ev.message_id, sources: ev.sources, rating: null });
        }
      );
    } catch (err) {
      setMessages((ms) => ms.filter((m) => m.key !== botKey));
      throw err;
    }
  }, []);

  /** Send every queued question, oldest first. */
  const flushQueue = useCallback(async (f) => {
    if (flushing.current || !navigator.onLine) return;
    flushing.current = true;
    try {
      for (const q of readQueue()) {
        patch("clientId", q.clientId, { queued: false });
        try {
          await runStream(f, q.clientId, q.question);
          dequeue(q.clientId);
        } catch (err) {
          patch("clientId", q.clientId, { queued: true });
          break; // still offline or server down; try again on the next 'online' event
        }
      }
    } finally {
      flushing.current = false;
    }
  }, [runStream]);

  useEffect(() => {
    const f = getFarmer();
    if (!f) return router.replace("/");
    setFarmer(f);
    let convId = null;
    try {
      convId = localStorage.getItem(CONV_KEY);
    } catch {}
    convRef.current = convId;

    const queued = readQueue().map((q) => ({
      key: `user-${q.clientId}`, clientId: q.clientId, role: "user", content: q.question, queued: true,
    }));

    (async () => {
      let history = [];
      if (convId && navigator.onLine) {
        try {
          const conv = await getConversation(convId);
          history = conv.messages.map((m) => ({
            key: m.id, role: m.role, content: m.content, sources: m.sources,
            messageId: m.role === "assistant" ? m.id : undefined, rating: null,
          }));
        } catch (err) {
          if (err instanceof ApiError && err.status === 404) setConversation(null);
        }
      }
      setMessages([...history, ...queued]);
      flushQueue(f);
    })();

    const onOnline = () => flushQueue(f);
    window.addEventListener("online", onOnline);
    return () => window.removeEventListener("online", onOnline);
  }, [router, flushQueue]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  async function send(e) {
    e.preventDefault();
    const question = input.trim();
    if (!question || !farmer || busy) return;
    setInput("");
    setError("");
    const clientId = newId();
    const userMsg = { key: `user-${clientId}`, clientId, role: "user", content: question };

    const queueIt = () => {
      enqueue({ clientId, question, conversationId: convRef.current, queuedAt: Date.now() });
      patch("clientId", clientId, { queued: true });
    };

    if (!navigator.onLine) {
      setMessages((ms) => [...ms, { ...userMsg, queued: true }]);
      enqueue({ clientId, question, conversationId: convRef.current, queuedAt: Date.now() });
      return;
    }

    setMessages((ms) => [...ms, userMsg]);
    setBusy(true);
    try {
      await runStream(farmer, clientId, question);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || (err.status === 404 && /farmer/i.test(err.message)))) {
        await logout(); // logged out, or the saved profile no longer exists: set up again
        return;
      }
      if (err instanceof ApiError) {
        setError(err.status === 429 ? t("tooMany") : err.message || t("somethingWrong"));
        setMessages((ms) => ms.filter((m) => m.clientId !== clientId));
        setInput(question);
      } else {
        queueIt(); // network dropped mid-request: keep it and send later
      }
    } finally {
      setBusy(false);
    }
  }

  async function rate(messageId, rating) {
    patch("messageId", messageId, { rating });
    try {
      await sendFeedback(messageId, rating);
    } catch {}
  }

  async function logout() {
    speech.supported && speech.cancel();
    await signOut();
    clearFarmer();
    setConversation(null);
    router.replace("/");
  }

  function newChat() {
    setConversation(null);
    setMessages((ms) => ms.filter((m) => m.queued));
  }

  return (
    <main className="page">
      <header className="topbar">
        <div>
          <h1>{t("askTitle")}</h1>
          {farmer && (
            <div className="sub">{[farmer.crops?.slice(0, 2).join(", "), farmer.district].filter(Boolean).join(" · ")}</div>
          )}
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <OnlineStatus />
          <button type="button" className="icon-btn" aria-label={t("newChat")} onClick={newChat}>
            <Icon name="plus" size={18} />
          </button>
          {authEnabled && (
            <button type="button" className="icon-btn" aria-label={t("logout")} onClick={logout}>
              <Icon name="logout" size={18} />
            </button>
          )}
        </div>
      </header>

      <div className="messages" aria-live="polite">
        {messages.length === 0 && <p className="empty">{t("emptyChat")}</p>}
        {messages.map((m) => (
          <ChatMessage key={m.key} msg={m} onRate={(r) => rate(m.messageId, r)} speech={speech} />
        ))}
        <div ref={endRef} />
      </div>

      {error && <p className="error" role="alert" style={{ padding: "0 16px" }}>{error}</p>}
      {mic.error && <p className="error" role="alert" style={{ padding: "0 16px" }}>{t("voiceError")}</p>}

      <form className="composer" onSubmit={send}>
        {mic.supported && (
          <button type="button" className={`icon-btn mic${mic.listening ? " on" : ""}`}
            aria-label={mic.listening ? t("stopListening") : t("speak")} aria-pressed={mic.listening}
            onClick={mic.listening ? mic.stop : mic.start}>
            <Icon name={mic.listening ? "stop" : "mic"} size={20} />
          </button>
        )}
        <label style={{ flex: 1, display: "flex" }}>
          <span className="sr-only">{t("typeQuestion")}</span>
          <input className="input" value={input} onChange={(e) => setInput(e.target.value)}
            placeholder={mic.listening ? t("listening") : t("typeQuestion")} maxLength={2000} />
        </label>
        <button type="submit" className="icon-btn send" aria-label={t("send")} disabled={busy || !input.trim()}>
          <Icon name="send" size={20} />
        </button>
      </form>
    </main>
  );
}
