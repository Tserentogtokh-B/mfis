import { describe, expect, it } from "vitest";

import {
  formatArea,
  formatDate,
  formatInterval,
  formatNumber,
  formatPercent,
  formatQuantity,
  formatShareAndArea,
  monthLabel,
  unitLabel,
} from "@/lib/format";

describe("format (CLAUDE.md §6.4, §9.2)", () => {
  it("groups thousands with Intl mn", () => {
    expect(formatNumber(1243840)).toBe("1,243,840");
    expect(formatNumber(12.345, "mn", 1)).toBe("12.3");
    expect(formatNumber(Number.NaN)).toBe("—");
  });

  it("labels units in Mongolian and English", () => {
    expect(unitLabel("ha")).toBe("га");
    expect(unitLabel("mg_ha")).toBe("Mg/га");
    expect(unitLabel("ha", "en")).toBe("ha");
    expect(unitLabel("unknown")).toBe("unknown");
    expect(formatQuantity(12450, "ha")).toBe("12,450 га");
  });

  it("adds km² for large areas", () => {
    expect(formatArea(1243840)).toBe("1,243,840 га (12,438 км²)");
    expect(formatArea(520)).toBe("520 га");
  });

  it("formats intervals and shares with absolute values", () => {
    expect(formatInterval([12080, 12820])).toBe("12,080–12,820");
    expect(formatPercent(0.042)).toBe("4.2%");
    expect(formatShareAndArea(0.042, 520)).toBe("4.2% буюу 520 га");
    expect(formatShareAndArea(0.042, 520, "en")).toBe("4.2% or 520 ha");
  });

  it("uses Mongolian month names without timezone shifts", () => {
    expect(formatDate("2025-08-31")).toBe("2025 оны 8-р сарын 31");
    expect(formatDate("2025-01-01T00:00:00+08:00")).toBe("2025 оны 1-р сарын 1");
    expect(formatDate("2025-08-31", "en")).toBe("Aug 31, 2025");
    expect(monthLabel(12)).toBe("12-р сар");
    expect(formatDate("garbage")).toBe("—");
  });
});
