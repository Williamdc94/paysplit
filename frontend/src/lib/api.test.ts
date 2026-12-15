import { describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";

describe("ApiError.from", () => {
  it("uses detail and code from the API", () => {
    const err = ApiError.from(403, { detail: "Verify your email address before signing in.", code: "email_not_verified" });
    expect(err.message).toBe("Verify your email address before signing in.");
    expect(err.code).toBe("email_not_verified");
  });
  it("collects field errors and uses the first as the message", () => {
    const err = ApiError.from(400, { email: ["An account with this email already exists."], phone: ["Enter a valid phone number."] });
    expect(err.fieldErrors).toEqual({ email: "An account with this email already exists.", phone: "Enter a valid phone number." });
    expect(err.message).toBe("An account with this email already exists.");
    expect(err.code).toBe("invalid");
  });
  it("falls back to a friendly message", () => {
    expect(ApiError.from(429, null).message).toMatch(/Too many attempts/);
    expect(ApiError.from(502, "<html>").message).toMatch(/our side/);
  });
});

describe("downloadFile", () => {
  it("sends the access token and saves the PDF under the given name", async () => {
    const { downloadFile, session } = await import("./api");
    session.start("access-1", "refresh-1");
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, blob: async () => new Blob(["%PDF-1.4"]) });
    vi.stubGlobal("fetch", fetchMock);
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    await downloadFile("/api/statements/?date_from=2026-12-01&date_to=2026-12-15", "statement.pdf");

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer access-1");
    expect(click).toHaveBeenCalledOnce();
    vi.unstubAllGlobals();
    session.clear();
  });

  it("turns an API error into a readable message", async () => {
    const { downloadFile, session } = await import("./api");
    session.start("access-1", "refresh-1");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "The end date can't be in the future.", code: "invalid_period" }), { status: 400 })));
    await expect(downloadFile("/api/statements/", "s.pdf")).rejects.toMatchObject({ code: "invalid_period", message: "The end date can't be in the future." });
    vi.unstubAllGlobals();
    session.clear();
  });
});
