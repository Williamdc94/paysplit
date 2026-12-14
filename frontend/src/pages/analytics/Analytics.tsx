import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { errorMessage } from "../../lib/api";
import { formatNaira } from "../../lib/money";
import { formatMonth } from "../../lib/format";
import { useAnalytics } from "../../lib/queries";
import { PageHeader } from "../../components/AppLayout";
import { Card, EmptyState, ErrorState, Segmented, Skeleton } from "../../components/ui";

const PERIODS = [
  { value: "3", label: "3 months" },
  { value: "6", label: "6 months" },
  { value: "12", label: "12 months" },
] as const;

const SERIES = [
  { key: "pay_ins", label: "Salary received", color: "#C9E6FB" },
  { key: "to_wallets", label: "To wallets", color: "#33A6F5" },
  { key: "to_beneficiaries", label: "To beneficiaries", color: "#171918" },
] as const;

const shortNaira = (kobo: number) => {
  const n = kobo / 100;
  if (Math.abs(n) >= 1_000_000) return `₦${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}m`;
  if (Math.abs(n) >= 1_000) return `₦${Math.round(n / 1_000)}k`;
  return `₦${n}`;
};

export default function Analytics() {
  const [period, setPeriod] = useState<"3" | "6" | "12">("6");
  const query = useAnalytics(Number(period));
  const months = query.data?.months ?? [];
  const sum = (k: "pay_ins" | "to_wallets" | "to_beneficiaries" | "fees") => months.reduce((s, m) => s + m[k], 0);
  const received = sum("pay_ins");
  const wallets = sum("to_wallets");
  const beneficiaries = sum("to_beneficiaries");
  const fees = sum("fees");
  const splitPct = received ? Math.floor(((wallets + beneficiaries) * 100) / received) : 0;
  const empty = months.every((m) => !m.pay_ins && !m.to_wallets && !m.to_beneficiaries);

  return (
    <>
      <PageHeader title="Analytics" crumb="Analytics"
        actions={<Segmented label="Period" value={period} onChange={setPeriod} options={PERIODS.map((p) => ({ ...p }))} />} />

      {query.isError ? (
        <ErrorState message={errorMessage(query.error)} onRetry={() => query.refetch()} />
      ) : (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi label="Salary received" value={received} loading={query.isPending} />
            <Kpi label="Moved to wallets" value={wallets} loading={query.isPending} />
            <Kpi label="Sent to beneficiaries" value={beneficiaries} loading={query.isPending} />
            <Kpi label="Fees" value={fees} loading={query.isPending}
              note={received ? `${splitPct}% of salary was split` : undefined} />
          </div>

          {!query.isPending && empty ? (
            <Card><EmptyState title="Nothing to analyse yet" body="Once your salary arrives and is split, you'll see month-by-month totals here." /></Card>
          ) : (
            <>
              <Card className="p-5 sm:p-6">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h2 className="font-semibold">Salary vs. splits by month</h2>
                  <ul className="flex flex-wrap gap-4 text-xs" aria-hidden="true">
                    {SERIES.map((s) => (
                      <li key={s.key} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: s.color }} />{s.label}</li>
                    ))}
                  </ul>
                </div>
                <div className="mt-4 h-[300px]">
                  {query.isPending ? (
                    <Skeleton className="h-full" />
                  ) : (
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={months.map((m) => ({ ...m, label: formatMonth(m.month) }))} margin={{ left: 4, right: 4 }} barGap={2} accessibilityLayer>
                        <CartesianGrid vertical={false} stroke="#eef0ee" />
                        <XAxis dataKey="label" tickLine={false} axisLine={false} fontSize={12} />
                        <YAxis tickFormatter={shortNaira} tickLine={false} axisLine={false} fontSize={11} width={56} />
                        <Tooltip cursor={{ fill: "#f4f7fa" }}
                          formatter={(v, name) => [formatNaira(Number(v)), SERIES.find((s) => s.key === name)?.label ?? String(name)]} />
                        {SERIES.map((s) => (
                          <Bar key={s.key} dataKey={s.key} fill={s.color} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
                        ))}
                      </BarChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </Card>

              <div className="grid gap-5 xl:grid-cols-[1fr_400px]">
                <Card className="overflow-hidden">
                  <h2 className="px-5 pt-5 font-semibold">Monthly breakdown</h2>
                  <div className="overflow-x-auto p-3">
                    <table className="w-full min-w-[560px] text-sm">
                      <caption className="sr-only">Totals per month</caption>
                      <thead className="text-xs text-muted">
                        <tr className="border-b border-line text-right">
                          <th scope="col" className="px-3 py-2.5 text-left font-medium">Month</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Salary received</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">To wallets</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">To beneficiaries</th>
                          <th scope="col" className="px-3 py-2.5 font-medium">Fees</th>
                        </tr>
                      </thead>
                      <tbody>
                        {query.isPending ? (
                          <tr><td colSpan={5} className="p-3"><Skeleton className="h-24" /></td></tr>
                        ) : (
                          [...months].reverse().map((m) => (
                            <tr key={m.month} className="border-b border-line text-right last:border-0">
                              <th scope="row" className="px-3 py-2.5 text-left font-medium">{formatMonth(m.month, "long")}</th>
                              <td className="px-3 py-2.5">{formatNaira(m.pay_ins)}</td>
                              <td className="px-3 py-2.5">{formatNaira(m.to_wallets)}</td>
                              <td className="px-3 py-2.5">{formatNaira(m.to_beneficiaries)}</td>
                              <td className="px-3 py-2.5 text-muted">{formatNaira(m.fees)}</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </Card>
                <ThisMonth analytics={query.data} loading={query.isPending} />
              </div>
            </>
          )}
        </div>
      )}
    </>
  );
}

function Kpi({ label, value, loading, note }: { label: string; value: number; loading: boolean; note?: string }) {
  return (
    <Card className="p-5">
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-2 text-2xl font-semibold">{loading ? <Skeleton className="h-7 w-28" /> : formatNaira(value)}</p>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </Card>
  );
}

function ThisMonth({ analytics, loading }: { analytics?: ReturnType<typeof useAnalytics>["data"]; loading: boolean }) {
  const c = analytics?.current_cycle;
  const rows = [...(c?.by_destination ?? [])].sort((a, b) => b.amount - a.amount);
  const max = Math.max(1, ...rows.map((r) => r.amount));
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">This month's split{c ? ` · ${formatMonth(c.cycle_key, "long")}` : ""}</h2>
        <Link to="/rules" className="text-sm text-primary hover:underline">Rules ›</Link>
      </div>
      {loading ? (
        <Skeleton className="mt-4 h-40" />
      ) : !c || c.status !== "completed" ? (
        <p className="mt-4 text-sm text-muted">This month's salary hasn't been split yet. Per-destination totals appear here after the split runs.</p>
      ) : (
        <>
          <ul className="mt-4 space-y-3">
            {rows.map((r) => (
              <li key={`${r.destination_type}-${r.destination_name}`}>
                <div className="flex justify-between text-sm">
                  <span>{r.destination_name} <span className="text-muted">({r.destination_type === "wallet" ? "wallet" : "transfer"})</span></span>
                  <span className="font-medium">{formatNaira(r.amount)}</span>
                </div>
                <div className="mt-1.5 h-2 rounded-full bg-line/60" aria-hidden="true">
                  <div className="h-full rounded-full" style={{ width: `${(r.amount * 100) / max}%`, background: r.destination_type === "wallet" ? "#33A6F5" : "#171918" }} />
                </div>
              </li>
            ))}
          </ul>
          <dl className="mt-5 space-y-1.5 border-t border-line pt-4 text-sm">
            <div className="flex justify-between"><dt className="text-muted">Salary</dt><dd>{formatNaira(c.pay_in_amount)}</dd></div>
            <div className="flex justify-between"><dt className="text-muted">Allocated</dt><dd>{formatNaira(c.total_allocated)}</dd></div>
            <div className="flex justify-between font-medium"><dt>Left unallocated</dt><dd className="text-success">{formatNaira(c.leftover)}</dd></div>
          </dl>
        </>
      )}
    </Card>
  );
}
