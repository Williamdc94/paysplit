/**
 * Money is INTEGER KOBO everywhere in PaySplit. These helpers only convert for display and input;
 * they never use floating-point arithmetic on amounts.
 */

const BPS_DENOMINATOR = 10_000;
const grouping = new Intl.NumberFormat("en-NG", { maximumFractionDigits: 0 });

/** 85000000 -> "₦850,000"; 85000050 -> "₦850,000.50"; -5000 -> "-₦50". */
export function formatNaira(kobo: number, opts: { alwaysKobo?: boolean } = {}): string {
  if (!Number.isSafeInteger(kobo)) return "₦—";
  const sign = kobo < 0 ? "-" : "";
  const abs = Math.abs(kobo);
  const naira = Math.floor(abs / 100);
  const rest = abs % 100;
  const fraction = rest || opts.alwaysKobo ? `.${String(rest).padStart(2, "0")}` : "";
  return `${sign}₦${grouping.format(naira)}${fraction}`;
}

/** Signed version for activity lists: "+₦150,000" / "-₦850,000". */
export function formatSignedNaira(kobo: number): string {
  return kobo > 0 ? `+${formatNaira(kobo)}` : formatNaira(kobo);
}

const NAIRA_INPUT = /^\d{1,12}(\.\d{1,2})?$/;

/**
 * Parse what a user typed in naira into kobo, without floats.
 * "600,000" -> 60000000; "1,250.5" -> 125050; anything else -> null.
 */
export function parseNairaToKobo(input: string): number | null {
  const cleaned = input.replace(/[₦,\s]/g, "");
  if (!NAIRA_INPUT.test(cleaned)) return null;
  const [whole, frac = ""] = cleaned.split(".");
  return Number(whole) * 100 + Number((frac + "00").slice(0, 2));
}

/** Kobo -> the plain naira string used to pre-fill an input ("600000" or "1250.50"). */
export function koboToInput(kobo: number): string {
  const rest = kobo % 100;
  return rest ? `${Math.floor(kobo / 100)}.${String(rest).padStart(2, "0")}` : String(kobo / 100);
}

/** 1000 bps -> "10%"; 1250 -> "12.5%". */
export function formatPercent(bps: number): string {
  const whole = Math.floor(bps / 100);
  const frac = bps % 100;
  if (!frac) return `${whole}%`;
  return `${whole}.${String(frac).padStart(2, "0").replace(/0$/, "")}%`;
}

const PERCENT_INPUT = /^\d{1,3}(\.\d{1,2})?$/;

/** "12.5" -> 1250 bps; must be > 0 and <= 100. */
export function parsePercentToBps(input: string): number | null {
  const cleaned = input.replace(/[%\s]/g, "");
  if (!PERCENT_INPUT.test(cleaned)) return null;
  const [whole, frac = ""] = cleaned.split(".");
  const bps = Number(whole) * 100 + Number((frac + "00").slice(0, 2));
  return bps > 0 && bps <= BPS_DENOMINATOR ? bps : null;
}

/** floor(amount * bps / 10000), exactly like the backend (amounts stay well inside safe integers). */
export function percentOf(amountKobo: number, bps: number): number {
  return Math.floor((amountKobo * bps) / BPS_DENOMINATOR);
}

export type PreviewRule = {
  id: string;
  rule_type: "fixed" | "percent";
  fixed_amount: number | null;
  percent_bps: number | null;
  priority: number;
};

export type PreviewLine = {
  id: string;
  requested: number;
  amount: number;
  outcome: "allocated" | "skipped_insufficient_funds" | "skipped_zero_amount";
};

/**
 * Mirror of the backend split engine (splits/engine.py) for instant previews while editing.
 * Priority order, percentages of the pay-in rounded down, no partial payments, leftover unallocated.
 * The backend remains the source of truth; this only drives the live UI.
 */
export function previewSplit(payIn: number, rules: PreviewRule[]) {
  const ordered = [...rules].sort((a, b) => a.priority - b.priority);
  let remaining = payIn;
  const lines: PreviewLine[] = ordered.map((rule) => {
    const requested =
      rule.rule_type === "fixed" ? rule.fixed_amount ?? 0 : percentOf(payIn, rule.percent_bps ?? 0);
    if (requested <= 0) return { id: rule.id, requested, amount: 0, outcome: "skipped_zero_amount" };
    if (requested > remaining)
      return { id: rule.id, requested, amount: 0, outcome: "skipped_insufficient_funds" };
    remaining -= requested;
    return { id: rule.id, requested, amount: requested, outcome: "allocated" };
  });
  const allocated = lines.reduce((sum, l) => sum + l.amount, 0);
  if (allocated + remaining !== payIn) throw new Error("Split preview does not add up");
  return { lines, allocated, leftover: remaining };
}
