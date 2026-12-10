import { afterEach, describe, expect, it, vi } from "vitest";

import { filenameFromDisposition, saveBlob } from "@/lib/download";

describe("filenameFromDisposition", () => {
  it("reads Django's attachment header", () => {
    expect(filenameFromDisposition('attachment; filename="MFIS_report_1_20261211.pdf"')).toBe(
      "MFIS_report_1_20261211.pdf",
    );
  });

  it("prefers the RFC 5987 name", () => {
    expect(
      filenameFromDisposition("attachment; filename=\"x.pdf\"; filename*=UTF-8''%D0%BE%D0%B9.pdf"),
    ).toBe("ой.pdf");
  });

  it("returns null without a file name", () => {
    expect(filenameFromDisposition(null)).toBeNull();
    expect(filenameFromDisposition("inline")).toBeNull();
  });
});

describe("saveBlob", () => {
  afterEach(() => vi.restoreAllMocks());

  it("clicks a hidden blob link with the download name", () => {
    const create = vi.fn(() => "blob:mfis/1");
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    saveBlob(new Blob(["%PDF"], { type: "application/pdf" }), "report.pdf");
    expect(create).toHaveBeenCalledOnce();
    expect(click).toHaveBeenCalledOnce();
    const link = click.mock.contexts[0] as HTMLAnchorElement;
    expect(link.download).toBe("report.pdf");
    expect(link.href).toBe("blob:mfis/1");
    expect(document.body.contains(link)).toBe(false);
  });
});
