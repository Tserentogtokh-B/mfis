import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import { MetricValue } from "@/components/panels/metric-value";
import { MetricSchema, type Metric } from "@/lib/api";
import messages from "@/messages/mn.json";

const metric: Metric = {
  key: "forest_area",
  value: 12450,
  unit: "ha",
  ci95: [12080, 12820],
  confidence: "high",
  as_of: "2025-08-31",
  method: "m01_rf_v1 + area-adjusted (Olofsson 2014)",
  sources: ["sentinel2_l2a"],
  explanation_mn: "Бүсийн 38% нь ойгоор бүрхэгдсэн.",
};

function renderMn(m: Metric) {
  return render(
    <NextIntlClientProvider locale="mn" messages={messages}>
      <MetricValue metric={m} />
    </NextIntlClientProvider>,
  );
}

describe("MetricValue (§9.1: number + unit + interval + confidence + date)", () => {
  it("renders every provenance element", () => {
    renderMn(metric);
    expect(screen.getByText("12,450 га")).toBeInTheDocument();
    expect(screen.getByText(/95% итгэх завсар: 12,080–12,820/)).toBeInTheDocument();
    expect(screen.getByText("Бүсийн 38% нь ойгоор бүрхэгдсэн.")).toBeInTheDocument();
    expect(screen.getByText(/Итгэлийн түвшин: Өндөр/)).toBeInTheDocument();
    expect(screen.getByText(/2025 оны 8-р сарын 31/)).toBeInTheDocument();
  });

  it("omits the interval when the API sends none", () => {
    renderMn({ ...metric, ci95: null, confidence: "low" });
    expect(screen.queryByText(/итгэх завсар/)).not.toBeInTheDocument();
    expect(screen.getByText(/Итгэлийн түвшин: Бага/)).toBeInTheDocument();
  });
});

describe("MetricSchema", () => {
  it("rejects a metric without sources", () => {
    expect(MetricSchema.safeParse({ ...metric, sources: [] }).success).toBe(false);
  });
});
