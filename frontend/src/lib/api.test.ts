import { describe, expect, it } from "vitest";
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
