"use client";

import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { usePathname, useRouter } from "@/i18n/navigation";
import { routing } from "@/i18n/routing";
import { cn } from "@/lib/utils";

const LABEL: Record<string, string> = { hy: "Հայ", en: "Eng" };

export function LocaleSwitch() {
  const t = useTranslations("header");
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const params = useParams();
  return (
    <div role="group" aria-label={t("language")} className="flex rounded-full border border-rule bg-white p-0.5 text-sm">
      {routing.locales.map((l) => (
        <button
          key={l}
          type="button"
          aria-pressed={l === locale}
          onClick={() =>
            // @ts-expect-error -- pathname and params come from the current route, so they always match
            router.replace({ pathname, params }, { locale: l })
          }
          className={cn(
            "rounded-full px-3 py-1 transition-colors",
            l === locale ? "bg-ink text-white" : "text-muted-foreground hover:text-ink",
          )}
        >
          {LABEL[l]}
        </button>
      ))}
    </div>
  );
}
