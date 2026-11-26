"use client";

import { useLocale } from "next-intl";

import type { AppLocale } from "./format";

/** Current UI locale narrowed to the supported set. */
export function useAppLocale(): AppLocale {
  return useLocale() === "en" ? "en" : "mn";
}
