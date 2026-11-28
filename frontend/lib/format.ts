/**
 * Number, area and date formatting (CLAUDE.md §6.4, §9.2).
 * Every displayed number goes through here so units and separators are consistent.
 */

export type AppLocale = "mn" | "en";

const MN_MONTHS = [
  "1-р сар",
  "2-р сар",
  "3-р сар",
  "4-р сар",
  "5-р сар",
  "6-р сар",
  "7-р сар",
  "8-р сар",
  "9-р сар",
  "10-р сар",
  "11-р сар",
  "12-р сар",
] as const;

const UNIT_LABELS: Record<AppLocale, Record<string, string>> = {
  mn: {
    ha: "га",
    km2: "км²",
    pct: "%",
    mg_ha: "Mg/га",
    t_co2e: "t CO₂e",
    t_c_ha: "t C/га",
    count: "илрэл",
    z: "σ",
    fwi: "FWI",
  },
  en: {
    ha: "ha",
    km2: "km²",
    pct: "%",
    mg_ha: "Mg/ha",
    t_co2e: "t CO₂e",
    t_c_ha: "t C/ha",
    count: "detections",
    z: "σ",
    fwi: "FWI",
  },
};

const numberFormats = new Map<string, Intl.NumberFormat>();

function numberFormat(locale: AppLocale, digits: number): Intl.NumberFormat {
  const key = `${locale}:${digits}`;
  let nf = numberFormats.get(key);
  if (!nf) {
    nf = new Intl.NumberFormat(locale, {
      maximumFractionDigits: digits,
      minimumFractionDigits: 0,
    });
    numberFormats.set(key, nf);
  }
  return nf;
}

/** Format a number with locale grouping, e.g. 1243840 -> "1,243,840". */
export function formatNumber(value: number, locale: AppLocale = "mn", digits = 0): string {
  if (!Number.isFinite(value)) return "—";
  return numberFormat(locale, digits).format(value);
}

/** Human unit label for an API unit code ("ha" -> "га"). Unknown units pass through. */
export function unitLabel(unit: string, locale: AppLocale = "mn"): string {
  return UNIT_LABELS[locale][unit] ?? unit;
}

/** Default decimals per unit (anomaly z-scores need two). */
const UNIT_DIGITS: Record<string, number> = { z: 2, fwi: 1, mg_ha: 1 };

/** Value + unit, e.g. "12,450 га" or "−0.44 σ". */
export function formatQuantity(
  value: number,
  unit: string,
  locale: AppLocale = "mn",
  digits = UNIT_DIGITS[unit] ?? 0,
): string {
  const sign = unit === "z" && value > 0 ? "+" : "";
  return `${sign}${formatNumber(value, locale, digits)} ${unitLabel(unit, locale)}`;
}

/** Hectares with a km² equivalent for large areas, e.g. "1,243,840 га (12,438 км²)". */
export function formatArea(ha: number, locale: AppLocale = "mn"): string {
  const base = formatQuantity(ha, "ha", locale);
  if (ha < 10_000) return base;
  return `${base} (${formatQuantity(ha / 100, "km2", locale)})`;
}

/** 95 % interval, e.g. "12,080–12,820". */
export function formatInterval(ci: readonly [number, number], locale: AppLocale = "mn"): string {
  return `${formatNumber(ci[0], locale)}–${formatNumber(ci[1], locale)}`;
}

/** Percentage of a share in 0–1, e.g. 0.042 -> "4.2%". */
export function formatPercent(share: number, locale: AppLocale = "mn", digits = 1): string {
  return `${formatNumber(share * 100, locale, digits)}%`;
}

/** Share and absolute value together (§9.2), e.g. "4.2% буюу 520 га". */
export function formatShareAndArea(
  share: number,
  ha: number,
  locale: AppLocale = "mn",
): string {
  const joiner = locale === "mn" ? " буюу " : " or ";
  return `${formatPercent(share, locale)}${joiner}${formatQuantity(ha, "ha", locale)}`;
}

/** Parse "YYYY-MM-DD" without timezone shifts. */
function parseIsoDate(iso: string): { y: number; m: number; d: number } {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return { y, m, d };
}

/** Date with Mongolian month names, e.g. "2025 оны 8-р сарын 31". */
export function formatDate(iso: string, locale: AppLocale = "mn"): string {
  const { y, m, d } = parseIsoDate(iso);
  if (!y || !m || !d) return "—";
  if (locale === "mn") return `${y} оны ${MN_MONTHS[m - 1]}ын ${d}`;
  return new Intl.DateTimeFormat("en", {
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  }).format(Date.UTC(y, m - 1, d));
}

const MN_WEEKDAYS = ["Ням", "Даваа", "Мягмар", "Лхагва", "Пүрэв", "Баасан", "Бямба"] as const;

/** Today's local date for the header strip, e.g. "2026.11.27 • Баасан". */
export function formatToday(date: Date, locale: AppLocale = "mn"): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  const weekday =
    locale === "mn"
      ? MN_WEEKDAYS[date.getDay()]
      : new Intl.DateTimeFormat("en", { weekday: "long" }).format(date);
  return `${y}.${m}.${d} • ${weekday}`;
}

/** Month label, e.g. "8-р сар". */
export function monthLabel(month: number, locale: AppLocale = "mn"): string {
  if (locale === "mn") return MN_MONTHS[month - 1] ?? "—";
  return new Intl.DateTimeFormat("en", { month: "long", timeZone: "UTC" }).format(
    Date.UTC(2000, month - 1, 1),
  );
}

/** Instant in Ulaanbaatar time (UTC+8), e.g. "2026 оны 11-р сарын 27, 18:21". */
export function formatDateTime(iso: string, locale: AppLocale = "mn"): string {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "—";
  const local = new Date(t + 8 * 3600 * 1000); // fixed UTC+8, no DST in Mongolia
  const day = local.toISOString().slice(0, 10);
  const hm = local.toISOString().slice(11, 16);
  return `${formatDate(day, locale)}, ${hm}`;
}

/** Elapsed time, e.g. "5 мин өмнө" / "3 h ago"; ``labels`` come from messages (live.*). */
export function formatAgo(
  iso: string,
  now: number,
  labels: { justNow: string; minutes: (n: number) => string; hours: (n: number) => string },
): string {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "—";
  const minutes = Math.max(0, Math.round((now - t) / 60_000));
  if (minutes < 1) return labels.justNow;
  if (minutes < 60) return labels.minutes(minutes);
  return labels.hours(Math.round(minutes / 60));
}
