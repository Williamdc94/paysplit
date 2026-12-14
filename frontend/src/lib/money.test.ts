import { describe, expect, it } from "vitest";
import {
  formatNaira,
  formatPercent,
  formatSignedNaira,
  koboToInput,
  parseNairaToKobo,
  parsePercentToBps,
  percentOf,
  previewSplit,
  type PreviewRule,
} from "./money";

const NAIRA = 100;

describe("formatNaira", () => {
  it("formats whole naira without kobo", () => {
    expect(formatNaira(850_000 * NAIRA)).toBe("₦850,000");
    expect(formatNaira(0)).toBe("₦0");
  });
  it("shows kobo only when present", () => {
    expect(formatNaira(85_000_050)).toBe("₦850,000.50");
    expect(formatNaira(105)).toBe("₦1.05");
    expect(formatNaira(100, { alwaysKobo: true })).toBe("₦1.00");
  });
  it("handles negatives and signs", () => {
    expect(formatNaira(-5_000)).toBe("-₦50");
    expect(formatSignedNaira(15_000_000)).toBe("+₦150,000");
    expect(formatSignedNaira(-15_000_000)).toBe("-₦150,000");
  });
});

describe("parseNairaToKobo", () => {
  it("parses naira input into integer kobo without floats", () => {
    expect(parseNairaToKobo("600,000")).toBe(60_000_000);
    expect(parseNairaToKobo("₦1,250.5")).toBe(125_050);
    expect(parseNairaToKobo("0.29")).toBe(29); // 0.29 * 100 would be 28.999… as a float
    expect(parseNairaToKobo("19.99")).toBe(1_999);
  });
  it("rejects anything that is not a plain amount", () => {
    for (const bad of ["", "abc", "1.234", "-5", "1e5", "12..3"]) expect(parseNairaToKobo(bad)).toBeNull();
  });
  it("round-trips through koboToInput", () => {
    for (const kobo of [100, 125_050, 60_000_000, 1_999]) expect(parseNairaToKobo(koboToInput(kobo))).toBe(kobo);
  });
});

describe("percent helpers", () => {
  it("formats and parses basis points", () => {
    expect(formatPercent(1000)).toBe("10%");
    expect(formatPercent(1250)).toBe("12.5%");
    expect(formatPercent(1255)).toBe("12.55%");
    expect(parsePercentToBps("12.5")).toBe(1250);
    expect(parsePercentToBps("100")).toBe(10_000);
    expect(parsePercentToBps("0")).toBeNull();
    expect(parsePercentToBps("100.01")).toBeNull();
  });
  it("rounds down to the kobo", () => {
    expect(percentOf(99_999, 3333)).toBe(33_329); // 33329.6667 -> 33329
  });
});

describe("previewSplit (mirror of the backend engine)", () => {
  const fixed = (id: string, naira: number, priority: number): PreviewRule => ({
    id, rule_type: "fixed", fixed_amount: naira * NAIRA, percent_bps: null, priority,
  });
  const pct = (id: string, bps: number, priority: number): PreviewRule => ({
    id, rule_type: "percent", fixed_amount: null, percent_bps: bps, priority,
  });

  it("matches the 600k example from the brief", () => {
    const result = previewSplit(600_000 * NAIRA, [
      pct("emergency", 1000, 1), fixed("mum", 100_000, 2), fixed("brother", 50_000, 3), fixed("savings", 200_000, 4),
    ]);
    expect(result.lines.map((l) => l.amount)).toEqual([60_000, 100_000, 50_000, 200_000].map((n) => n * NAIRA));
    expect(result.allocated).toBe(410_000 * NAIRA);
    expect(result.leftover).toBe(190_000 * NAIRA);
  });

  it("skips a rule it cannot fully cover and continues (no partial payments)", () => {
    const result = previewSplit(100_000 * NAIRA, [fixed("a", 80_000, 1), fixed("b", 30_000, 2), fixed("c", 20_000, 3)]);
    expect(result.lines.map((l) => l.outcome)).toEqual(["allocated", "skipped_insufficient_funds", "allocated"]);
    expect(result.leftover).toBe(0);
  });

  it("runs in priority order and always adds up", () => {
    const result = previewSplit(99_999, [pct("b", 3333, 2), pct("a", 3333, 1), pct("c", 3334, 3)]);
    expect(result.lines.map((l) => l.id)).toEqual(["a", "b", "c"]);
    expect(result.allocated + result.leftover).toBe(99_999);
  });
});
