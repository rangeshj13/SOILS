"use client";

import { useState } from "react";

import Icon from "@/components/Icon";
import { useT } from "@/lib/i18n";

/**
 * @param {{
 *   msg: {role: string, content: string, sources?: {title: string, page?: number}[], queued?: boolean,
 *         streaming?: boolean, messageId?: string, rating?: 1|-1|null},
 *   onRate: (rating: 1|-1) => void,
 *   speech?: {supported: boolean, speakingId: string|null, speak: (id: string, text: string) => void, cancel: () => void}
 * }} props
 */
export default function ChatMessage({ msg, onRate, speech }) {
  const { t } = useT();
  const [openSource, setOpenSource] = useState(null);

  if (msg.role === "user") {
    return (
      <>
        <div className={`bubble user${msg.queued ? " queued" : ""}`}>{msg.content}</div>
        {msg.queued && (
          <div className="queued-note">
            <Icon name="clock" size={13} /> {t("waiting")}
          </div>
        )}
      </>
    );
  }

  return (
    <div className="bot-wrap">
      <div className={`bubble bot${msg.streaming ? " typing" : ""}`}>{msg.content}</div>
      {msg.sources?.length > 0 && (
        <div className="sources">
          {msg.sources.map((s, i) => (
            <button type="button" className="source" key={i} aria-expanded={openSource === i}
              onClick={() => setOpenSource(openSource === i ? null : i)}>
              <Icon name="doc" size={13} />
              [{i + 1}] {s.title}
              {s.page ? ` · p.${s.page}` : ""}
            </button>
          ))}
        </div>
      )}
      {openSource !== null && msg.sources?.[openSource]?.snippet && (
        <blockquote className="snippet">
          <div className="label" style={{ fontSize: 12 }}>
            {t("source")} [{openSource + 1}] · {t("page")} {msg.sources[openSource].page ?? "–"}
          </div>
          {msg.sources[openSource].snippet}
        </blockquote>
      )}
      {msg.messageId && !msg.streaming && (
        <div style={{ display: "flex", gap: 6 }}>
          {speech?.supported && (
            speech.speakingId === msg.messageId ? (
              <button type="button" className="icon-btn" aria-label={t("stopReading")} onClick={speech.cancel}>
                <Icon name="stop" size={18} />
              </button>
            ) : (
              <button type="button" className="icon-btn" aria-label={t("readAloud")}
                onClick={() => speech.speak(msg.messageId, msg.content)}>
                <Icon name="speaker" size={18} />
              </button>
            )
          )}
          <button type="button" className="icon-btn" aria-label={t("helpful")}
            aria-pressed={msg.rating === 1} onClick={() => onRate(1)}>
            <Icon name="up" size={18} />
          </button>
          <button type="button" className="icon-btn" aria-label={t("notHelpful")}
            aria-pressed={msg.rating === -1} onClick={() => onRate(-1)}>
            <Icon name="down" size={18} />
          </button>
        </div>
      )}
    </div>
  );
}
