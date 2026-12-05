"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import Icon from "@/components/Icon";
import { getWeather } from "@/lib/api";
import { getFarmer } from "@/lib/farmer";
import { useT } from "@/lib/i18n";

const SAVED_KEY = "soils_weather";

const TIP_STYLE = {
  rain: { icon: "drop", bg: "var(--blue-bg)", color: "var(--blue)" },
  wind: { icon: "wind", bg: "var(--green-soft)", color: "var(--green)" },
  heat: { icon: "heat", bg: "var(--amber-bg)", color: "#8a5a00" },
  info: { icon: "info", bg: "var(--green-soft)", color: "var(--green)" },
};

export default function WeatherPage() {
  const router = useRouter();
  const { t, lang } = useT();
  const [data, setData] = useState(null);
  const [saved, setSaved] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async (f) => {
    setLoading(true);
    setError("");
    try {
      const w = await getWeather(f.id);
      setData(w);
      setSaved(false);
      try {
        localStorage.setItem(SAVED_KEY, JSON.stringify(w));
      } catch {}
    } catch (err) {
      try {
        const copy = JSON.parse(localStorage.getItem(SAVED_KEY) || "null");
        if (copy) {
          setData(copy);
          setSaved(true);
          return;
        }
      } catch {}
      setError(err.message || t("somethingWrong"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    const f = getFarmer();
    if (!f) return router.replace("/");
    load(f);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [router]);

  const dayName = (iso, i) =>
    i === 0 ? t("today") : new Date(iso).toLocaleDateString(lang === "en" ? "en-IN" : `${lang}-IN`, { weekday: "short" });

  return (
    <main className="page">
      <header className="topbar">
        <div>
          <h1>{t("weather")}</h1>
          <div className="sub">{data ? `${data.location} · ${t("weatherSub")}` : t("weatherSub")}</div>
        </div>
        <button type="button" className="icon-btn" aria-label={t("refresh")} disabled={loading}
          onClick={() => getFarmer() && load(getFarmer())}>
          <Icon name="refresh" size={18} />
        </button>
      </header>

      <div className="content" style={{ gap: 16 }}>
        {saved && <div className="note"><Icon name="clock" size={18} />{t("savedCopy")}</div>}
        {error && <p className="error" role="alert">{error}</p>}
        {loading && !data && <p role="status">…</p>}

        {data && (
          <>
            <div className="days">
              {data.days.map((d, i) => (
                <div key={d.date} className={`day${i === 0 ? " today" : ""}`}>
                  <div style={{ fontSize: 13, fontWeight: 700 }}>{dayName(d.date, i)}</div>
                  <Icon name={(d.rain_mm ?? 0) >= 1 ? "rain" : "sun"} size={32}
                    color={(d.rain_mm ?? 0) >= 1 ? "var(--blue)" : "#b07800"} />
                  <div style={{ fontSize: 15, fontWeight: 700, whiteSpace: "nowrap" }}>
                    {Math.round(d.temp_max)}°/{Math.round(d.temp_min)}°
                  </div>
                  <div style={{ fontSize: 12, color: "var(--muted)" }}>{t("rain")} {d.rain_mm ?? 0} mm</div>
                </div>
              ))}
            </div>

            <section style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <h2 style={{ margin: 0, fontSize: 15 }}>{t("farmAdvice")}</h2>
              {data.advice.map((a) => {
                const s = TIP_STYLE[a.kind] || TIP_STYLE.info;
                return (
                  <div key={a.title} className="card tip" style={{ padding: "12px 14px" }}>
                    <div className="tip-icon" style={{ background: s.bg, color: s.color }}>
                      <Icon name={s.icon} size={20} />
                    </div>
                    <div>
                      <div style={{ fontSize: 15, fontWeight: 600 }}>{a.title}</div>
                      <div style={{ fontSize: 13, lineHeight: 1.45, color: "var(--muted)" }}>{a.detail}</div>
                    </div>
                  </div>
                );
              })}
            </section>

            <p style={{ fontSize: 12, color: "var(--muted-2)", textAlign: "center", marginTop: "auto" }}>
              {t("forecastNote")}
            </p>
          </>
        )}
      </div>
    </main>
  );
}
