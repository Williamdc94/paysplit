import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api, ApiError, errorMessage } from "../../lib/api";
import { formatNaira, koboToInput, parseNairaToKobo } from "../../lib/money";
import { formatDate } from "../../lib/format";
import { keys, useBeneficiaries, useFeed, useRules, useWallets, type Beneficiary, type Wallet } from "../../lib/queries";
import { PageHeader } from "../../components/AppLayout";
import { ActivityTable, TargetProgress, WalletIcon, walletTheme } from "../../components/finance";
import { Pagination } from "../../components/Pagination";
import {
  Badge,
  Button,
  Card,
  cx,
  EmptyState,
  ErrorState,
  FormError,
  Modal,
  PlusIcon,
  Segmented,
  SelectField,
  Skeleton,
  Spinner,
  TextField,
} from "../../components/ui";
import { SearchBox } from "../dashboard/Dashboard";

type Tab = "wallets" | "beneficiaries";

export default function Destinations() {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const tab: Tab = params.get("tab") === "beneficiaries" ? "beneficiaries" : "wallets";
  const creatingWallet = location.pathname.endsWith("/wallets/new");
  const [addingBeneficiary, setAddingBeneficiary] = useState(params.get("add") === "beneficiary");

  return (
    <>
      <PageHeader title="Destinations" crumb="Destinations" />
      <Card className="p-3 sm:p-4">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <Segmented<Tab>
            label="Destination type"
            value={tab}
            onChange={(t) => setParams(t === "wallets" ? {} : { tab: t })}
            options={[{ value: "wallets", label: "Wallets" }, { value: "beneficiaries", label: "Beneficiaries" }]}
          />
          {tab === "wallets" ? (
            <Button onClick={() => navigate("/destinations/wallets/new")}><PlusIcon /> Create Wallet</Button>
          ) : (
            <Button onClick={() => setAddingBeneficiary(true)}><PlusIcon /> Add beneficiary</Button>
          )}
        </div>
        <div role="tabpanel">{tab === "wallets" ? <WalletsTab /> : <BeneficiariesTab />}</div>
      </Card>

      <WalletForm open={creatingWallet} onClose={() => navigate("/destinations")} />
      <BeneficiaryForm open={addingBeneficiary} onClose={() => setAddingBeneficiary(false)} />
    </>
  );
}

/* ---------- Wallets ---------- */

function WalletsTab() {
  const wallets = useWallets();
  const [editing, setEditing] = useState<Wallet | null>(null);
  const [status, setStatus] = useState<"all" | "success" | "skipped">("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const feed = useFeed({ kind: "wallet", status, search: search.trim() || undefined, page, page_size: 10 });
  useEffect(() => setPage(1), [status, search]);

  return (
    <>
      {wallets.isPending ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-52" />)}</div>
      ) : wallets.isError ? (
        <ErrorState message={errorMessage(wallets.error)} onRetry={() => wallets.refetch()} />
      ) : wallets.data.length === 0 ? (
        <EmptyState title="No wallets yet" body="Wallets are savings pots inside PaySplit, like Emergency or Rent. Your split rules fill them every payday."
          action={<Link to="/destinations/wallets/new" className="font-medium text-primary">Create your first wallet ›</Link>} />
      ) : (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {wallets.data.map((w) => (
            <li key={w.id} className={cx("flex flex-col rounded-[16px] bg-gradient-to-b p-5", walletTheme(w).bg)}>
              <div className="flex items-start justify-between gap-3">
                <div className="flex min-w-0 items-center gap-3">
                  <WalletIcon wallet={w} />
                  <div className="min-w-0">
                    <h3 className="truncate font-medium">{w.name}</h3>
                    <p className="text-xs text-muted">{w.category || "Savings"}</p>
                  </div>
                </div>
                <p className="text-2xl font-semibold">{formatNaira(w.balance)}</p>
              </div>
              <div className="mt-7"><TargetProgress balance={w.balance} target={w.target_amount} /></div>
              <div className="mt-auto flex items-center justify-between pt-6 text-xs">
                <span className="text-muted">Created: {formatDate(w.created_at)}</span>
                <span className="flex gap-3">
                  <button type="button" className="font-medium hover:text-primary" onClick={() => setEditing(w)} aria-label={`Edit ${w.name}`}>Edit</button>
                  <Link to={`/transactions?wallet=${w.id}`} className="font-medium hover:text-primary">View wallet →</Link>
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}

      <section className="mt-6 rounded-[16px] border border-line bg-page/60 p-2" aria-labelledby="wallet-activity">
        <div className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5">
          <h2 id="wallet-activity">All Wallet Activity</h2>
          <div className="flex flex-wrap gap-2">
            <SearchBox value={search} onChange={setSearch} label="Search wallet activity" />
            <Segmented label="Filter wallet activity" value={status} onChange={setStatus}
              options={[{ value: "all", label: "All" }, { value: "success", label: "Money in" }, { value: "skipped", label: "Skipped" }]} />
          </div>
        </div>
        {feed.isError ? (
          <ErrorState message={errorMessage(feed.error)} onRetry={() => feed.refetch()} />
        ) : feed.data?.count === 0 ? (
          <div className="rounded-[12px] bg-white"><EmptyState title="No wallet activity yet" body="Money your rules move into wallets shows here." /></div>
        ) : (
          <ActivityTable items={feed.data?.results} loading={feed.isPending} />
        )}
        {feed.data && feed.data.count > 0 && <Pagination page={page} pageSize={10} count={feed.data.count} onChange={setPage} />}
      </section>

      <WalletForm open={!!editing} wallet={editing ?? undefined} onClose={() => setEditing(null)} />
    </>
  );
}

const CATEGORIES = ["Savings", "Emergency", "Vacation", "Investment", "Rent", "Education", "Other"];

const walletSchema = z.object({
  name: z.string().trim().min(1, "Give your wallet a name.").max(100),
  category: z.string().min(1, "Choose a category."),
  target: z.string().refine((v) => v.trim() === "" || (parseNairaToKobo(v) ?? 0) >= 100, "Enter a target in naira, e.g. 1,500,000, or leave it empty."),
});
type WalletValues = z.infer<typeof walletSchema>;

export function WalletForm({ open, onClose, wallet, onSaved }: { open: boolean; onClose: () => void; wallet?: Wallet; onSaved?: (w: Wallet) => void }) {
  const queryClient = useQueryClient();
  const [formError, setFormError] = useState<string | null>(null);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const { register, handleSubmit, formState, reset, setError } = useForm<WalletValues>({ resolver: zodResolver(walletSchema) });

  useEffect(() => {
    if (open) {
      reset({ name: wallet?.name ?? "", category: wallet?.category || "", target: wallet?.target_amount ? koboToInput(wallet.target_amount) : "" });
      setFormError(null);
      setConfirmArchive(false);
    }
  }, [open, wallet, reset]);

  const save = handleSubmit(async (v) => {
    setFormError(null);
    const body = { name: v.name.trim(), category: v.category, target_amount: v.target.trim() ? parseNairaToKobo(v.target) : null };
    try {
      const saved = await api<Wallet>(wallet ? `/api/wallets/${wallet.id}/` : "/api/wallets/", { method: wallet ? "PATCH" : "POST", body });
      await queryClient.invalidateQueries({ queryKey: keys.wallets });
      onSaved?.(saved);
      onClose();
    } catch (err) {
      if (err instanceof ApiError && err.fieldErrors.name) setError("name", { message: err.fieldErrors.name });
      else if (err instanceof ApiError && err.fieldErrors.target_amount) setError("target", { message: err.fieldErrors.target_amount });
      else setFormError(errorMessage(err));
    }
  });

  const archive = useMutation({
    mutationFn: () => api(`/api/wallets/${wallet!.id}/`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.wallets });
      await queryClient.invalidateQueries({ queryKey: keys.rules });
      onClose();
    },
  });

  return (
    <Modal open={open} onClose={onClose} title={wallet ? "Edit wallet" : "Create New Wallet"} description={wallet ? undefined : "A savings pot inside PaySplit. Your split rules fill it every payday."}
      footer={
        <div className="flex gap-3">
          <Button variant="secondary" className="flex-1" onClick={onClose}>Cancel</Button>
          <Button className="flex-1" type="submit" form="wallet-form" loading={formState.isSubmitting}>{wallet ? "Save changes" : "Create wallet"}</Button>
        </div>
      }>
      <form id="wallet-form" onSubmit={save} noValidate className="space-y-4 pt-2">
        <FormError message={formError} />
        <TextField label="Wallet name" placeholder="e.g. Emergency Buffer" required error={formState.errors.name?.message} {...register("name")} />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="Category" error={formState.errors.category?.message} {...register("category")}>
            <option value="" disabled>Choose a category…</option>
            {CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
            {wallet?.category && !CATEGORIES.includes(wallet.category) && <option value={wallet.category}>{wallet.category}</option>}
          </SelectField>
          <TextField label="Target amount (₦, optional)" inputMode="decimal" placeholder="1,500,000" error={formState.errors.target?.message} {...register("target")} />
        </div>
      </form>
      {wallet && (
        <div className="mt-6 rounded-[12px] border border-danger/20 p-4">
          {confirmArchive ? (
            <div className="space-y-3">
              <p className="text-sm">Delete <strong>{wallet.name}</strong>? Rules that fill it will be paused. A wallet that still holds money can't be deleted.</p>
              <FormError message={archive.error ? errorMessage(archive.error) : null} />
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" onClick={() => setConfirmArchive(false)}>Keep wallet</Button>
                <Button size="sm" variant="danger" loading={archive.isPending} onClick={() => archive.mutate()}>Delete wallet</Button>
              </div>
            </div>
          ) : (
            <button type="button" className="text-sm font-medium text-danger" onClick={() => setConfirmArchive(true)}>Delete this wallet</button>
          )}
        </div>
      )}
    </Modal>
  );
}

/* ---------- Beneficiaries ---------- */

function BeneficiariesTab() {
  const beneficiaries = useBeneficiaries();
  const rules = useRules();
  const [filter, setFilter] = useState<"all" | "active" | "paused">("all");
  const [search, setSearch] = useState("");
  const [renaming, setRenaming] = useState<Beneficiary | null>(null);
  const [removing, setRemoving] = useState<Beneficiary | null>(null);

  const ruleState = (b: Beneficiary) => {
    const own = rules.data?.filter((r) => r.beneficiary === b.id) ?? [];
    return own.some((r) => r.is_active) ? "active" : own.length ? "paused" : "none";
  };
  const visible = (beneficiaries.data ?? []).filter((b) => {
    const q = search.trim().toLowerCase();
    if (q && !`${b.name} ${b.resolved_account_name} ${b.bank_name} ${b.account_number}`.toLowerCase().includes(q)) return false;
    if (filter === "active") return ruleState(b) === "active";
    if (filter === "paused") return ruleState(b) !== "active";
    return true;
  });

  return (
    <section className="rounded-[16px] border border-line bg-page/60 p-2" aria-labelledby="all-beneficiaries">
      <div className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5">
        <h2 id="all-beneficiaries">All Beneficiaries</h2>
        <div className="flex flex-wrap gap-2">
          <SearchBox value={search} onChange={setSearch} label="Search beneficiaries" />
          <Segmented label="Filter beneficiaries" value={filter} onChange={setFilter}
            options={[{ value: "all", label: "All" }, { value: "active", label: "Active" }, { value: "paused", label: "Paused" }]} />
        </div>
      </div>
      {beneficiaries.isPending ? (
        <Skeleton className="h-48" />
      ) : beneficiaries.isError ? (
        <ErrorState message={errorMessage(beneficiaries.error)} onRetry={() => beneficiaries.refetch()} />
      ) : visible.length === 0 ? (
        <div className="rounded-[12px] bg-white">
          <EmptyState title={beneficiaries.data.length ? "No beneficiaries match" : "No beneficiaries yet"}
            body={beneficiaries.data.length ? undefined : "Add the people you send money to every payday. We confirm each account with the bank before saving it."} />
        </div>
      ) : (
        <div className="overflow-x-auto rounded-[12px] border border-line bg-white">
          <table className="w-full min-w-[720px] text-left text-sm">
            <caption className="sr-only">Saved beneficiaries</caption>
            <thead className="text-xs text-muted">
              <tr className="border-b border-line">
                <th scope="col" className="px-4 py-3 font-medium">Recipient</th>
                <th scope="col" className="px-4 py-3 font-medium">Bank Name</th>
                <th scope="col" className="px-4 py-3 font-medium">Account Number</th>
                <th scope="col" className="px-4 py-3 font-medium">Split rule</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">Action</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((b) => {
                const state = ruleState(b);
                return (
                  <tr key={b.id} className="border-b border-line last:border-0">
                    <td className="px-4 py-3.5">
                      <p className="font-medium">{b.name}</p>
                      <p className="flex items-center gap-1 text-xs text-success">✓ {b.resolved_account_name}</p>
                    </td>
                    <td className="px-4 py-3.5">{b.bank_name}</td>
                    <td className="px-4 py-3.5 font-mono">*****{b.account_number.slice(-4)}</td>
                    <td className="px-4 py-3.5">
                      {state === "none" ? (
                        <Link to={`/rules?new=beneficiary&id=${b.id}`} className="text-primary hover:underline">Add a rule</Link>
                      ) : (
                        <Badge tone={state === "active" ? "success" : "neutral"}>{state === "active" ? "Active" : "Paused"}</Badge>
                      )}
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="flex justify-end gap-1">
                        <IconLink to={`/transactions?beneficiary=${b.id}`} label={`Transfers to ${b.name}`} icon="eye" />
                        <IconButton onClick={() => setRenaming(b)} label={`Rename ${b.name}`} icon="edit" />
                        <IconButton onClick={() => setRemoving(b)} label={`Remove ${b.name}`} icon="trash" danger />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {beneficiaries.data && beneficiaries.data.length > 0 && (
        <p className="px-3 py-3 text-xs text-muted">Showing {visible.length} of {beneficiaries.data.length} beneficiaries</p>
      )}
      <RenameBeneficiary beneficiary={renaming} onClose={() => setRenaming(null)} />
      <RemoveBeneficiary beneficiary={removing} onClose={() => setRemoving(null)} />
    </section>
  );
}

type Bank = { code: string; name: string };

const beneficiarySchema = z.object({
  bank_code: z.string().min(1, "Choose the bank."),
  account_number: z.string().regex(/^\d{10}$/, "Enter the 10-digit account number."),
  name: z.string().trim().min(1, "Give this person a name you'll recognise, e.g. Mum.").max(100),
});
type BeneficiaryValues = z.infer<typeof beneficiarySchema>;

export function BeneficiaryForm({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved?: (b: Beneficiary) => void }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const banks = useQuery({ queryKey: keys.banks, queryFn: () => api<Bank[]>("/api/banks/"), staleTime: 24 * 3600_000, enabled: open });
  const [formError, setFormError] = useState<string | null>(null);
  const [then, setThen] = useState<"close" | "rule">("close");
  const { register, handleSubmit, formState, reset, setError, watch } = useForm<BeneficiaryValues>({ resolver: zodResolver(beneficiarySchema) });
  const bankCode = watch("bank_code");
  const accountNumber = watch("account_number");
  const ready = !!bankCode && /^\d{10}$/.test(accountNumber ?? "");

  const lookup = useQuery({
    queryKey: ["resolve", bankCode, accountNumber],
    queryFn: () => api<{ account_name: string; bank_name: string }>(`/api/banks/resolve/?bank_code=${encodeURIComponent(bankCode)}&account_number=${accountNumber}`),
    enabled: open && ready,
    retry: false,
    staleTime: 10 * 60_000,
  });

  useEffect(() => {
    if (open) {
      reset({ bank_code: "", account_number: "", name: "" });
      setFormError(null);
    }
  }, [open, reset]);

  const save = handleSubmit(async (v) => {
    setFormError(null);
    const bankName = banks.data?.find((b) => b.code === v.bank_code)?.name ?? "";
    try {
      const saved = await api<Beneficiary>("/api/beneficiaries/", { method: "POST", body: { ...v, bank_name: bankName } });
      await queryClient.invalidateQueries({ queryKey: keys.beneficiaries });
      onSaved?.(saved);
      onClose();
      if (then === "rule") navigate(`/rules?new=beneficiary&id=${saved.id}`);
    } catch (err) {
      if (err instanceof ApiError && Object.keys(err.fieldErrors).length) {
        for (const [f, m] of Object.entries(err.fieldErrors)) {
          if (f === "bank_code" || f === "account_number" || f === "name") setError(f, { message: m });
          else setFormError(m);
        }
      } else setFormError(errorMessage(err));
    }
  });

  const lookupError = lookup.error instanceof ApiError ? lookup.error.fieldErrors.account_number ?? lookup.error.message : lookup.error ? errorMessage(lookup.error) : null;

  return (
    <Modal open={open} onClose={onClose} title="Add Recipient/Beneficiary"
      footer={
        <div className="flex flex-col gap-3 sm:flex-row">
          <Button variant="secondary" className="flex-1" type="submit" form="beneficiary-form" onClick={() => setThen("close")} loading={formState.isSubmitting && then === "close"} disabled={!lookup.data}>Save</Button>
          {!onSaved && (
            <Button className="flex-1" type="submit" form="beneficiary-form" onClick={() => setThen("rule")} loading={formState.isSubmitting && then === "rule"} disabled={!lookup.data}>Save &amp; create rule</Button>
          )}
        </div>
      }>
      <form id="beneficiary-form" onSubmit={save} noValidate className="space-y-4 pt-2">
        <FormError message={formError ?? (banks.isError ? "We couldn't load the list of banks. Close this and try again." : null)} />
        <SelectField label="Bank name" required error={formState.errors.bank_code?.message} disabled={banks.isPending} {...register("bank_code")}>
          <option value="">{banks.isPending ? "Loading banks…" : "Choose a bank"}</option>
          {banks.data?.map((b) => <option key={b.code} value={b.code}>{b.name}</option>)}
        </SelectField>
        <div>
          <TextField label="Account number (10 digits)" inputMode="numeric" maxLength={10} placeholder="e.g. 0123456789" required
            error={formState.errors.account_number?.message} {...register("account_number")} />
          <div className="mt-2 min-h-5 text-sm" aria-live="polite">
            {lookup.isFetching ? (
              <span className="flex items-center gap-2 text-muted"><Spinner className="h-4 w-4" label="" /> Checking account with the bank…</span>
            ) : lookup.data ? (
              <span className="font-medium text-success">✓ {lookup.data.account_name}</span>
            ) : lookupError && ready ? (
              <span className="text-danger">{lookupError}</span>
            ) : null}
          </div>
        </div>
        <TextField label="Name you'll recognise" placeholder="e.g. Mum" required error={formState.errors.name?.message} {...register("name")} />
      </form>
    </Modal>
  );
}

function RenameBeneficiary({ beneficiary, onClose }: { beneficiary: Beneficiary | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  useEffect(() => setName(beneficiary?.name ?? ""), [beneficiary]);
  const rename = useMutation({
    mutationFn: () => api(`/api/beneficiaries/${beneficiary!.id}/`, { method: "PATCH", body: { name: name.trim() } }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.beneficiaries });
      onClose();
    },
  });
  return (
    <Modal open={!!beneficiary} onClose={onClose} title="Rename beneficiary" size="sm"
      description="Bank details can't be changed. To pay a different account, add a new beneficiary."
      footer={<Button className="w-full" loading={rename.isPending} disabled={!name.trim()} onClick={() => rename.mutate()}>Save name</Button>}>
      <div className="space-y-3 pt-2">
        <FormError message={rename.error ? errorMessage(rename.error) : null} />
        <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} />
      </div>
    </Modal>
  );
}

function RemoveBeneficiary({ beneficiary, onClose }: { beneficiary: Beneficiary | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api(`/api/beneficiaries/${beneficiary!.id}/`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.beneficiaries });
      await queryClient.invalidateQueries({ queryKey: keys.rules });
      onClose();
    },
  });
  return (
    <Modal open={!!beneficiary} onClose={() => { remove.reset(); onClose(); }} title={`Remove ${beneficiary?.name ?? ""}?`} size="sm"
      description="Rules that pay this person will be paused. Past transfers stay in your history."
      footer={
        <div className="flex gap-3">
          <Button variant="secondary" className="flex-1" onClick={onClose}>Cancel</Button>
          <Button variant="danger" className="flex-1" loading={remove.isPending} onClick={() => remove.mutate()}>Remove</Button>
        </div>
      }>
      <FormError message={remove.error ? errorMessage(remove.error) : null} />
    </Modal>
  );
}

/* ---------- Small icon actions ---------- */

const ICONS = {
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Zm10-3a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  edit: "M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4",
  trash: "M5 7h14M10 11v6m4-6v6M6 7l1 13h10l1-13M9 7V4h6v3",
  pause: "M5 5h5v14H5zM14 5h5v14h-5z",
  play: "M7 5l12 7-12 7z",
};

export function IconButton({ onClick, label, icon, danger }: { onClick: () => void; label: string; icon: keyof typeof ICONS; danger?: boolean }) {
  return (
    <button type="button" onClick={onClick} aria-label={label} title={label}
      className={cx("grid h-8 w-8 place-items-center rounded-md hover:bg-page", danger ? "text-danger" : "text-ink")}>
      <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[icon]} /></svg>
    </button>
  );
}

function IconLink({ to, label, icon }: { to: string; label: string; icon: keyof typeof ICONS }) {
  return (
    <Link to={to} aria-label={label} title={label} className="grid h-8 w-8 place-items-center rounded-md text-ink hover:bg-page">
      <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[icon]} /></svg>
    </Link>
  );
}
