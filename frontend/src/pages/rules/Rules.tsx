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
  const [chosenPosition, setPosition] = useState<number | null>(null); // null = run last
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState<"wallet" | "beneficiary" | null>(null);

  // Rules in run order, without the one being edited; the edited/new rule is placed at `position`.
  const others = useMemo(() => [...rules].filter((r) => r.id !== rule?.id).sort((a, b) => a.priority - b.priority), [rules, rule?.id]);
  const positions = others.length + 1;
  const position = Math.min(chosenPosition ?? positions, positions);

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
      setPosition([...rules].sort((a, b) => a.priority - b.priority).findIndex((r) => r.id === rule.id) + 1);
    } else {
      setName("");
      setDestType(preset?.type ?? "wallet");
      setDestId(preset?.id ?? "");
      setMethod("fixed");
      setAmountText("");
      setIsActive(true);
      setPosition(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, rule, preset?.type, preset?.id]);

  const value = method === "fixed" ? parseNairaToKobo(amountText) : parsePercentToBps(amountText);
  const destQuery = destType === "wallet" ? wallets : beneficiaries;
  const options = destQuery.data ?? [];

  // Live preview: this rule (as edited, at the chosen position) among the other active rules.
  const draftId = rule?.id ?? "__draft__";
  const live = useMemo(() => {
    if (!baseline || !value || !isActive) return null;
    const ordered = [...others];
    ordered.splice(Math.min(position, positions) - 1, 0, { id: draftId, is_active: true } as Rule);
    const specs = ordered
      .map((r, i) => (r.id === draftId
        ? { id: draftId, rule_type: method, fixed_amount: method === "fixed" ? value : null, percent_bps: method === "percent" ? value : null, priority: i + 1 }
        : r.is_active ? { ...toPreviewRule(r), priority: i + 1 } : null))
      .filter((s): s is NonNullable<typeof s> => s !== null);
    const result = previewSplit(baseline, specs);
    return { result, line: result.lines.find((l) => l.id === draftId)! };
  }, [baseline, value, isActive, others, draftId, method, position, positions]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const next: Record<string, string> = {};
    if (!name.trim()) next.name = "Give this rule a name, e.g. Mum's monthly allowance.";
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
      const saved = await api<Rule>(rule ? `/api/rules/${rule.id}/` : "/api/rules/", { method: rule ? "PATCH" : "POST", body });
      // Put the rule at the chosen position if that changes the run order.
      const desired = others.map((r) => r.id);
      desired.splice(Math.min(position, positions) - 1, 0, saved.id);
      const current = [...others, saved].sort((a, b) => a.priority - b.priority).map((r) => r.id);
      if (desired.join() !== current.join()) await api("/api/rules/reorder/", { method: "POST", body: { rule_ids: desired } });
      await queryClient.invalidateQueries({ queryKey: keys.rules });
      onClose();
    } catch (err) {
      await queryClient.invalidateQueries({ queryKey: keys.rules });
      if (err instanceof ApiError && Object.keys(err.fieldErrors).length) {
        const fe = err.fieldErrors;
        setErrors({ value: fe.value, destination: fe.wallet ?? fe.beneficiary, name: fe.name });
        if (fe.non_field_errors) setFormError(fe.non_field_errors);
      } else setFormError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const label = (text: string) => <>{text} <span className="text-danger" aria-hidden="true">*</span></>;

  return (
    <>
      <Modal open={open && !creating} onClose={onClose} size="lg" centered
        title={rule ? "Edit Split Rule" : "Create Split Rule"}
        description="Configure automatic distribution of incoming funds"
        footer={
          <Button type="submit" form="rule-form" size="lg" className="w-full" loading={saving}>
            {rule ? "Save Changes" : "Activate Split Rule"}
          </Button>
        }>
        <form id="rule-form" onSubmit={save} noValidate className="space-y-6 pt-4">
          <FormError message={formError} />

          <div className="grid gap-4 sm:grid-cols-[2fr_1fr]">
            <TextField label={label("Rule Name")} placeholder="e.g Payment for gbase" maxLength={80} value={name}
              onChange={(e) => setName(e.target.value)} error={errors.name} />
            <SelectField label="Priority" value={String(position)} onChange={(e) => setPosition(Number(e.target.value))}
              hint="Rules run in this order.">
              {Array.from({ length: positions }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>{n === 1 ? "1 (runs first)" : n === positions ? `${n} (runs last)` : n}</option>
              ))}
            </SelectField>
          </div>

          <fieldset>
            <legend className="mb-2 text-sm font-medium">{label("Destination Type")}</legend>
            <div className="grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Destination type">
              {([
                { value: "wallet", title: "Move to Wallet", body: "Internal budget, savings, etc.", icon: "M4 7h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM4 7l11-3v3M16 13h2" },
                { value: "beneficiary", title: "Send to Beneficiary", body: "External bank payout", icon: "M3 10 12 4l9 6M5 10v8m4-8v8m6-8v8m4-8v8M3 20h18" },
              ] as const).map((o) => {
                const selected = destType === o.value;
                return (
                  <button key={o.value} type="button" role="radio" aria-checked={selected}
                    onClick={() => { if (!selected) { setDestType(o.value); setDestId(""); } }}
                    className={cx("flex items-center gap-3 rounded-[14px] border p-4 text-left transition-colors",
                      selected ? "border-ink bg-white shadow-sm" : "border-line bg-page/60 hover:border-subtle")}>
                    <span className={cx("grid h-10 w-10 shrink-0 place-items-center rounded-[10px]", selected ? "bg-primary-50 text-primary" : "bg-white text-muted")} aria-hidden="true">
                      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={o.icon} /></svg>
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold">{o.title}</span>
                      <span className="block text-xs text-muted">{o.body}</span>
                    </span>
                    <span className={cx("grid h-5 w-5 shrink-0 place-items-center rounded-full border-2", selected ? "border-ink" : "border-line")} aria-hidden="true">
                      {selected && <span className="h-2.5 w-2.5 rounded-full bg-ink" />}
                    </span>
                  </button>
                );
              })}
            </div>
          </fieldset>

          <div className="flex items-end gap-2">
            <SelectField className="flex-1" label={label(destType === "wallet" ? "Select Wallet" : "Select Beneficiary")}
              value={destId} onChange={(e) => setDestId(e.target.value)} error={errors.destination}>
              <option value="">{destQuery.isPending ? "Loading…" : destQuery.isError ? "Couldn't load. Close and try again." : options.length ? "Choose…" : destType === "wallet" ? "No wallets yet: use New" : "No beneficiaries yet: use New"}</option>
              {options.map((o) => (
                <option key={o.id} value={o.id}>
                  {"bank_name" in o ? `${o.name} · ${o.bank_name} ****${o.account_number.slice(-4)}` : `${o.name} (current bal: ${formatNaira(o.balance ?? 0)})`}
                </option>
              ))}
            </SelectField>
            <Button variant="secondary" className={cx("h-12", errors.destination && "mb-6")} onClick={() => setCreating(destType)}>
              <PlusIcon /> New
            </Button>
          </div>

          <fieldset>
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <legend className="text-sm font-medium">{label("Allocation Method & Value")}</legend>
              <Segmented label="Allocation method" value={method} onChange={(m) => { setMethod(m); setAmountText(""); }}
                options={[{ value: "fixed", label: "Fix Amount (₦)" }, { value: "percent", label: "Percentage (%)" }]} />
            </div>
            <TextField label={method === "fixed" ? "Amount in naira" : "Percentage of each salary"} hideLabel inputMode="decimal"
              placeholder={method === "fixed" ? "e.g ₦50,000" : "e.g 10%"} value={amountText}
              onChange={(e) => setAmountText(e.target.value.replace(/[₦%]/g, ""))} error={errors.value}
              hint={method === "percent" ? "Worked out on each salary received and rounded down to the kobo." : undefined} />
          </fieldset>

          <div className="space-y-3 rounded-[12px] border border-line bg-page/50 p-4">
            <label className="flex items-center justify-between gap-3 text-sm">
              <span>
                <span className="font-medium">Active</span>
                <span className="block text-xs text-muted">Paused rules are skipped until you resume them.</span>
              </span>
              <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} className="h-4 w-4 accent-[var(--color-primary)]" />
            </label>
            <div className="border-t border-line pt-3 text-sm" aria-live="polite">
              {!baseline ? (
                <p className="text-muted">Set your monthly salary on the Split Rules page to preview this rule.</p>
              ) : !live ? (
                <p className="text-muted">Enter a value to see what this rule sends from a {formatNaira(baseline)} salary.</p>
              ) : live.line.outcome === "allocated" ? (
                <p className="text-muted">
                  On a {formatNaira(baseline)} salary this rule sends <strong className="text-ink">{formatNaira(live.line.amount)}</strong>.
                  All rules: {formatNaira(live.result.allocated)} allocated, {formatNaira(live.result.leftover)} left.
                </p>
              ) : (
                <p className="text-warning">
                  On a {formatNaira(baseline)} salary there won't be enough left when this rule runs ({formatNaira(live.line.requested)} needed), so it would be skipped. Try a higher priority.
                </p>
              )}
            </div>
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
