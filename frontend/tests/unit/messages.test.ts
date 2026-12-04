import { describe, expect, it } from "vitest";

import en from "@/messages/en.json";
import mn from "@/messages/mn.json";

function entries(obj: object, prefix = ""): [string, string][] {
  return Object.entries(obj).flatMap(([k, v]): [string, string][] =>
    typeof v === "object" ? entries(v, `${prefix}${k}.`) : [[`${prefix}${k}`, v]],
  );
}

describe("message catalogues (§9.2)", () => {
  it("mn and en define exactly the same keys", () => {
    expect(entries(en).map(([k]) => k).sort()).toEqual(entries(mn).map(([k]) => k).sort());
  });

  it("only omits the two optional Mongolian photo captions", () => {
    const emptyKeys = (messages: object) =>
      entries(messages).filter(([, value]) => !value.trim()).map(([key]) => key).sort();
    expect(emptyKeys(mn)).toEqual(["landing.gallery.credit", "landing.hero.photo"]);
    expect(emptyKeys(en)).toEqual([]);
  });

  it("contains the mandatory disclaimer (§9.5)", () => {
    expect(mn.footer.disclaimer).toBe(
      "Энэ нь шийдэл гаргахад туслах төсөл бөгөөд албан ёсны ой зохион байгуулалтын төлөвлөгөө биш.",
    );
  });
});
