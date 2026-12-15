import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, errorMessage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import type { User } from "../../lib/types";
import {
  formatNaira,
  formatPercent,
  koboToInput,
  parseNairaToKobo,
  parsePercentToBps,
  previewSplit,
  type PreviewLine,
} from "../../lib/money";
import { formatDateTime } from "../../lib/format";
import { keys, useBeneficiaries, useRules, useWallets, type Rule } from "../../lib/queries";
import { PageHeader } from "../../components/AppLayout";
import {
  Badge,
  Button,
  Card,
  cx,
  EmptyState,
  ErrorState,
  FormError,
  Modal,
  Notice,
  PlusIcon,
  Segmented,
  SelectField,
  Skeleton,
  TextField,
} from "../../components/ui";
import { SearchBox } from "../dashboard/Dashboard";
import { BeneficiaryForm, IconButton, WalletForm } from "../destinations/Destinations";

const SEGMENT_COLORS = ["#33A6F5", "#2EE6F0", "#171918", "#0B4A6F", "#1D3FA8", "#5CB8F7", "#7C5CF0", "#0FA3B8", "#F2994A"];

const toPreviewRule = (r: Rule) => ({
  id: r.id,
  rule_type: r.rule_type,
  fixed_amount: r.rule_type === "fixed" ? r.value : null,
  percent_bps: r.rule_type === "percent" ? r.value : null,
  priority: r.priority,
});

const describe = (r: Pick<Rule, "rule_type" | "value">) => (r.rule_type === "fixed" ? formatNaira(r.value) : formatPercent(r.value));

export default function Rules() {
  const { user } = useAuth();
  const rules = useRules();
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState<"all" | "active" | "paused">("all");
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<Rule | "new" | null>(null);
  const [deleting, setDeleting] = useState<Rule | null>(null);
  const [editingBaseline, setEditingBaseline] = useState(false);
  const queryClient = useQueryClient();

  // Opened from elsewhere, e.g. "Save & create rule" on a new beneficiary.
  useEffect(() => {
    if (params.get("new")) setEditing("new");
  }, [params]);

  const baseline = user?.expected_salary ?? 0;
  const sorted = useMemo(() => [...(rules.data ?? [])].sort((a, b) => a.priority - b.priority), [rules.data]);
  const active = sorted.filter((r) => r.is_active);
  const preview = baseline > 0 ? previewSplit(baseline, active.map(toPreviewRule)) : null;
  const lineFor = (id: string) => preview?.lines.find((l) => l.id === id);
  const colorFor = (id: string) => SEGMENT_COLORS[active.findIndex((r) => r.id === id) % SEGMENT_COLORS.length];

  const visible = sorted.filter((r) => {
    if (filter === "active" && !r.is_active) return false;
    if (filter === "paused" && r.is_active) return false;
    const q = search.trim().toLowerCase();
    return !q || `${r.name} ${r.destination_name}`.toLowerCase().includes(q);
  });

  const toggle = useMutation({
    mutationFn: (r: Rule) => api(`/api/rules/${r.id}/`, { method: "PATCH", body: { is_active: !r.is_active } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.rules }),
  });
  const reorder = useMutation({
    mutationFn: (ids: string[]) => api<Rule[]>("/api/rules/reorder/", { method: "POST", body: { rule_ids: ids } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.rules }),
  });
  const move = (rule: Rule, dir: -1 | 1) => {
    const ids = sorted.map((r) => r.id);
    const i = ids.indexOf(rule.id);
    const j = i + dir;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    reorder.mutate(ids);
  };

  const closeEditor = () => {
    setEditing(null);
    if (params.get("new")) setParams({});
  };

  return (
    <>
      <PageHeader title="Split Rules" crumb="Split Rules" actions={<Button size="lg" onClick={() => setEditing("new")}><PlusIcon /> Add New Rule</Button>} />
      <Card className="p-3 sm:p-4">
        {/* Baseline + allocation bar */}
        <section aria-label="Allocation overview" className="rounded-[14px] bg-gradient-to-b from-primary-50 to-white p-5">
          <div className="flex flex-wrap items-end justify-between gap-6">
            <div>
              <p className="text-xs text-muted">Monthly Salary Baseline</p>
              <p className="mt-1 flex items-center gap-3 text-2xl font-semibold">
                {baseline ? formatNaira(baseline) : "Not set"}
                <button type="button" className="text-sm font-normal text-primary hover:underline" onClick={() => setEditingBaseline(true)}>
                  {baseline ? "Edit" : "Set salary"}
                </button>
              </p>
            </div>
            <div className="flex gap-8">
              <div className="text-right">
                <p className="text-xs text-muted">Total Allocated</p>
                <p className="mt-1 text-lg font-semibold">{preview ? formatNaira(preview.allocated) : "—"}</p>
              </div>
              <div className="text-right">
                <p className="text-xs text-muted">Spend Account Remainder</p>
                <p className="mt-1 text-lg font-semibold text-success">{preview ? formatNaira(preview.leftover) : "—"}</p>
              </div>
            </div>
          </div>
          {preview ? (
            <AllocationBar baseline={baseline} lines={preview.lines} rules={active} colorFor={colorFor} />
          ) : (
            <p className="mt-5 text-sm text-muted">Set your monthly salary to preview how your rules split it. This is only a preview: real splits use the salary you actually receive.</p>
          )}
        </section>

        {/* Rules table */}
        <section aria-labelledby="all-rules" className="mt-5 rounded-[16px] border border-line bg-page/60 p-2">
          <div className="flex flex-wrap items-center justify-between gap-3 px-3 py-2.5">
            <h2 id="all-rules">All Salary Rules</h2>
            <div className="flex flex-wrap gap-2">
              <SearchBox value={search} onChange={setSearch} label="Search rules" />
              <Segmented label="Filter rules" value={filter} onChange={setFilter}
                options={[{ value: "all", label: "All" }, { value: "active", label: "Active" }, { value: "paused", label: "Paused" }]} />
            </div>
          </div>
          <FormError message={toggle.error ? errorMessage(toggle.error) : reorder.error ? errorMessage(reorder.error) : null} />
          {rules.isPending ? (
            <Skeleton className="h-48" />
          ) : rules.isError ? (
            <ErrorState message={errorMessage(rules.error)} onRetry={() => rules.refetch()} />
          ) : visible.length === 0 ? (
            <div className="rounded-[12px] bg-white">
              <EmptyState title={sorted.length ? "No rules match" : "No split rules yet"}
                body={sorted.length ? undefined : "A rule sends a fixed amount or a percentage of each salary to a wallet or a person. Rules run in the order shown."}
                action={!sorted.length && <Button onClick={() => setEditing("new")}><PlusIcon /> Add your first rule</Button>} />
            </div>
          ) : (
            <div className="overflow-x-auto rounded-[12px] border border-line bg-white">
              <table className="w-full min-w-[860px] text-left text-sm">
                <caption className="sr-only">Split rules in the order they run</caption>
                <thead className="text-xs text-muted">
                  <tr className="border-b border-line">
                    <th scope="col" className="px-3 py-3 font-medium">Order</th>
                    <th scope="col" className="px-3 py-3 font-medium">Rule Name</th>
                    <th scope="col" className="px-3 py-3 font-medium">Destination</th>
                    <th scope="col" className="px-3 py-3 font-medium">Method</th>
                    <th scope="col" className="px-3 py-3 font-medium">Date Created</th>
                    <th scope="col" className="px-3 py-3 font-medium">On baseline</th>
                    <th scope="col" className="px-3 py-3 text-right font-medium">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((r) => {
                    const index = sorted.indexOf(r);
                    const line = lineFor(r.id);
                    return (
                      <tr key={r.id} className={cx("border-b border-line last:border-0", !r.is_active && "text-muted")}>
                        <td className="px-3 py-3">
                          <div className="flex items-center gap-1">
                            <span className="w-5 text-center font-medium">{index + 1}</span>
                            <OrderButton label={`Move ${r.name || r.destination_name} up`} dir="up" disabled={index === 0 || reorder.isPending} onClick={() => move(r, -1)} />
                            <OrderButton label={`Move ${r.name || r.destination_name} down`} dir="down" disabled={index === sorted.length - 1 || reorder.isPending} onClick={() => move(r, 1)} />
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          <span className="flex items-center gap-2">
                            {r.is_active && <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: colorFor(r.id) }} aria-hidden="true" />}
                            {r.name || `${describe(r)} to ${r.destination_name}`}
                            {!r.is_active && <Badge>Paused</Badge>}
                          </span>
                        </td>
                        <td className="px-3 py-3">{r.destination_name} <span className="text-muted">({r.destination_type === "wallet" ? "wallet" : "transfer"})</span></td>
                        <td className="px-3 py-3">{describe(r)}</td>
                        <td className="px-3 py-3 whitespace-nowrap">{formatDateTime(r.created_at)}</td>
                        <td className="px-3 py-3 font-semibold">
                          {!r.is_active ? "—" : !line ? "—" : line.outcome === "allocated" ? formatNaira(line.amount) : <Badge tone="warning">Skipped: not enough left</Badge>}
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex justify-end gap-1">
                            <IconButton onClick={() => toggle.mutate(r)} label={`${r.is_active ? "Pause" : "Resume"} ${r.name || r.destination_name}`} icon={r.is_active ? "pause" : "play"} />
                            <IconButton onClick={() => setEditing(r)} label={`Edit ${r.name || r.destination_name}`} icon="edit" />
                            <IconButton onClick={() => setDeleting(r)} label={`Delete ${r.name || r.destination_name}`} icon="trash" danger />
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          <p className="px-3 py-3 text-xs text-muted">
            {sorted.length ? `Showing ${visible.length} of ${sorted.length} rules. Rules run top to bottom; if there isn't enough left for a rule, it's skipped (never part-paid) and the next one runs.` : ""}
          </p>
        </section>
      </Card>

      <RuleEditor
        open={editing !== null}
        rule={editing === "new" ? undefined : editing ?? undefined}
        preset={editing === "new" ? { type: (["wallet", "beneficiary"] as const).find((k) => k === params.get("new")) ?? null, id: params.get("id") } : undefined}
        rules={sorted}
        baseline={baseline}
        onClose={closeEditor}
      />
      <DeleteRule rule={deleting} onClose={() => setDeleting(null)} />
      <BaselineEditor open={editingBaseline} onClose={() => setEditingBaseline(false)} />
    </>
  );
}

function OrderButton({ label, dir, disabled, onClick }: { label: string; dir: "up" | "down"; disabled: boolean; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-label={label} title={label}
      className="grid h-7 w-7 place-items-center rounded-md text-ink hover:bg-page disabled:opacity-25">
      <svg viewBox="0 0 20 20" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <path d={dir === "up" ? "m5 12 5-5 5 5" : "m5 8 5 5 5-5"} strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </button>
  );
}

function AllocationBar({ baseline, lines, rules, colorFor }: { baseline: number; lines: PreviewLine[]; rules: Rule[]; colorFor: (id: string) => string }) {
  const allocated = lines.reduce((s, l) => s + l.amount, 0);
  const pct = Math.floor((allocated * 100) / baseline);
  const shown = lines.filter((l) => l.amount > 0);
  return (
    <div className="mt-6">
      <div className="mb-2 flex justify-between text-sm">
        <span className="text-muted">Allocation Progress: <strong className="text-ink">{pct}% of Salary</strong></span>
        <span className="text-muted">{formatNaira(baseline - allocated)} unallocated</span>
      </div>
      <div className="flex h-5 overflow-hidden rounded-[6px] bg-line/60" role="img"
        aria-label={`${pct}% of your salary is allocated by your rules; ${formatNaira(baseline - allocated)} stays in your salary account.`}>
        {shown.map((l) => (
          <span key={l.id} style={{ width: `${(l.amount * 100) / baseline}%`, background: colorFor(l.id) }}
            className="h-full bg-[linear-gradient(135deg,rgba(255,255,255,.18)_25%,transparent_25%,transparent_50%,rgba(255,255,255,.18)_50%,rgba(255,255,255,.18)_75%,transparent_75%)] bg-[length:10px_10px]" />
        ))}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-sm">
        {rules.map((r) => (
          <li key={r.id} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: colorFor(r.id) }} aria-hidden="true" />
            {r.destination_name}
          </li>
        ))}
        <li className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-line" aria-hidden="true" />Spend Balance</li>
      </ul>
    </div>
  );
}

/* ---------- Add / edit rule ---------- */

function RuleEditor({ open, rule, preset, rules, baseline, onClose }: {
  open: boolean;
  rule?: Rule;
  preset?: { type: "wallet" | "beneficiary" | null; id: string | null };
  rules: Rule[];
  baseline: number;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const wallets = useWallets();
  const beneficiaries = useBeneficiaries();
  const [name, setName] = useState("");
  const [destType, setDestType] = useState<"wallet" | "beneficiary">("wallet");
  const [destId, setDestId] = useState("");
  const [method, setMethod] = useState<"fixed" | "percent">("fixed");
  const [amountText, setAmountText] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState<"wallet" | "beneficiary" | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrors({});
    setFormError(null);
    if (rule) {
      setName(rule.name);
      setDestType(rule.destination_type);
      setDestId((rule.wallet ?? rule.beneficiary) || "");
      setMethod(rule.rule_type);
      setAmountText(rule.rule_type === "fixed" ? koboToInput(rule.value) : formatPercent(rule.value).replace("%", ""));
      setIsActive(rule.is_active);
    } else {
      setName("");
      setDestType(preset?.type ?? "wallet");
      setDestId(preset?.id ?? "");
      setMethod("fixed");
      setAmountText("");
      setIsActive(true);
    }
  }, [open, rule, preset?.type, preset?.id]);

  const value = method === "fixed" ? parseNairaToKobo(amountText) : parsePercentToBps(amountText);
  const destQuery = destType === "wallet" ? wallets : beneficiaries;
  const options = destQuery.data ?? [];

  // Live preview: this rule (as edited) among the other active rules, on the baseline salary.
  const draftId = rule?.id ?? "__draft__";
  const live = useMemo(() => {
    if (!baseline || !value || !isActive) return null;
    const others = rules.filter((r) => r.is_active && r.id !== draftId).map(toPreviewRule);
    const priority = rule?.priority ?? (rules.length ? Math.max(...rules.map((r) => r.priority)) + 1 : 1);
    const draft = { id: draftId, rule_type: method, fixed_amount: method === "fixed" ? value : null, percent_bps: method === "percent" ? value : null, priority };
    const result = previewSplit(baseline, [...others, draft]);
    return { result, line: result.lines.find((l) => l.id === draftId)! };
  }, [baseline, value, isActive, rules, draftId, rule?.priority, method]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!destId) next.destination = `Choose a ${destType === "wallet" ? "wallet" : "beneficiary"}.`;
    if (!value) next.value = method === "fixed" ? "Enter an amount in naira, e.g. 50,000." : "Enter a percentage between 0.01 and 100.";
    setErrors(next);
    if (Object.keys(next).length) return;
    setSaving(true);
    setFormError(null);
    const body = {
      name: name.trim(),
      wallet: destType === "wallet" ? destId : null,
      beneficiary: destType === "beneficiary" ? destId : null,
      rule_type: method,
      value,
      is_active: isActive,
    };
    try {
      await api(rule ? `/api/rules/${rule.id}/` : "/api/rules/", { method: rule ? "PATCH" : "POST", body });
      await queryClient.invalidateQueries({ queryKey: keys.rules });
      onClose();
    } catch (err) {
      if (err instanceof ApiError && Object.keys(err.fieldErrors).length) {
        const fe = err.fieldErrors;
        setErrors({ value: fe.value, destination: fe.wallet ?? fe.beneficiary, name: fe.name });
        if (fe.non_field_errors) setFormError(fe.non_field_errors);
      } else setFormError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <Modal open={open && !creating} onClose={onClose} size="lg" title={rule ? "Edit split rule" : "Add New Rule"}
        description="Send a fixed amount or a percentage of each salary to a wallet or a person."
        footer={
          <div className="flex gap-3">
            <Button variant="secondary" className="flex-1" onClick={onClose}>Cancel</Button>
            <Button type="submit" form="rule-form" className="flex-1" loading={saving}>{rule ? "Save rule" : "Create rule"}</Button>
          </div>
        }>
        <form id="rule-form" onSubmit={save} noValidate className="space-y-5 pt-2">
          <FormError message={formError} />
          <TextField label="Rule name (optional)" placeholder="e.g. Mother's monthly allowance" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} error={errors.name} />

          <fieldset>
            <legend className="mb-2 text-sm font-medium">Where should the money go?</legend>
            <Segmented label="Destination type" value={destType} onChange={(t) => { setDestType(t); setDestId(""); }}
              options={[{ value: "wallet", label: "Savings wallet" }, { value: "beneficiary", label: "Beneficiary (bank transfer)" }]} />
            <div className="mt-3 flex items-end gap-2">
              <SelectField className="flex-1" label={destType === "wallet" ? "Wallet" : "Beneficiary"} value={destId} onChange={(e) => setDestId(e.target.value)} error={errors.destination}>
                <option value="">{destQuery.isPending ? "Loading…" : destQuery.isError ? "Couldn't load. Close and try again." : options.length ? "Choose…" : destType === "wallet" ? "No wallets yet: use New" : "No beneficiaries yet: use New"}</option>
                {options.map((o) => (
                  <option key={o.id} value={o.id}>
                    {"bank_name" in o ? `${o.name} · ${o.bank_name} ****${o.account_number.slice(-4)}` : o.name}
                  </option>
                ))}
              </SelectField>
              <Button variant="secondary" className="mb-0 h-12" onClick={() => setCreating(destType)}>
                <PlusIcon /> New
              </Button>
            </div>
          </fieldset>

          <fieldset>
            <legend className="mb-2 text-sm font-medium">How much?</legend>
            <Segmented label="Method" value={method} onChange={(m) => { setMethod(m); setAmountText(""); }}
              options={[{ value: "fixed", label: "Fixed amount (₦)" }, { value: "percent", label: "Percentage of salary (%)" }]} />
            <TextField className="mt-3" label={method === "fixed" ? "Amount in naira" : "Percentage"} inputMode="decimal"
              placeholder={method === "fixed" ? "50,000" : "10"} value={amountText} onChange={(e) => setAmountText(e.target.value)} error={errors.value}
              hint={method === "percent" ? "Worked out on each salary received and rounded down to the kobo." : undefined} />
          </fieldset>

          <label className="flex items-center gap-3 text-sm">
            <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} className="h-4 w-4 accent-[var(--color-primary)]" />
            Active (runs on the next split)
          </label>

          <div className="rounded-[12px] bg-page p-4" aria-live="polite">
            <p className="text-sm font-medium">Live preview</p>
            {!baseline ? (
              <p className="mt-1 text-sm text-muted">Set your monthly salary on the Split Rules page to see a preview.</p>
            ) : !live ? (
              <p className="mt-1 text-sm text-muted">Enter an amount to see what this rule sends from a {formatNaira(baseline)} salary.</p>
            ) : (
              <div className="mt-2 space-y-1 text-sm">
                {live.line.outcome === "allocated" ? (
                  <p>On a <strong>{formatNaira(baseline)}</strong> salary this rule sends <strong className="text-primary-600">{formatNaira(live.line.amount)}</strong>.</p>
                ) : (
                  <Notice tone="warning">On a {formatNaira(baseline)} salary there won't be enough left when this rule runs ({formatNaira(live.line.requested)} needed), so it would be skipped.</Notice>
                )}
                <p className="text-muted">All rules: {formatNaira(live.result.allocated)} allocated, {formatNaira(live.result.leftover)} stays in your salary account.</p>
              </div>
            )}
          </div>
        </form>
      </Modal>
      <WalletForm open={creating === "wallet"} onClose={() => setCreating(null)} onSaved={(w) => { setDestType("wallet"); setDestId(w.id); }} />
      <BeneficiaryForm open={creating === "beneficiary"} onClose={() => setCreating(null)} onSaved={(b) => { setDestType("beneficiary"); setDestId(b.id); }} />
    </>
  );
}

function DeleteRule({ rule, onClose }: { rule: Rule | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api(`/api/rules/${rule!.id}/`, { method: "DELETE" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.rules });
      onClose();
    },
  });
  return (
    <Modal open={!!rule} onClose={() => { remove.reset(); onClose(); }} size="sm" title="Delete this rule?"
      description="Past splits keep their records. Tip: pause a rule instead if you may need it again."
      footer={
        <div className="flex gap-3">
          <Button variant="secondary" className="flex-1" onClick={onClose}>Cancel</Button>
          <Button variant="danger" className="flex-1" loading={remove.isPending} onClick={() => remove.mutate()}>Delete rule</Button>
        </div>
      }>
      <FormError message={remove.error ? errorMessage(remove.error) : null} />
    </Modal>
  );
}

export function BaselineEditor({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { user, setUser } = useAuth();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) {
      setText(user?.expected_salary ? koboToInput(user.expected_salary) : "");
      setError(null);
    }
  }, [open, user?.expected_salary]);
  const save = useMutation({
    mutationFn: (kobo: number) => api<User>("/api/auth/me/", { method: "PATCH", body: { expected_salary: kobo } }),
    onSuccess: (u) => {
      setUser(u);
      onClose();
    },
  });
  return (
    <Modal open={open} onClose={onClose} size="sm" title="Monthly salary baseline"
      description="Used only to preview your rules. Real splits always use the salary you actually receive."
      footer={<Button className="w-full" loading={save.isPending} onClick={() => {
        const kobo = parseNairaToKobo(text);
        if (!kobo) return setError("Enter your monthly salary in naira, e.g. 850,000.");
        save.mutate(kobo);
      }}>Save</Button>}>
      <div className="space-y-3 pt-2">
        <FormError message={save.error ? errorMessage(save.error) : null} />
        <TextField label="Monthly salary (₦)" inputMode="decimal" placeholder="850,000" value={text} onChange={(e) => setText(e.target.value)} error={error ?? undefined} />
      </div>
    </Modal>
  );
}
