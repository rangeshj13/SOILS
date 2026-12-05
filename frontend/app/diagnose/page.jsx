"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import Icon from "@/components/Icon";
import { diagnose } from "@/lib/api";
import { compressImage } from "@/lib/compressImage";
import { getFarmer } from "@/lib/farmer";
import { useT } from "@/lib/i18n";

export default function DiagnosePage() {
  const router = useRouter();
  const { t } = useT();
  const fileRef = useRef(null);
  const [farmer, setFarmer] = useState(null);
  const [crop, setCrop] = useState("");
  const [photo, setPhoto] = useState(null);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const f = getFarmer();
    if (!f) return router.replace("/");
    setFarmer(f);
    setCrop(f.crops?.[0] || "");
  }, [router]);

  useEffect(() => () => photo && URL.revokeObjectURL(photo.url), [photo]);

  async function onFile(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !farmer) return;
    setError("");
    setResult(null);
    setLoading(true);
    try {
      const small = await compressImage(file);
      setPhoto(small);
      setResult(await diagnose(farmer.id, small.blob, crop || undefined));
    } catch (err) {
      setError(err.message || t("somethingWrong"));
    } finally {
      setLoading(false);
    }
  }

  const pct = (x) => `${Math.round(x * 100)}%`;

  return (
    <main className="page">
      <header className="topbar">
        <div>
          <h1>{t("cropDoctor")}</h1>
          <div className="sub">{t("doctorSub")}</div>
        </div>
      </header>

      <div className="content">
        <input ref={fileRef} type="file" accept="image/*" capture="environment" onChange={onFile}
          className="sr-only" id="leaf-input" />

        <div className="photo">
          {photo ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={photo.url} alt="Leaf photo" />
          ) : (
            <label htmlFor="leaf-input" className="btn btn-dashed" style={{ cursor: "pointer" }}>
              <Icon name="camera" size={20} /> {t("takePhoto")}
            </label>
          )}
        </div>

        {farmer?.crops?.length > 1 && (
          <div className="pills" role="group" aria-label={t("cropOfPhoto")}>
            {farmer.crops.map((c) => (
              <button key={c} type="button" className="pill" aria-pressed={crop === c} onClick={() => setCrop(c)}>
                {c}
              </button>
            ))}
          </div>
        )}

        {photo && (
          <div style={{ fontSize: 12, color: "var(--muted)", marginTop: -6 }}>
            {t("compressed")}: {photo.originalKb} KB → {photo.compressedKb} KB
          </div>
        )}

        {loading && <p role="status">{t("checking")}</p>}
        {error && <p className="error" role="alert">{error}</p>}

        {result && result.top_k.length === 0 && (
          <>
            <div className="note">
              <Icon name="info" size={18} />
              <span>{t("notCovered")} {result.advice}</span>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <button type="button" className="btn btn-secondary" onClick={() => fileRef.current?.click()}>
                {t("retake")}
              </button>
              <Link className="btn btn-primary" href="/chat">{t("ask")}</Link>
            </div>
          </>
        )}

        {result && result.top_k.length > 0 && (
          <>
            <section className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                <div>
                  <div className="label" style={{ textTransform: "uppercase", letterSpacing: 0.6, fontSize: 12 }}>
                    {t("mostLikely")}
                  </div>
                  <div style={{ fontSize: 21, fontWeight: 700 }}>{result.label}</div>
                </div>
                <div style={{ fontSize: 22, fontWeight: 700, color: "var(--green)" }}>{pct(result.confidence)}</div>
              </div>
              <div className="bar"><div style={{ width: pct(result.confidence) }} /></div>
              <div style={{ display: "flex", flexDirection: "column", gap: 8, borderTop: "1px solid var(--line)", paddingTop: 8 }}>
                <div className="label" style={{ fontSize: 12 }}>{t("others")}</div>
                {result.top_k.slice(1).map((k) => (
                  <div className="row" key={k.label}><span>{k.label}</span><span>{pct(k.confidence)}</span></div>
                ))}
              </div>
            </section>

            <div className="note">
              <Icon name="info" size={18} />
              <span>{result.advice} {result.demo || result.model === "demo" ? t("demoModel") : t("guessNote")}</span>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <button type="button" className="btn btn-secondary" onClick={() => fileRef.current?.click()}>
                {t("retake")}
              </button>
              <Link className="btn btn-primary" href="/chat">{t("askAbout")}</Link>
            </div>
          </>
        )}
      </div>
    </main>
  );
}
