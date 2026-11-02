import { useTranslations } from "next-intl";
import { Link } from "@/i18n/navigation";
import { LocaleSwitch } from "./locale-switch";

/** The wordmark is set like a film label: condensed ink with a magenta registration dot. */
export function SiteHeader({ children }: { children?: React.ReactNode }) {
  const t = useTranslations("header");
  return (
    <header className="border-b border-rule bg-paper/80 backdrop-blur supports-[backdrop-filter]:bg-paper/70">
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-4 px-4 sm:px-6">
        <Link href="/" aria-label={t("home")} className="flex items-center gap-2 rounded-md">
          <span aria-hidden className="relative inline-block size-5">
            <span className="absolute inset-0 rounded-full border border-ink" />
            <span className="absolute inset-[5px] rounded-full bg-magenta" />
            <span className="absolute left-1/2 top-[-3px] h-[26px] w-px -translate-x-1/2 bg-ink" />
            <span className="absolute top-1/2 left-[-3px] h-px w-[26px] -translate-y-1/2 bg-ink" />
          </span>
          <span className="label-condensed text-lg tracking-tight text-ink">KANA Print AI</span>
        </Link>
        <div className="ml-auto flex items-center gap-3">
          {children}
          <LocaleSwitch />
        </div>
      </div>
    </header>
  );
}
