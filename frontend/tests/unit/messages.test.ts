import { describe, expect, it } from "vitest";

import en from "@/messages/en.json";
import mn from "@/messages/mn.json";

function keys(obj: object, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === "object" ? keys(v as object, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

describe("message catalogues (§9.2)", () => {
  it("mn and en define exactly the same keys", () => {
    expect(keys(en).sort()).toEqual(keys(mn).sort());
  });

  it("has no empty strings", () => {
    for (const [k, v] of Object.entries(mn)) expect(v, k).toBeTruthy();
  });

  it("contains the mandatory disclaimer (§9.5)", () => {
    expect(mn.footer.disclaimer).toBe(
      "Энэ нь шийдвэр дэмжих төсөл бөгөөд албан ёсны ой зохион байгуулалтын төлөвлөгөө биш.",
    );
  });
});
