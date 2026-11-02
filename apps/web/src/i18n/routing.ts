import { defineRouting } from "next-intl/routing";

export const routing = defineRouting({
  locales: ["hy", "en"],
  defaultLocale: "hy",
  localePrefix: "as-needed",
  // the demo is for Armenia: "/" is always Armenian; English is one click away, never guessed from the browser
  localeDetection: false,
});
