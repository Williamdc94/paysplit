import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "../../lib/api";
import type { Paginated } from "../../lib/types";
import type { Notification } from "../../lib/queries";
import { formatDateTime } from "../../lib/format";
import { PageHeader } from "../../components/AppLayout";
import { NotificationIcon, notificationLink, useMarkRead } from "../../components/NotificationsBell";
import { Pagination } from "../../components/Pagination";
import { Button, Card, cx, EmptyState, ErrorState, Segmented, Skeleton } from "../../components/ui";

const PAGE_SIZE = 20;

export default function Notifications() {
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const navigate = useNavigate();
  const markRead = useMarkRead();
  const query = useQuery({
    queryKey: ["notifications", "page", page, filter],
    queryFn: () => api<Paginated<Notification>>(`/api/notifications/?page=${page}${filter === "unread" ? "&unread=true" : ""}`),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <PageHeader title="Notifications" crumb="Notifications"
        actions={<Button variant="secondary" onClick={() => markRead.mutate("all", { onSuccess: () => query.refetch() })} loading={markRead.isPending}>Mark all as read</Button>} />
      <Card className="p-3 sm:p-4">
        <div className="mb-3">
          <Segmented label="Show" value={filter} onChange={(f) => { setFilter(f); setPage(1); }} options={[{ value: "all", label: "All" }, { value: "unread", label: "Unread" }]} />
        </div>
        {query.isPending ? (
          <div className="space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-16" />)}</div>
        ) : query.isError ? (
          <ErrorState message={errorMessage(query.error)} onRetry={() => query.refetch()} />
        ) : query.data.count === 0 ? (
          <EmptyState title={filter === "unread" ? "No unread notifications" : "No notifications yet"} body="We'll let you know when salary arrives, a split completes, a transfer fails, or your KYC result is ready." />
        ) : (
          <>
            <ul className="divide-y divide-line rounded-[12px] border border-line bg-white">
              {query.data.results.map((n) => (
                <li key={n.id}>
                  <button type="button" onClick={() => { if (!n.read_at) markRead.mutate(n.id); navigate(notificationLink(n)); }}
                    className={cx("flex w-full gap-3 px-4 py-4 text-left hover:bg-page", !n.read_at && "bg-primary-50/40")}>
                    <NotificationIcon type={n.type} />
                    <span className="min-w-0 flex-1">
                      <span className={cx("block", !n.read_at && "font-semibold")}>{n.title}</span>
                      <span className="mt-0.5 block text-sm text-muted">{n.body}</span>
                    </span>
                    <span className="shrink-0 text-xs text-subtle">{formatDateTime(n.created_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
            <Pagination page={page} pageSize={PAGE_SIZE} count={query.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
