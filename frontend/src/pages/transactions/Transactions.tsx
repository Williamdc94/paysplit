import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { downloadFile, errorMessage } from "../../lib/api";
import { useBeneficiaries, useFeed, useWallets } from "../../lib/queries";
import { PageHeader } from "../../components/AppLayout";
import { ActivityTable } from "../../components/finance";
import { Pagination } from "../../components/Pagination";
import { Button, Card, EmptyState, ErrorState, FormError, Modal, Segmented, SelectField, TextField } from "../../components/ui";
import { SearchBox } from "../dashboard/Dashboard";

type Kind = "all" | "pay_in" | "wallet" | "beneficiary";
const PAGE_SIZE = 15;

export default function Transactions() {
  const [params, setParams] = useSearchParams();
  const wallets = useWallets();
  const beneficiaries = useBeneficiaries();

  const kind = (params.get("kind") as Kind) || "all";
  const status = params.get("status") || "all";
  const wallet = params.get("wallet") || undefined;
  const beneficiary = params.get("beneficiary") || undefined;
  const dateFrom = params.get("date_from") || "";
  const dateTo = params.get("date_to") || "";
  const page = Number(params.get("page") || 1);
  const [search, setSearch] = useState(params.get("search") || "");
  const [statementOpen, setStatementOpen] = useState(false);

  const update = (changes: Record<string, string | undefined>) =>
    setParams((p) => {
      for (const [k, v] of Object.entries(changes)) {
        if (v && v !== "all") p.set(k, v);
        else p.delete(k);
      }
      if (!("page" in changes)) p.delete("page");
      return p;
    });

  // Debounce typing into the URL.
  useEffect(() => {
    const t = setTimeout(() => {
      if ((params.get("search") || "") !== search.trim()) update({ search: search.trim() || undefined });
    }, 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const feed = useFeed({
    kind: wallet || beneficiary ? undefined : kind,
    status,
    wallet,
    beneficiary,
    search: params.get("search") || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    page,
    page_size: PAGE_SIZE,
  });

  const scopeName = wallet
    ? wallets.data?.find((w) => w.id === wallet)?.name ?? "this wallet"
    : beneficiary
      ? beneficiaries.data?.find((b) => b.id === beneficiary)?.name ?? "this beneficiary"
      : null;
  const filtered = status !== "all" || kind !== "all" || dateFrom || dateTo || params.get("search") || scopeName;

  return (
    <>
      <PageHeader title="Transactions" crumb="Transactions"
        actions={<Button variant="secondary" onClick={() => setStatementOpen(true)}>Download statement</Button>} />
      <StatementDialog open={statementOpen} onClose={() => setStatementOpen(false)} initialFrom={dateFrom} initialTo={dateTo} />
      <Card className="p-3 sm:p-4">
        <div className="flex flex-wrap items-end justify-between gap-3 px-1 pb-4">
          {scopeName ? (
            <p className="flex items-center gap-3 text-sm">
              Showing activity for <strong>{scopeName}</strong>
              <Button size="sm" variant="secondary" onClick={() => update({ wallet: undefined, beneficiary: undefined })}>Show all</Button>
            </p>
          ) : (
            <Segmented<Kind> label="Transaction type" value={kind} onChange={(k) => update({ kind: k })}
              options={[{ value: "all", label: "All" }, { value: "pay_in", label: "Salary in" }, { value: "wallet", label: "Wallets" }, { value: "beneficiary", label: "Transfers" }]} />
          )}
          <div className="flex flex-wrap items-end gap-2">
            <SearchBox value={search} onChange={setSearch} label="Search by name or reference" />
            <SelectField label="Status" className="w-40 [&_label]:sr-only [&_select]:h-9 [&_select]:text-sm" value={status} onChange={(e) => update({ status: e.target.value })}>
              <option value="all">All statuses</option>
              <option value="success">Success</option>
              <option value="pending">Processing</option>
              <option value="failed">Failed / reversed</option>
              <option value="skipped">Skipped</option>
            </SelectField>
            <TextField label="From" type="date" className="w-40 [&_input]:h-9 [&_input]:text-sm [&_label]:text-xs" value={dateFrom} max={dateTo || undefined} onChange={(e) => update({ date_from: e.target.value })} />
            <TextField label="To" type="date" className="w-40 [&_input]:h-9 [&_input]:text-sm [&_label]:text-xs" value={dateTo} min={dateFrom || undefined} onChange={(e) => update({ date_to: e.target.value })} />
          </div>
        </div>

        {feed.isError ? (
          <ErrorState message={errorMessage(feed.error)} onRetry={() => feed.refetch()} />
        ) : feed.data?.count === 0 ? (
          <div className="rounded-[12px] border border-line bg-white">
            <EmptyState
              title={filtered ? "No transactions match these filters" : "No transactions yet"}
              body={filtered ? "Try a different filter or date range." : "When your salary arrives, the pay-in and every split from it are listed here, with a receipt for each."}
              action={filtered && <Button variant="secondary" size="sm" onClick={() => { setSearch(""); setParams({}); }}>Clear filters</Button>}
            />
          </div>
        ) : (
          <ActivityTable items={feed.data?.results} loading={feed.isPending} />
        )}
        {feed.data && feed.data.count > 0 && (
          <Pagination page={page} pageSize={PAGE_SIZE} count={feed.data.count} onChange={(p) => update({ page: String(p) })} />
        )}
      </Card>
    </>
  );
}

/** Local YYYY-MM-DD (the API reads dates in Lagos time; the browser's local date is close enough for defaults). */
const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function StatementDialog({ open, onClose, initialFrom, initialTo }: { open: boolean; onClose: () => void; initialFrom: string; initialTo: string }) {
  const today = isoDay(new Date());
  const monthStart = today.slice(0, 8) + "01";
  const [from, setFrom] = useState(monthStart);
  const [to, setTo] = useState(today);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setFrom(initialFrom || monthStart);
    setTo(initialTo && initialTo <= today ? initialTo : today);
    setError(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const download = async () => {
    if (!from || !to) return setError("Choose a start and end date.");
    if (from > to) return setError("The start date must be on or before the end date.");
    setBusy(true);
    setError(null);
    try {
      await downloadFile(`/api/statements/?date_from=${from}&date_to=${to}`, `paysplit-statement-${from}-to-${to}.pdf`);
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} size="sm" title="Download statement"
      description="A PDF of your salary account and splits for the dates you choose (up to one year)."
      footer={<Button className="w-full" loading={busy} onClick={download}>Download PDF</Button>}>
      <div className="space-y-4 pt-2">
        <FormError message={error} />
        <div className="grid grid-cols-2 gap-3">
          <TextField label="From" type="date" value={from} max={to || today} onChange={(e) => setFrom(e.target.value)} />
          <TextField label="To" type="date" value={to} min={from || undefined} max={today} onChange={(e) => setTo(e.target.value)} />
        </div>
      </div>
    </Modal>
  );
}
