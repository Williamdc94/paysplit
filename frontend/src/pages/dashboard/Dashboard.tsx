import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, errorMessage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { formatNaira } from "../../lib/money";
import { formatDate, formatMonth, greeting } from "../../lib/format";
import {
  MONEY_KEYS,
  useAnalytics,
  useBalances,
  useCollectionAccount,
  useFeed,
  useNotifications,
  useRules,
  useWallets,
  type Analytics,
} from "../../lib/queries";
import { ActivityTable, WalletIcon, walletTheme } from "../../components/finance";
import {
  Badge,
  Button,
  Card,
  ChevronRight,
  cx,
  EmptyState,
  ErrorState,
  EyeIcon,
  FormError,
  Modal,
  Notice,
  PlusIcon,
  Segmented,
  Skeleton,
} from "../../components/ui";
import { SetupChecklist, SetupPrompt } from "../setup/SetupChecklist";

export default function Dashboard() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const verified = user?.kyc_status === "verified";
  const analytics = useAnalytics(9);
  const notifications = useNotifications();
  const latest = notifications.data?.[0];
  const navigate = useNavigate();

  return (
    <div className="-mx-4 -mt-6 sm:-mx-8">
      {/* Hero */}
      <section className="relative overflow-hidden bg-[radial-gradient(ellipse_at_55%_30%,#123b5a_0%,#06131d_50%,#020507_100%)] px-4 pt-10 pb-8 text-white sm:px-8">
        <div className="mx-auto flex max-w-[1440px] flex-col gap-8 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <h1 className="text-3xl font-medium sm:text-[34px]">
              {greeting()}, {user?.first_name}!
            </h1>
            <p className="mt-2 text-sm text-white/80">{formatDate(new Date().toISOString(), "long")}</p>
          </div>
          {latest && (
            <div className="w-full max-w-sm rounded-[16px] border border-white/10 bg-white/[0.06] p-5 backdrop-blur lg:mb-0">
              <div className="flex items-center justify-between text-sm">
                <span className="text-white/80">🔔 Notification</span>
                <Link to="/notifications" className="text-primary hover:underline">View ›</Link>
              </div>
              <p className="mt-3 font-medium">{latest.title}</p>
              <p className="mt-1 line-clamp-2 text-sm text-white/70">{latest.body}</p>
            </div>
          )}
          <div className="flex flex-wrap gap-3">
            <SplitNowButton disabled={!verified} />
            <Button size="lg" onClick={() => navigate("/destinations/wallets/new")}>
              <PlusIcon /> Create Wallet
            </Button>
          </div>
        </div>
      </section>

      <div className="mx-auto max-w-[1440px] px-4 sm:px-8">
        {!verified && (
          <div className="mt-6">
            <Notice tone="warning">
              <span className="flex flex-wrap items-center justify-between gap-3">
                <span>
                  <strong>Verify your identity to start splitting.</strong> You can set up wallets, beneficiaries and rules now; money
                  moves after KYC.
                </span>
                <Link to="/kyc" className="font-semibold text-ink underline underline-offset-2">Complete KYC ›</Link>
              </span>
            </Notice>
          </div>
        )}

        <SetupPrompt onOpen={() => setParams((p) => { p.set("setup", "1"); return p; })} />

        <KpiRow analytics={analytics.data} verified={verified} />

        <div className="mt-6 grid gap-5 xl:grid-cols-[1fr_380px]">
          <div className="space-y-5">
            <CashFlowCard query={analytics} />
            <RecentActivity />
          </div>
          <div className="space-y-5">
            <PartitionCard analytics={analytics.data} loading={analytics.isPending} />
            <WalletsCard />
          </div>
        </div>
      </div>

      <SetupChecklist open={params.get("setup") === "1"} onClose={() => setParams((p) => { p.delete("setup"); return p; })} />
    </div>
  );
}

/* ---------- Split now ---------- */

function SplitNowButton({ disabled }: { disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const run = useMutation({
    mutationFn: () => api<{ total_allocated: number; leftover: number }>("/api/splits/run/", { method: "POST" }),
    onSuccess: (cycle) => {
      setDone(`Split complete: ${formatNaira(cycle.total_allocated)} allocated, ${formatNaira(cycle.leftover)} left in your salary account.`);
      MONEY_KEYS.forEach((key) => queryClient.invalidateQueries({ queryKey: key }));
    },
  });

  return (
    <>
      <Button size="lg" variant="dark" onClick={() => { run.reset(); setDone(null); setOpen(true); }} disabled={disabled} title={disabled ? "Complete KYC to split money" : undefined}>
        Split now
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Split this month's salary now?" size="sm"
        description="Your active rules run in priority order on the salary received this month. A month can only be split once."
        footer={
          done ? (
            <Button className="w-full" onClick={() => setOpen(false)}>Done</Button>
          ) : (
            <div className="flex gap-3">
              <Button variant="secondary" className="flex-1" onClick={() => setOpen(false)}>Cancel</Button>
              <Button className="flex-1" loading={run.isPending} onClick={() => run.mutate()}>Split now</Button>
            </div>
          )
        }
      >
        <div className="space-y-3 pt-2">
          {done ? <Notice tone="success">{done}</Notice> : <FormError message={run.error ? errorMessage(run.error) : null} />}
        </div>
      </Modal>
    </>
  );
}

/* ---------- KPI row ---------- */

function KpiRow({ analytics, verified }: { analytics?: Analytics; verified: boolean }) {
  const balances = useBalances();
  const wallets = useWallets();
  const rules = useRules();
  const account = useCollectionAccount(verified);
  const [hidden, setHidden] = useState(false);
  const [showAccount, setShowAccount] = useState(false);

  const cycle = analytics?.current_cycle;
  const activeRules = rules.data?.filter((r) => r.is_active).length ?? 0;
  const share = cycle && cycle.pay_in_amount > 0 ? Math.floor((cycle.total_allocated * 100) / cycle.pay_in_amount) : null;
  const targets = wallets.data?.filter((w) => w.target_amount).length ?? 0;
  const fund =
    cycle?.status === "completed"
      ? { label: "Split done", tone: "success" as const }
      : cycle && cycle.pay_in_amount > 0
        ? { label: "Salary received", tone: "info" as const }
        : { label: "Awaiting salary", tone: "warning" as const };

  return (
    <section aria-label="Overview" className="mt-6 grid gap-4 lg:grid-cols-[1.1fr_repeat(3,1fr)]">
      <div className="py-2">
        <div className="flex items-center justify-between">
          <h2 className="text-sm text-muted">Salary Account Balance</h2>
        </div>
        <div className="mt-2 flex items-center gap-3">
          {balances.isPending ? (
            <Skeleton className="h-11 w-52" />
          ) : balances.isError ? (
            <span className="text-sm text-danger">Couldn't load balance</span>
          ) : (
            <p className="text-[40px] leading-none font-semibold tracking-tight">{hidden ? "₦ ••••••" : formatNaira(balances.data.collection)}</p>
          )}
          <button type="button" onClick={() => setHidden((h) => !h)} className="rounded-md p-1.5 text-ink hover:bg-white" aria-label={hidden ? "Show balance" : "Hide balance"} aria-pressed={hidden}>
            <EyeIcon off={hidden} />
          </button>
        </div>
        <p className="mt-3 text-sm text-muted">
          {account.data ? (
            <>
              *****{account.data.account_number.slice(-4)} {account.data.account_name}{" "}
              <button type="button" className="ml-2 text-primary hover:underline" onClick={() => setShowAccount(true)}>
                View account details
              </button>
            </>
          ) : verified ? (
            account.isPending ? "Loading account…" : "Your collection account is being set up."
          ) : (
            <Link to="/kyc" className="text-primary hover:underline">Complete KYC to get your salary account</Link>
          )}
        </p>
      </div>

      <Kpi title="Split Allocation" to="/rules" value={cycle ? formatNaira(cycle.total_allocated) : undefined}
        left={`${activeRules} rule${activeRules === 1 ? "" : "s"} active`}
        right={share !== null ? <span className="text-success">↑ {share}% of salary</span> : <span>No split yet</span>} />
      <Kpi title="Total in Wallets" to="/destinations" value={balances.data ? formatNaira(balances.data.savings) : undefined}
        left={`${wallets.data?.length ?? 0} active wallet${wallets.data?.length === 1 ? "" : "s"}`}
        right={`${targets} with targets`} />
      <Kpi title="Expected Next Split Run" to="/settings"
        value={analytics ? (analytics.next_split_date ? formatDate(analytics.next_split_date) : "Set pay day") : undefined}
        left="Fund status:" right={<Badge tone={fund.tone}>{fund.label}</Badge>} />

      <Modal open={showAccount} onClose={() => setShowAccount(false)} title="Your salary account" size="sm"
        description="Give these details to your employer. Salary paid here is split automatically.">
        {account.data && <AccountDetails account={account.data} />}
      </Modal>
    </section>
  );
}

function Kpi({ title, to, value, left, right }: { title: string; to: string; value?: string; left: React.ReactNode; right: React.ReactNode }) {
  return (
    <Link to={to} className="group rounded-[16px] bg-gradient-to-b from-[#e8f4fd] to-white p-4 transition-shadow hover:shadow-md">
      <span className="flex items-center justify-between text-sm">
        {title}
        <ChevronRight className="h-4 w-4 text-muted group-hover:text-ink" />
      </span>
      <span className="mt-6 block text-[26px] font-semibold">{value ?? <Skeleton className="h-8 w-36" />}</span>
      <span className="mt-2 flex items-center justify-between gap-2 text-xs text-muted">
        <span>{left}</span>
        <span>{right}</span>
      </span>
    </Link>
  );
}

function AccountDetails({ account }: { account: { bank_name: string; account_number: string; account_name: string; status: string } }) {
  const [copied, setCopied] = useState(false);
  const rows = [
    ["Bank", account.bank_name],
    ["Account number", account.account_number],
    ["Account name", account.account_name],
    ["Status", account.status],
  ];
  return (
    <div className="pt-2">
      <dl className="divide-y divide-line rounded-[12px] border border-line">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-4 px-4 py-3 text-sm">
            <dt className="text-muted">{k}</dt>
            <dd className="text-right font-medium">{v}</dd>
          </div>
        ))}
      </dl>
      <Button className="mt-4 w-full" variant="secondary" onClick={async () => {
        await navigator.clipboard?.writeText(account.account_number);
        setCopied(true);
      }}>
        {copied ? "Copied ✓" : "Copy account number"}
      </Button>
    </div>
  );
}

/* ---------- Cash flow chart ---------- */

const shortNaira = (kobo: number) => {
  const n = Math.abs(kobo) / 100;
  const s = n >= 1_000_000 ? `${Math.round(n / 100_000) / 10}m` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`;
  return `${kobo < 0 ? "-" : ""}₦${s}`;
};

function CashFlowCard({ query }: { query: ReturnType<typeof useAnalytics> }) {
  const data = query.data?.months.map((m) => ({ month: formatMonth(m.month), wallets: m.to_wallets, beneficiaries: -m.to_beneficiaries }));
  const total = query.data?.months.reduce((s, m) => s + m.pay_ins, 0) ?? 0;
  const empty = data?.every((d) => !d.wallets && !d.beneficiaries);
  return (
    <Card className="p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-sm">Salary Allocation &amp; Split Cash Flow</h2>
          <p className="mt-2 text-2xl font-semibold">{query.data ? formatNaira(total) : <Skeleton className="h-7 w-32" />}</p>
          <p className="text-xs text-muted">Salary received in the last 9 months</p>
        </div>
        <div className="flex items-center gap-4 text-xs" aria-hidden="true">
          <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-primary" /> Wallets</span>
          <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-ink" /> Beneficiaries</span>
        </div>
      </div>
      <div className="mt-4 h-[280px]">
        {query.isPending ? (
          <Skeleton className="h-full" />
        ) : query.isError ? (
          <ErrorState message={errorMessage(query.error)} onRetry={() => query.refetch()} />
        ) : empty ? (
          <EmptyState title="No splits yet" body="When your salary arrives and is split, money to wallets and beneficiaries shows here month by month." />
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} stackOffset="sign" margin={{ left: 4, right: 4 }} accessibilityLayer>
              <CartesianGrid vertical={false} stroke="#eef0ee" />
              <XAxis dataKey="month" tickLine={false} axisLine={false} fontSize={12} />
              <YAxis tickFormatter={shortNaira} tickLine={false} axisLine={false} fontSize={11} width={56} />
              <ReferenceLine y={0} stroke="#c9ccc7" strokeDasharray="4 4" />
              <Tooltip formatter={(v, name) => [formatNaira(Math.abs(Number(v))), name === "wallets" ? "To wallets" : "To beneficiaries"]} cursor={{ fill: "#f4f7fa" }} />
              <Bar dataKey="wallets" stackId="a" fill="#33A6F5" radius={[6, 6, 0, 0]} maxBarSize={44} />
              <Bar dataKey="beneficiaries" stackId="a" fill="#171918" radius={[6, 6, 0, 0]} maxBarSize={44} />
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
      {data && !empty && (
        <table className="sr-only">
          <caption>Monthly split totals</caption>
          <thead><tr><th>Month</th><th>To wallets</th><th>To beneficiaries</th></tr></thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.month}><td>{d.month}</td><td>{formatNaira(d.wallets)}</td><td>{formatNaira(-d.beneficiaries)}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

/* ---------- Salary partition ---------- */

function PartitionCard({ analytics, loading }: { analytics?: Analytics; loading: boolean }) {
  const c = analytics?.current_cycle;
  const remaining = c ? (c.status === "completed" ? c.leftover : c.pay_in_amount) : 0;
  const pct = c && c.pay_in_amount ? Math.floor((remaining * 100) / c.pay_in_amount) : 0;
  const data = c
    ? [
        { name: "Wallets", value: c.to_wallets, color: "#33A6F5" },
        { name: "Beneficiaries", value: c.to_beneficiaries, color: "#171918" },
        { name: "Remaining", value: remaining, color: "#e4e7ea" },
      ]
    : [];
  return (
    <Card className="bg-page/60 p-2">
      <div className="flex items-center justify-between px-3 py-2.5">
        <h2>Salary Partition</h2>
        <Link to="/rules" className="text-sm text-primary hover:underline">See rules ›</Link>
      </div>
      <div className="rounded-[12px] bg-white p-4">
        {loading ? (
          <Skeleton className="mx-auto h-56 w-56 rounded-full" />
        ) : !c || c.pay_in_amount === 0 ? (
          <EmptyState title="No salary this month yet" body="Once your salary lands, you'll see how it was partitioned." />
        ) : (
          <>
            <div className="relative mx-auto h-56 w-56">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={data} dataKey="value" innerRadius="72%" outerRadius="100%" startAngle={90} endAngle={-270} stroke="none" isAnimationActive={false}>
                    {data.map((d) => <Cell key={d.name} fill={d.color} />)}
                  </Pie>
                </PieChart>
              </ResponsiveContainer>
              <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                <span className="text-xs">Salary Remaining</span>
                <span className="text-xl font-semibold">{formatNaira(remaining)}</span>
                <span className="text-xs text-success">{pct}% left</span>
              </div>
            </div>
            <div className="mt-5 grid grid-cols-2 gap-3">
              <PartLine color="bg-primary" amount={c.to_wallets} label="Wallets" to="/destinations" />
              <PartLine color="bg-ink" amount={c.to_beneficiaries} label="Beneficiaries" to="/destinations?tab=beneficiaries" />
            </div>
          </>
        )}
      </div>
    </Card>
  );
}

function PartLine({ color, amount, label, to }: { color: string; amount: number; label: string; to: string }) {
  return (
    <Link to={to} className="flex items-center justify-between gap-2 rounded-lg p-1 hover:bg-page">
      <span className="flex items-stretch gap-2.5">
        <span className={cx("w-[3px] rounded-full", color)} aria-hidden="true" />
        <span>
          <span className="block font-semibold">{formatNaira(amount)}</span>
          <span className="text-xs text-muted">{label}</span>
        </span>
      </span>
      <ChevronRight className="h-4 w-4 text-muted" />
    </Link>
  );
}

/* ---------- Recent activity ---------- */

function RecentActivity() {
  const [kind, setKind] = useState<"all" | "wallet" | "beneficiary">("all");
  const [search, setSearch] = useState("");
  const feed = useFeed({ kind, search: search.trim() || undefined, page_size: 5 });
  return (
    <Card className="bg-page/60 p-2">
      <div className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5">
        <h2>Recent Activity &amp; Splits</h2>
        <div className="flex flex-wrap items-center gap-2">
          <SearchBox value={search} onChange={setSearch} label="Search activity" />
          <Segmented label="Filter activity" value={kind} onChange={setKind}
            options={[{ value: "all", label: "All Transactions" }, { value: "wallet", label: "Wallets" }, { value: "beneficiary", label: "Beneficiaries" }]} />
        </div>
      </div>
      {feed.isError ? (
        <ErrorState message={errorMessage(feed.error)} onRetry={() => feed.refetch()} />
      ) : feed.data && feed.data.count === 0 ? (
        <div className="rounded-[12px] bg-white">
          <EmptyState title={search ? "Nothing matches your search" : "No activity yet"} body={search ? undefined : "Pay-ins, wallet moves and transfers will appear here."} />
        </div>
      ) : (
        <ActivityTable items={feed.data?.results} loading={feed.isPending} compact />
      )}
      <div className="flex items-center justify-between px-3 py-3 text-xs text-muted">
        <span>{feed.data ? `Showing ${feed.data.results.length} of ${feed.data.count} activity entries` : " "}</span>
        <Link to="/transactions" className="text-primary hover:underline">View Full Ledger ›</Link>
      </div>
    </Card>
  );
}

export function SearchBox({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  return (
    <label className="relative block">
      <span className="sr-only">{label}</span>
      <svg viewBox="0 0 20 20" className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-muted" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
        <circle cx="9" cy="9" r="5.5" /><path d="m13.5 13.5 3.5 3.5" strokeLinecap="round" />
      </svg>
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder="Search"
        className="h-9 w-40 rounded-[10px] border border-line bg-white pr-3 pl-9 text-sm focus:border-primary focus:outline-none sm:w-48" />
    </label>
  );
}

/* ---------- Wallets ---------- */

function WalletsCard() {
  const wallets = useWallets();
  return (
    <Card className="bg-page/60 p-2">
      <Link to="/destinations" className="flex items-center justify-between rounded-lg px-3 py-2.5 hover:bg-white">
        <h2>Wallets</h2>
        <ChevronRight className="h-4 w-4" />
      </Link>
      <div className="space-y-2">
        {wallets.isPending ? (
          Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-16" />)
        ) : wallets.isError ? (
          <ErrorState message={errorMessage(wallets.error)} onRetry={() => wallets.refetch()} />
        ) : wallets.data.length === 0 ? (
          <div className="rounded-[12px] bg-white">
            <EmptyState title="No wallets yet" body="Create savings pots like Emergency or Rent." action={<Link to="/destinations/wallets/new" className="text-sm font-medium text-primary">Create a wallet ›</Link>} />
          </div>
        ) : (
          wallets.data.slice(0, 4).map((w) => (
            <Link key={w.id} to={`/transactions?wallet=${w.id}`} className={cx("flex items-center justify-between gap-3 rounded-[12px] bg-gradient-to-r p-3 hover:shadow-sm", walletTheme(w).bg)}>
              <span className="flex min-w-0 items-center gap-3">
                <WalletIcon wallet={w} size="sm" />
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium">{w.name}</span>
                  <span className="text-xs text-muted">{w.category || "Savings"}</span>
                </span>
              </span>
              <span className="font-semibold">{formatNaira(w.balance)}</span>
            </Link>
          ))
        )}
      </div>
    </Card>
  );
}
