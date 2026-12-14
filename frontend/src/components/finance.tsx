import { Link } from "react-router-dom";
import type { FeedItem, Wallet } from "../lib/queries";
import { formatNaira, formatSignedNaira } from "../lib/money";
import { formatDateTime, kindLabel, statusMeta } from "../lib/format";
import { Badge, ChevronRight, cx, Skeleton } from "./ui";

/* ---------- Wallet look (by category) ---------- */

const WALLET_THEMES = [
  { match: /vacat|travel|trip|holiday/i, bg: "from-[#e9f8ec] to-white", icon: "bg-[#1f9d3a]", glyph: "plane" },
  { match: /emerg|rainy|buffer/i, bg: "from-[#fdece6] to-white", icon: "bg-[#f25a24]", glyph: "pulse" },
  { match: /invest|wealth|stock/i, bg: "from-[#f1eafd] to-white", icon: "bg-[#8b46e8]", glyph: "bag" },
  { match: /rent|house|home/i, bg: "from-[#e5f8fb] to-white", icon: "bg-[#0fa3b8]", glyph: "home" },
  { match: /school|educ|fees/i, bg: "from-[#fdf5e3] to-white", icon: "bg-[#d98e04]", glyph: "book" },
] as const;
const DEFAULT_THEME = { bg: "from-primary-50 to-white", icon: "bg-primary", glyph: "coin" } as const;

export function walletTheme(wallet: Pick<Wallet, "name" | "category">) {
  const text = `${wallet.category} ${wallet.name}`;
  return WALLET_THEMES.find((t) => t.match.test(text)) ?? DEFAULT_THEME;
}

const GLYPHS: Record<string, string> = {
  plane: "M2 13l8-2 4-8h2l-2 8 6 1 1-2h1.5l-.5 3.5.5 3.5H21l-1-2-6 1 2 8h-2l-4-8-8-2z",
  pulse: "M3 12h4l2-5 4 10 2-5h6",
  bag: "M6 8h12l1 12H5L6 8zm3 0V6a3 3 0 0 1 6 0v2",
  home: "M4 11 12 4l8 7v9h-5v-6H9v6H4z",
  book: "M5 4h10a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zm0 13a3 3 0 0 1 3-3h10",
  coin: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zm0 4v8m-2.5-6h4a1.5 1.5 0 0 1 0 3h-3a1.5 1.5 0 0 0 0 3h4",
};

export function WalletIcon({ wallet, size = "md" }: { wallet: Pick<Wallet, "name" | "category">; size?: "sm" | "md" }) {
  const theme = walletTheme(wallet);
  const filled = theme.glyph === "plane";
  return (
    <span className={cx("grid shrink-0 place-items-center rounded-[10px] text-white", theme.icon, size === "md" ? "h-11 w-11" : "h-9 w-9")} aria-hidden="true">
      <svg viewBox="0 0 24 24" className={size === "md" ? "h-6 w-6" : "h-5 w-5"} fill={filled ? "currentColor" : "none"} stroke={filled ? "none" : "currentColor"} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d={GLYPHS[theme.glyph]} />
      </svg>
    </span>
  );
}

/* ---------- Activity table (dashboard, destinations, transactions) ---------- */

export function ActivityTable({ items, loading, compact = false }: { items: FeedItem[] | undefined; loading?: boolean; compact?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-[12px] border border-line bg-white">
      <table className="w-full min-w-[640px] text-left text-sm">
        <caption className="sr-only">Money movements</caption>
        <thead className="text-xs text-muted">
          <tr className="border-b border-line">
            <th scope="col" className="px-4 py-3 font-medium">{compact ? "Destination / Rule" : "Reference"}</th>
            {!compact && <th scope="col" className="px-4 py-3 font-medium">Destination</th>}
            <th scope="col" className="px-4 py-3 font-medium">Category</th>
            <th scope="col" className="px-4 py-3 font-medium">Date</th>
            <th scope="col" className="px-4 py-3 font-medium">Status</th>
            <th scope="col" className="px-4 py-3 font-medium">Amount</th>
            <th scope="col" className="w-10 px-2 py-3"><span className="sr-only">Open receipt</span></th>
          </tr>
        </thead>
        <tbody>
          {loading && !items
            ? Array.from({ length: 4 }).map((_, i) => (
                <tr key={i} className="border-b border-line last:border-0">
                  <td colSpan={compact ? 6 : 7} className="px-4 py-3.5"><Skeleton className="h-5" /></td>
                </tr>
              ))
            : items?.map((item) => <ActivityRow key={item.id} item={item} compact={compact} />)}
        </tbody>
      </table>
    </div>
  );
}

function ActivityRow({ item, compact }: { item: FeedItem; compact: boolean }) {
  const status = statusMeta(item.status);
  const skipped = item.status.startsWith("skipped");
  const failed = item.status === "failed" || item.status === "reversed";
  return (
    <tr className="relative border-b border-line last:border-0 hover:bg-page">
      {!compact && <td className="px-4 py-3.5 font-mono text-xs text-muted">{item.reference}</td>}
      <td className="px-4 py-3.5">
        <span className="flex items-center gap-2.5">
          <span className={cx("grid h-6 w-6 shrink-0 place-items-center rounded-full text-[11px]", item.direction === "in" ? "bg-success-bg text-success" : "bg-primary-50 text-primary")} aria-hidden="true">
            {item.direction === "in" ? "↓" : "↑"}
          </span>
          <span className="truncate">{item.title || kindLabel(item.kind)}</span>
        </span>
      </td>
      <td className="px-4 py-3.5"><Badge>{kindLabel(item.kind)}</Badge></td>
      <td className="px-4 py-3.5 whitespace-nowrap text-muted">{formatDateTime(item.occurred_at)}</td>
      <td className="px-4 py-3.5"><Badge tone={status.tone}>{status.label}</Badge></td>
      <td className={cx("px-4 py-3.5 font-medium whitespace-nowrap", skipped || failed ? "text-muted line-through decoration-1" : item.direction === "in" ? "text-success" : "text-primary-600")}>
        {skipped ? formatNaira(item.amount) : formatSignedNaira(item.signed_amount)}
      </td>
      <td className="px-2 py-3.5">
        {/* The whole row is clickable via this link's stretched hit area. */}
        <Link to={`/transactions/${item.id}`} className="grid h-8 w-8 place-items-center rounded-md text-muted after:absolute after:inset-0 hover:text-ink" aria-label={`Receipt for ${item.title || kindLabel(item.kind)}, ${formatNaira(item.amount)}`}>
          <ChevronRight />
        </Link>
      </td>
    </tr>
  );
}

/* ---------- Progress bar toward a target ---------- */

export function TargetProgress({ balance, target }: { balance: number; target: number | null }) {
  if (!target) return <p className="text-xs text-muted">No target set</p>;
  const pct = Math.min(100, Math.floor((balance * 100) / target));
  return (
    <div>
      <div className="mb-1.5 flex justify-between text-xs">
        <span className="text-muted">Target: {formatNaira(target)}</span>
        <span className="font-semibold">{pct}%</span>
      </div>
      <div className="h-3 overflow-hidden rounded-full bg-line/70" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Progress to target">
        <div className="h-full rounded-full bg-[repeating-linear-gradient(135deg,#171918_0_6px,#2c2f2e_6px_12px)]" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
