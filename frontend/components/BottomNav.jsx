"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import Icon from "@/components/Icon";
import { useT } from "@/lib/i18n";

const TABS = [
  { href: "/chat", icon: "chat", key: "ask" },
  { href: "/diagnose", icon: "leaf", key: "cropDoctor" },
  { href: "/weather", icon: "cloud", key: "weather" },
];

export default function BottomNav() {
  const path = usePathname();
  const { t } = useT();
  if (path === "/") return null; // onboarding has no nav
  return (
    <nav className="nav" aria-label="Main">
      {TABS.map((tab) => (
        <Link key={tab.href} href={tab.href} aria-current={path.startsWith(tab.href) ? "page" : undefined}>
          <Icon name={tab.icon} size={22} />
          {t(tab.key)}
        </Link>
      ))}
    </nav>
  );
}
