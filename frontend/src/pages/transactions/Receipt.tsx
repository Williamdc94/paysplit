import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError, downloadFile, errorMessage } from "../../lib/api";
import { formatNaira, formatPercent } from "../../lib/money";
import { formatDateTime, formatMonth, kindLabel, statusMeta } from "../../lib/format";
import { keys } from "../../lib/queries";
import { PageHeader } from "../../components/AppLayout";
import { Badge, Button, Card, cx, ErrorState, LoadingState, LogoMark } from "../../components/ui";

type Destination = {
  type: "collection_account" | "wallet" | "beneficiary";
  id?: string | null;
  name: string;
  bank_name?: string;
  account_number?: string;
  account_name?: string;
  category?: string;
};

type Detail = {
  id: string;
  kind: "pay_in" | "wallet" | "beneficiary";
  direction: "in" | "out";
  title: string;
  status: string;
  reference: string;
  amount: number;
  requested_amount?: number;
  fee: number;
  gross_amount?: number;
  rule?: { type: "fixed" | "percent"; value: number; name: string };
  failure_reason?: string;
  occurred_at: string;
  completed_at: string | null;
  cycle_key: string;
  cycle_pay_in_amount?: number;
  counted_in_split?: boolean;
  destination: Destination;
};

export default function Receipt() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const query = useQuery({ queryKey: keys.transaction(id), queryFn: () => api<Detail>(`/api/transactions/${encodeURIComponent(id)}/`) });

  if (query.isPending) return <LoadingState label="Loading receipt…" />;
  if (query.isError)
    return (
      <>
        <PageHeader title="Receipt" crumb="Transactions" />
        <ErrorState
          message={query.error instanceof ApiError && query.error.status === 404 ? "We couldn't find this transaction." : errorMessage(query.error)}
          onRetry={query.error instanceof ApiError && query.error.status === 404 ? undefined : () => query.refetch()}
        />
      </>
    );

  const t = query.data;
  const status = statusMeta(t.status);
  const skipped = t.status.startsWith("skipped");
  const rows: [string, React.ReactNode][] = [
    ["Reference", <span className="font-mono text-xs break-all">{t.reference}</span>],
    ["Date", formatDateTime(t.occurred_at)],
    ["Type", t.kind === "pay_in" ? "Salary pay-in" : t.kind === "wallet" ? "Move to savings wallet" : "Bank transfer to beneficiary"],
    ["Pay cycle", formatMonth(t.cycle_key, "long")],
  ];
  if (t.rule) {
    const basis = t.rule.type === "percent" && t.cycle_pay_in_amount ? ` of ${formatNaira(t.cycle_pay_in_amount)}` : "";
    rows.push(["Split rule", `${t.rule.name ? `${t.rule.name}: ` : ""}${t.rule.type === "fixed" ? formatNaira(t.rule.value) : formatPercent(t.rule.value)}${basis}`]);
  }
  if (t.destination.type === "beneficiary") {
    rows.push(["Recipient", t.destination.account_name || t.destination.name]);
    rows.push(["Bank", `${t.destination.bank_name} · ${t.destination.account_number}`]);
  } else if (t.destination.type === "wallet") {
    rows.push(["Wallet", t.destination.name]);
  } else {
    rows.push(["Paid into", `${t.destination.bank_name} · ${t.destination.account_number}`]);
  }
  if (t.kind === "pay_in") {
    rows.push(["Amount sent", formatNaira(t.gross_amount ?? t.amount)]);
    rows.push(["Pay-in fee", formatNaira(t.fee)]);
    rows.push(["Counted in split", t.counted_in_split ? "Yes" : "No: arrived after this month's split; it stays unallocated"]);
  } else if (t.kind === "beneficiary") {
    rows.push(["Transfer fee", formatNaira(t.fee)]);
    if (!skipped) rows.push(["Total from salary account", formatNaira(t.amount + t.fee)]);
  }
  if (skipped && t.requested_amount) rows.push(["Requested", `${formatNaira(t.requested_amount)} (not enough left when this rule ran, so nothing was sent)`]);
  if (t.failure_reason) rows.push(["Reason", t.failure_reason]);
  if (t.completed_at && t.kind !== "pay_in") rows.push(["Completed", formatDateTime(t.completed_at)]);

  return (
    <>
      <div className="print:hidden">
        <PageHeader title="Receipt" crumb="Transactions"
          actions={
            <>
              <Button variant="secondary" onClick={() => navigate(-1)}>Back</Button>
              <Button variant="secondary" onClick={() => window.print()}>Print</Button>
              <DownloadReceipt id={t.id} reference={t.reference} />
            </>
          } />
      </div>
      <Card className="mx-auto max-w-[560px] overflow-hidden print:max-w-none print:border-0">
        <div className="flex flex-col items-center bg-gradient-to-b from-primary-50 to-white px-6 pt-8 pb-6 text-center">
          <span className="flex items-center gap-2 text-sm font-semibold"><LogoMark className="h-6 w-6" /> PaySplit receipt</span>
          <p className={cx("mt-6 text-[36px] font-semibold", skipped && "text-muted line-through decoration-2")}>
            {t.direction === "in" ? "+" : "-"}
            {formatNaira(skipped ? t.requested_amount ?? 0 : t.amount)}
          </p>
          <p className="mt-1 text-muted">
            {t.direction === "in" ? "Received from salary" : `To ${t.title}`} · {kindLabel(t.kind)}
          </p>
          <div className="mt-3"><Badge tone={status.tone}>{status.label}</Badge></div>
        </div>
        <dl className="divide-y divide-line border-t border-line">
          {rows.map(([label, value]) => (
            <div key={label} className="grid grid-cols-[150px_1fr] gap-4 px-6 py-3.5 text-sm">
              <dt className="text-muted">{label}</dt>
              <dd className="text-right font-medium">{value}</dd>
            </div>
          ))}
        </dl>
        <p className="border-t border-line px-6 py-4 text-center text-xs text-muted">
          Every movement is recorded in PaySplit's double-entry ledger. Quote the reference above if you contact support.
        </p>
      </Card>
      <p className="mt-6 text-center text-sm print:hidden">
        <Link to="/transactions" className="text-primary hover:underline">All transactions</Link>
      </p>
    </>
  );
}

function DownloadReceipt({ id, reference }: { id: string; reference: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <span className="flex flex-col items-end gap-1">
      <Button loading={busy} onClick={async () => {
        setBusy(true);
        setError(null);
        try {
          await downloadFile(`/api/transactions/${encodeURIComponent(id)}/receipt.pdf`, `paysplit-receipt-${reference}.pdf`);
        } catch (err) {
          setError(errorMessage(err));
        } finally {
          setBusy(false);
        }
      }}>Download PDF</Button>
      {error && <span role="alert" className="text-xs text-danger">{error}</span>}
    </span>
  );
}
