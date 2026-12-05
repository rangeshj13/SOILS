"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import Icon from "@/components/Icon";
import { createFarmer, getMe } from "@/lib/api";
import { authEnabled, getAccessToken, normalisePhone, sendOtp, verifyOtp } from "@/lib/auth";
import { getFarmer, saveFarmer } from "@/lib/farmer";
import { LANGUAGES, setLang, useT } from "@/lib/i18n";

/** Phone number -> SMS code -> logged in. Only shown when Supabase login is configured. */
function PhoneLogin({ onDone }) {
  const { t, lang } = useT();
  const [phone, setPhone] = useState("");
  const [sentTo, setSentTo] = useState(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(e) {
    e.preventDefault();
    const e164 = normalisePhone(phone);
    if (!e164) return setError(t("badPhone"));
    setBusy(true);
    setError("");
    try {
      await sendOtp(e164);
      setSentTo(e164);
    } catch (err) {
      setError(err.message || t("somethingWrong"));
    } finally {
      setBusy(false);
    }
  }

  async function verify(e) {
    e.preventDefault();
    if (!/^\d{6}$/.test(code.trim())) return setError(t("badCode"));
    setBusy(true);
    setError("");
    try {
      await verifyOtp(sentTo, code.trim());
      await onDone();
    } catch (err) {
      setError(err.message || t("somethingWrong"));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={sentTo ? verify : send} className="content" style={{ padding: "28px 20px 24px", gap: 22 }} noValidate>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <div style={{ width: 40, height: 40, borderRadius: 12, background: "var(--green)", display: "flex",
          alignItems: "center", justifyContent: "center" }}>
          <Icon name="leaf" size={22} color="#fff" />
        </div>
        <div style={{ fontSize: 20, fontWeight: 700 }}>{t("appName")}</div>
      </div>
      <div className="pills">
        {LANGUAGES.map((l) => (
          <button key={l.id} type="button" className="pill" aria-pressed={lang === l.id} onClick={() => setLang(l.id)}>
            {l.label}
          </button>
        ))}
      </div>
      <div>
        <h1 style={{ margin: 0, fontSize: 26, lineHeight: 1.2 }}>{t("phoneTitle")}</h1>
        <p style={{ margin: "6px 0 0", color: "var(--muted)", lineHeight: 1.45 }}>{t("phoneSub")}</p>
      </div>
      {!sentTo ? (
        <label className="field">
          <span className="label">{t("phoneLabel")}</span>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <span className="input" style={{ width: "auto", flex: "none", display: "flex", alignItems: "center" }}>+91</span>
            <input className="input" type="tel" inputMode="numeric" autoComplete="tel-national" value={phone}
              onChange={(e) => setPhone(e.target.value)} placeholder={t("phonePh")} maxLength={14} required />
          </div>
        </label>
      ) : (
        <>
          <p style={{ margin: 0, color: "var(--muted)" }}>{t("codeSent")} {sentTo}</p>
          <label className="field">
            <span className="label">{t("codeLabel")}</span>
            <input className="input" type="text" inputMode="numeric" autoComplete="one-time-code" value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} maxLength={6} required
              style={{ letterSpacing: 6, fontSize: 20 }} />
          </label>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <button type="submit" className="btn btn-primary btn-block" style={{ minHeight: 54 }} disabled={busy}>
        {sentTo ? t("verify") : t("sendCode")} <Icon name="arrow" size={18} />
      </button>
      {sentTo && (
        <button type="button" className="btn btn-secondary btn-block"
          onClick={() => { setSentTo(null); setCode(""); setError(""); }}>
          {t("changeNumber")}
        </button>
      )}
    </form>
  );
}

const CROPS = ["Paddy", "Tomato", "Chilli", "Banana", "Coconut", "Sugarcane", "Cotton", "Groundnut"];

export default function Onboarding() {
  const router = useRouter();
  const { t, lang } = useT();
  const [name, setName] = useState("");
  const [district, setDistrict] = useState("");
  const [crops, setCrops] = useState([]);
  const [coords, setCoords] = useState(null);
  const [locMsg, setLocMsg] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  // "checking" until we know whether a phone login is needed first
  const [step, setStep] = useState(authEnabled ? "checking" : "profile");

  /** After login: go to chat if this phone already has a profile, else show the profile form. */
  async function afterLogin() {
    const me = await getMe();
    if (me) {
      saveFarmer(me);
      if (me.language) setLang(me.language);
      router.replace("/chat");
    } else {
      setStep("profile");
    }
  }

  useEffect(() => {
    if (getFarmer()) {
      router.replace("/chat");
      return;
    }
    if (!authEnabled) return;
    (async () => {
      try {
        if (await getAccessToken()) await afterLogin();
        else setStep("phone");
      } catch {
        setStep("phone");
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [router]);

  function toggleCrop(crop) {
    setCrops((cs) => (cs.includes(crop) ? cs.filter((c) => c !== crop) : [...cs, crop]));
  }

  function useLocation() {
    if (!navigator.geolocation) return setLocMsg(t("locationFailed"));
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({ lat: +pos.coords.latitude.toFixed(4), lon: +pos.coords.longitude.toFixed(4) });
        setLocMsg(t("locationSaved"));
      },
      () => setLocMsg(t("locationFailed")),
      { timeout: 10000 }
    );
  }

  async function submit(e) {
    e.preventDefault();
    if (!name.trim()) return setError(t("nameRequired"));
    setSaving(true);
    setError("");
    try {
      const farmer = await createFarmer({
        name: name.trim(),
        language: lang,
        district: district.trim() || undefined,
        crops,
        ...(coords || {}),
      });
      saveFarmer(farmer);
      router.push("/chat");
    } catch (err) {
      setError(err.message || t("somethingWrong"));
      setSaving(false);
    }
  }

  if (step === "checking") return <main className="page" style={{ paddingBottom: 0 }} />;
  if (step === "phone") {
    return (
      <main className="page" style={{ paddingBottom: 0 }}>
        <PhoneLogin onDone={afterLogin} />
      </main>
    );
  }

  return (
    <main className="page" style={{ paddingBottom: 0 }}>
      <form onSubmit={submit} className="content" style={{ padding: "28px 20px 24px", gap: 22 }} noValidate>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ width: 40, height: 40, borderRadius: 12, background: "var(--green)", display: "flex",
            alignItems: "center", justifyContent: "center" }}>
            <Icon name="leaf" size={22} color="#fff" />
          </div>
          <div style={{ fontSize: 20, fontWeight: 700 }}>{t("appName")}</div>
        </div>

        <div>
          <h1 style={{ margin: 0, fontSize: 26, lineHeight: 1.2 }}>{t("setupTitle")}</h1>
          <p style={{ margin: "6px 0 0", color: "var(--muted)", lineHeight: 1.45 }}>{t("setupSub")}</p>
        </div>

        <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="label" style={{ marginBottom: 8 }}>{t("language")}</legend>
          <div className="pills">
            {LANGUAGES.map((l) => (
              <button key={l.id} type="button" className="pill" aria-pressed={lang === l.id}
                onClick={() => setLang(l.id)}>
                {l.label}
              </button>
            ))}
          </div>
        </fieldset>

        <label className="field">
          <span className="label">{t("yourName")}</span>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)}
            placeholder={t("namePh")} autoComplete="name" required />
        </label>

        <label className="field">
          <span className="label">{t("district")}</span>
          <input className="input" value={district} onChange={(e) => setDistrict(e.target.value)}
            placeholder={t("districtPh")} />
        </label>

        <div className="field">
          <button type="button" className="btn btn-dashed" onClick={useLocation}>
            <Icon name="pin" size={18} /> {t("useLocation")}
          </button>
          {locMsg && <span style={{ fontSize: 13, color: "var(--muted)" }} role="status">{locMsg}</span>}
        </div>

        <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="label" style={{ marginBottom: 8 }}>{t("crops")}</legend>
          <div className="pills">
            {CROPS.map((c) => (
              <button key={c} type="button" className="pill" aria-pressed={crops.includes(c)}
                onClick={() => toggleCrop(c)}>
                {c}
              </button>
            ))}
          </div>
        </fieldset>

        {error && <p className="error" role="alert">{error}</p>}

        <button type="submit" className="btn btn-primary btn-block" style={{ minHeight: 54 }} disabled={saving}>
          {t("start")} <Icon name="arrow" size={18} />
        </button>
        <p style={{ margin: "-10px 0 0", textAlign: "center", fontSize: 12, color: "var(--muted-2)" }}>
          {authEnabled ? "" : t("noPassword")}
        </p>
      </form>
    </main>
  );
}
