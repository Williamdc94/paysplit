const TZ = "Africa/Lagos";

export function formatDate(iso: string | null | undefined, style: "short" | "long" = "short"): string {
  if (!iso) return "—";
  const d = iso.length === 10 ? new Date(`${iso}T12:00:00`) : new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return style === "long"
    ? d.toLocaleDateString("en-NG", { timeZone: TZ, weekday: "long", day: "numeric", month: "long", year: "numeric" })
    : d.toLocaleDateString("en-NG", { timeZone: TZ, day: "numeric", month: "short", year: "numeric" });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return `${formatDate(iso)} | ${d.toLocaleTimeString("en-NG", { timeZone: TZ, hour: "2-digit", minute: "2-digit" })}`;
}

/** "2026-12" -> "Dec 26" (charts) or "December 2026" (long). */
export function formatMonth(cycleKey: string, style: "short" | "long" = "short"): string {
  const [y, m] = cycleKey.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("en-NG", style === "long" ? { month: "long", year: "numeric" } : { month: "short", year: "2-digit" });
}

export function greeting(now = new Date()): string {
  const hour = Number(now.toLocaleString("en-GB", { timeZone: TZ, hour: "2-digit", hour12: false }));
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

type Tone = "success" | "danger" | "warning" | "info" | "neutral";

/** Human label + colour for every transaction/allocation status. */
export function statusMeta(status: string): { label: string; tone: Tone } {
  switch (status) {
    case "received":
    case "settled":
    case "succeeded":
      return { label: "Success", tone: "success" };
    case "pending_transfer":
    case "processing":
      return { label: "Processing", tone: "warning" };
    case "failed":
      return { label: "Failed", tone: "danger" };
    case "reversed":
      return { label: "Reversed", tone: "danger" };
    case "skipped_insufficient_funds":
      return { label: "Skipped: low funds", tone: "neutral" };
    case "skipped_zero_amount":
      return { label: "Skipped", tone: "neutral" };
    default:
      return { label: status, tone: "neutral" };
  }
}

export function kindLabel(kind: string): string {
  return kind === "pay_in" ? "Salary" : kind === "wallet" ? "Savings" : "Transfer";
}
