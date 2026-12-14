import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorMessage } from "../lib/api";
import { formatDateTime } from "../lib/format";
import { keys, MONEY_KEYS, useNotifications, type Notification } from "../lib/queries";
import { cx, Spinner } from "./ui";

/** Where a notification should take you. */
export function notificationLink(n: Notification): string {
  const d = n.data ?? {};
  if (n.type === "kyc_result") return "/kyc";
  if (typeof d.allocation_id === "string") return `/transactions/alloc_${d.allocation_id.replace(/-/g, "")}`;
  if (typeof d.pay_in_id === "string") return `/transactions/payin_${d.pay_in_id.replace(/-/g, "")}`;
  if (typeof d.cycle_id === "string" || n.type === "split_completed") return "/transactions";
  return "/notifications";
}

export function NotificationIcon({ type }: { type: Notification["type"] }) {
  const style =
    type === "transfer_failed"
      ? "bg-danger-bg text-danger"
      : type === "pay_in_received"
        ? "bg-success-bg text-success"
        : "bg-primary-50 text-primary";
  const glyph = type === "transfer_failed" ? "!" : type === "pay_in_received" ? "↓" : type === "kyc_result" ? "✓" : "↗";
  return <span className={cx("grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm font-semibold", style)} aria-hidden="true">{glyph}</span>;
}

export function useMarkRead() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string | "all") =>
      id === "all" ? api("/api/notifications/read-all/", { method: "POST" }) : api(`/api/notifications/${id}/read/`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.notifications }),
  });
}

export function NotificationsBell() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const unread = useQuery({
    queryKey: keys.unread,
    queryFn: () => api<{ unread: number }>("/api/notifications/unread-count/"),
    refetchInterval: 60_000, // new pay-ins and split results show up without a reload
  });
  const list = useNotifications();
  const markRead = useMarkRead();
  const count = unread.data?.unread ?? 0;

  // When the unread count grows, money moved: refresh balances and activity too.
  const last = useRef(count);
  useEffect(() => {
    if (count > last.current) MONEY_KEYS.forEach((key) => queryClient.invalidateQueries({ queryKey: key }));
    last.current = count;
  }, [count, queryClient]);

  useEffect(() => {
    if (!open) return;
    void list.refetch();
    const onClick = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const openItem = (n: Notification) => {
    if (!n.read_at) markRead.mutate(n.id);
    setOpen(false);
    navigate(notificationLink(n));
  };

  return (
    <div ref={ref} className="relative">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-haspopup="true" aria-expanded={open}
        aria-label={count ? `Notifications, ${count} unread` : "Notifications"}
        className="relative grid h-10 w-10 place-items-center rounded-[10px] border border-line bg-white hover:bg-page">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
          <path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0" strokeLinejoin="round" />
        </svg>
        {count > 0 && (
          <span className="absolute -top-1.5 -right-1.5 grid h-5 min-w-5 place-items-center rounded-full bg-danger px-1 text-[11px] font-semibold text-white" aria-hidden="true">
            {count > 9 ? "9+" : count}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-[min(380px,calc(100vw-2rem))] overflow-hidden rounded-[14px] border border-line bg-white shadow-xl">
          <div className="flex items-center justify-between border-b border-line px-4 py-3">
            <p className="font-medium">Notifications</p>
            {count > 0 && (
              <button type="button" className="text-sm text-primary hover:underline" onClick={() => markRead.mutate("all")}>Mark all as read</button>
            )}
          </div>
          <div className="max-h-[420px] overflow-y-auto">
            {list.isPending ? (
              <div className="grid place-items-center py-10 text-primary"><Spinner /></div>
            ) : list.isError ? (
              <p className="px-4 py-8 text-center text-sm text-danger">{errorMessage(list.error)}</p>
            ) : list.data.length === 0 ? (
              <p className="px-4 py-10 text-center text-sm text-muted">You're all caught up. We'll tell you when salary arrives, a split runs, or a transfer fails.</p>
            ) : (
              <ul>
                {list.data.slice(0, 8).map((n) => (
                  <li key={n.id}>
                    <button type="button" onClick={() => openItem(n)} className={cx("flex w-full gap-3 border-b border-line px-4 py-3 text-left last:border-0 hover:bg-page", !n.read_at && "bg-primary-50/50")}>
                      <NotificationIcon type={n.type} />
                      <span className="min-w-0 flex-1">
                        <span className="flex items-start justify-between gap-2">
                          <span className={cx("text-sm", !n.read_at && "font-semibold")}>{n.title}</span>
                          {!n.read_at && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-primary" aria-label="Unread" />}
                        </span>
                        <span className="mt-0.5 line-clamp-2 block text-xs text-muted">{n.body}</span>
                        <span className="mt-1 block text-[11px] text-subtle">{formatDateTime(n.created_at)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <Link to="/notifications" onClick={() => setOpen(false)} className="block border-t border-line px-4 py-3 text-center text-sm text-primary hover:bg-page">See all notifications</Link>
        </div>
      )}
    </div>
  );
}
