import { defineRouting } from "next-intl/routing";

/** UI languages: Mongolian (Cyrillic) is the default, English is the fallback (CLAUDE.md §1). */
export const routing = defineRouting({
  locales: ["mn", "en"],
  defaultLocale: "mn",
  localePrefix: "always",
  // Mongolian by default; English only when the user switches (no Accept-Language redirect).
  localeDetection: false,
});

export type Locale = (typeof routing.locales)[number];

/** Narrow a route param to a supported locale (unknown values fall back to the default). */
export function toLocale(value: string): Locale {
  return (routing.locales as readonly string[]).includes(value)
    ? (value as Locale)
    : routing.defaultLocale;
}
