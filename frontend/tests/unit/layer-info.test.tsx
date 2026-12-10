import { fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import { LayerInfoButton } from "@/components/panels/layer-info";
import { CONTEXT_LAYER_INFO, MODULE_CATALOG, type LayerInfo } from "@/lib/catalog";
import en from "@/messages/en.json";
import mn from "@/messages/mn.json";

const ALL: [string, LayerInfo][] = [
  ...Object.entries(CONTEXT_LAYER_INFO),
  ...MODULE_CATALOG.flatMap((m) => m.layers.map((l): [string, LayerInfo] => [l.slug, l.info])),
];

function keysOf(info: LayerInfo): string[] {
  const colors = info.colors;
  const colorKeys =
    colors.kind === "text"
      ? [colors.key]
      : colors.kind === "ramp"
        ? [colors.lowKey, colors.highKey, ...(colors.extra ?? []).map((s) => s.labelKey)]
        : colors.items.map((s) => s.labelKey);
  return [info.what, info.source, ...(info.note ? [info.note] : []), ...colorKeys];
}

function lookup(messages: object, key: string): unknown {
  return key.split(".").reduce<unknown>((node, part) => (node as Record<string, unknown> | undefined)?.[part], messages);
}

describe("layer descriptions", () => {
  it("cover every layer of the menu", () => {
    expect(ALL.length).toBe(4 + MODULE_CATALOG.reduce((n, m) => n + m.layers.length, 0));
  });

  it.each(ALL)("%s has every text in Mongolian and English", (_slug, info) => {
    for (const key of keysOf(info)) {
      expect(typeof lookup(mn, key), `mn ${key}`).toBe("string");
      expect(typeof lookup(en, key), `en ${key}`).toBe("string");
    }
  });

  it("says the slider changes a layer only when the timeline actually does", () => {
    // pickLayer(): yearly layers show that year; cumulative ramps fade years after it.
    const year = ["ndvi-summer", "burn-severity", "health-z", "active-fires"];
    const upTo = ["national-loss-year", "disturbance-year", "loss-year", "burn-year"];
    for (const [slug, info] of ALL) {
      const expected = year.includes(slug) ? "year" : upTo.includes(slug) ? "upTo" : undefined;
      expect(info.timeline, slug).toBe(expected);
    }
  });
});

describe("LayerInfoButton", () => {
  function setup(onOpenChange = vi.fn(), open = false, rowClick = vi.fn()) {
    const info = MODULE_CATALOG[0].layers.find((l) => l.slug === "forest-mask")!.info;
    render(
      <NextIntlClientProvider locale="mn" messages={mn}>
        <div onClick={rowClick}>
          <label>
            <input type="checkbox" aria-label="toggle" />
            <LayerInfoButton name="Ойн маск (30 м)" info={info} open={open} onOpenChange={onOpenChange} />
          </label>
        </div>
      </NextIntlClientProvider>,
    );
    return onOpenChange;
  }

  it("is a labelled button that reports its state", () => {
    setup();
    const button = screen.getByRole("button", { name: "«Ойн маск (30 м)» давхаргын тайлбар" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("opens without reaching the row around it or toggling the layer", () => {
    const rowClick = vi.fn();
    const onOpenChange = setup(vi.fn(), false, rowClick);
    fireEvent.click(screen.getByRole("button", { name: /давхаргын тайлбар/ }));
    expect(onOpenChange).toHaveBeenCalledWith(true);
    expect(rowClick).not.toHaveBeenCalled();
    expect((screen.getByRole("checkbox", { name: "toggle" }) as HTMLInputElement).checked).toBe(false);
  });

  it("shows the description sections when open", () => {
    setup(vi.fn(), true);
    expect(screen.getByText("Юуг харуулдаг")).toBeTruthy();
    expect(screen.getByText("MFIS өөрсдөө тооцсон")).toBeTruthy();
    expect(screen.getByText("30 м")).toBeTruthy();
    expect(screen.getByText("Дунд")).toBeTruthy();
  });
});
