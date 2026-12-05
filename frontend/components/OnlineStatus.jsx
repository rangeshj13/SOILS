"use client";

import { useT } from "@/lib/i18n";
import { useOnline } from "@/lib/useOnline";

export default function OnlineStatus() {
  const online = useOnline();
  const { t } = useT();
  return (
    <span className={`status ${online ? "on" : "off"}`} role="status">
      <span className="dot" />
      {online ? t("online") : t("offline")}
    </span>
  );
}
