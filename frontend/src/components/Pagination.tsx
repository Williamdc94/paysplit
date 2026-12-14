import { cx } from "./ui";

/** Numbered pagination: 1 … 4 5 6 … 20, with previous/next. */
export function Pagination({ page, pageSize, count, onChange }: { page: number; pageSize: number; count: number; onChange: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(count / pageSize));
  const from = count === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(count, page * pageSize);
  const items: (number | "…")[] = [];
  for (let p = 1; p <= pages; p++) {
    if (p === 1 || p === pages || Math.abs(p - page) <= 1) items.push(p);
    else if (items[items.length - 1] !== "…") items.push("…");
  }
  return (
    <nav aria-label="Pagination" className="flex flex-wrap items-center justify-between gap-3 px-3 py-3 text-xs text-muted">
      <span>
        Showing {from}–{to} of {count.toLocaleString("en-NG")} entries
      </span>
      {pages > 1 && (
        <ul className="flex items-center gap-1">
          <li>
            <button type="button" disabled={page <= 1} onClick={() => onChange(page - 1)} className="grid h-8 w-8 place-items-center rounded-full hover:bg-white disabled:opacity-40" aria-label="Previous page">‹</button>
          </li>
          {items.map((p, i) =>
            p === "…" ? (
              <li key={`gap-${i}`} aria-hidden="true" className="px-1">…</li>
            ) : (
              <li key={p}>
                <button type="button" onClick={() => onChange(p)} aria-current={p === page ? "page" : undefined}
                  className={cx("grid h-8 min-w-8 place-items-center rounded-full px-2 text-sm", p === page ? "bg-ink text-white" : "text-ink hover:bg-white")}>
                  {p}
                </button>
              </li>
            ),
          )}
          <li>
            <button type="button" disabled={page >= pages} onClick={() => onChange(page + 1)} className="grid h-8 w-8 place-items-center rounded-full hover:bg-white disabled:opacity-40" aria-label="Next page">›</button>
          </li>
        </ul>
      )}
    </nav>
  );
}
