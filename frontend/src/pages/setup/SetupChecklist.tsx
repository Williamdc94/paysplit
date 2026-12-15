import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { api, errorMessage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import type { User } from "../../lib/types";
import { formatNaira, koboToInput, parseNairaToKobo } from "../../lib/money";
import { useBeneficiaries, useRules, useWallets } from "../../lib/queries";
import { Button, Card, cx, FormError, Modal, PlusIcon, SelectField, TextField } from "../../components/ui";
import { BeneficiaryForm, WalletForm } from "../destinations/Destinations";

type StepId = "income" | "wallets" | "recipients" | "rules";
const STEPS: { id: StepId; label: string; hint: string }[] = [
  { id: "income", label: "Income", hint: "Employer, salary and pay day" },
  { id: "wallets", label: "Wallets", hint: "Savings pots for your money" },
  { id: "recipients", label: "Recipients", hint: "People you send money to" },
  { id: "rules", label: "Rules", hint: "How each salary is split" },
];

/** Which setup steps are done, from data the app already loads. */
export function useSetupProgress() {
  const { user } = useAuth();
  const wallets = useWallets();
  const beneficiaries = useBeneficiaries();
  const rules = useRules();
  const done: Record<StepId, boolean> = {
    income: !!(user?.pay_day && user?.expected_salary),
    wallets: (wallets.data?.length ?? 0) > 0,
    recipients: (beneficiaries.data?.length ?? 0) > 0,
    rules: (rules.data?.some((r) => r.is_active) ?? false),
  };
  const loading = wallets.isPending || beneficiaries.isPending || rules.isPending;
  const count = Object.values(done).filter(Boolean).length;
  return { done, count, total: STEPS.length, loading, complete: count === STEPS.length };
}

/** Small dashboard card shown until setup is complete. */
export function SetupPrompt({ onOpen }: { onOpen: () => void }) {
  const { count, total, loading, complete } = useSetupProgress();
  if (loading || complete) return null;
  return (
    <Card className="mt-6 flex flex-wrap items-center justify-between gap-4 p-5">
      <div className="flex items-center gap-4">
        <ProgressRing value={count} total={total} />
        <div>
          <p className="font-semibold">Finish setting up PaySplit</p>
          <p className="text-sm text-muted">{count} of {total} steps done. Add your income, wallets, recipients and rules so your next salary splits itself.</p>
        </div>
      </div>
      <Button onClick={onOpen}>Continue setup</Button>
    </Card>
  );
}

function ProgressRing({ value, total }: { value: number; total: number }) {
  const r = 18;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 44 44" className="h-11 w-11 shrink-0" role="img" aria-label={`${value} of ${total} steps done`}>
      <circle cx="22" cy="22" r={r} fill="none" stroke="var(--color-line)" strokeWidth="4" />
      <circle cx="22" cy="22" r={r} fill="none" stroke="var(--color-primary)" strokeWidth="4" strokeLinecap="round"
        strokeDasharray={`${(c * value) / total} ${c}`} transform="rotate(-90 22 22)" />
      <text x="22" y="26" textAnchor="middle" className="fill-ink text-[11px] font-semibold">{value}/{total}</text>
    </svg>
  );
}

export function SetupChecklist({ open, onClose }: { open: boolean; onClose: () => void }) {
  const progress = useSetupProgress();
  const [step, setStep] = useState<StepId>("income");
  const [creating, setCreating] = useState<"wallet" | "beneficiary" | null>(null);

  // Open on the first unfinished step.
  useEffect(() => {
    if (open && !progress.loading) setStep(STEPS.find((s) => !progress.done[s.id])?.id ?? "income");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, progress.loading]);

  const index = STEPS.findIndex((s) => s.id === step);
  const next = () => (index < STEPS.length - 1 ? setStep(STEPS[index + 1].id) : onClose());

  return (
    <>
      <Modal open={open && !creating} onClose={onClose} size="lg" title="Set up your salary split"
        description={`${progress.count} of ${progress.total} steps done. You can change any of this later.`}>
        <div className="grid gap-5 pt-2 sm:grid-cols-[190px_1fr]">
          <ol className="flex gap-2 overflow-x-auto sm:flex-col" aria-label="Setup steps">
            {STEPS.map((s, i) => (
              <li key={s.id}>
                <button type="button" onClick={() => setStep(s.id)} aria-current={s.id === step ? "step" : undefined}
                  className={cx("flex w-full items-center gap-3 rounded-[10px] px-3 py-2.5 text-left text-sm whitespace-nowrap",
                    s.id === step ? "bg-primary-50 font-semibold text-ink" : "text-muted hover:bg-page")}>
                  <span className={cx("grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-semibold",
                    progress.done[s.id] ? "bg-success text-white" : s.id === step ? "bg-primary text-white" : "bg-line text-ink")}>
                    {progress.done[s.id] ? "✓" : i + 1}
                  </span>
                  <span>
                    {s.label}
                    <span className="sr-only">{progress.done[s.id] ? " (done)" : " (to do)"}</span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
          <div className="min-h-[320px]">
            {step === "income" && <IncomeStep onDone={next} />}
            {step === "wallets" && <ListStep kind="wallet" onAdd={() => setCreating("wallet")} onNext={next} />}
            {step === "recipients" && <ListStep kind="beneficiary" onAdd={() => setCreating("beneficiary")} onNext={next} />}
            {step === "rules" && <RulesStep onClose={onClose} />}
          </div>
        </div>
      </Modal>
      <WalletForm open={creating === "wallet"} onClose={() => setCreating(null)} />
      <BeneficiaryForm open={creating === "beneficiary"} onClose={() => setCreating(null)} />
    </>
  );
}

function StepHeading({ title, body }: { title: string; body: string }) {
  return (
    <div className="mb-4">
      <h3 className="text-lg font-semibold">{title}</h3>
      <p className="mt-1 text-sm text-muted">{body}</p>
    </div>
  );
}

function IncomeStep({ onDone }: { onDone: () => void }) {
  const { user, setUser } = useAuth();
  const [employer, setEmployer] = useState("");
  const [salary, setSalary] = useState("");
  const [payDay, setPayDay] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!user) return;
    setEmployer(user.employer ?? "");
    setSalary(user.expected_salary ? koboToInput(user.expected_salary) : "");
    setPayDay(user.pay_day ? String(user.pay_day) : "");
  }, [user]);
  const save = useMutation({
    mutationFn: (body: Partial<User>) => api<User>("/api/auth/me/", { method: "PATCH", body }),
    onSuccess: (u) => { setUser(u); onDone(); },
  });
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const kobo = parseNairaToKobo(salary);
    const next: Record<string, string> = {};
    if (!kobo) next.salary = "Enter your monthly salary in naira, e.g. 850,000.";
    if (!payDay) next.payDay = "Choose the day your salary usually arrives.";
    setErrors(next);
    if (Object.keys(next).length) return;
    save.mutate({ employer: employer.trim(), expected_salary: kobo, pay_day: Number(payDay) });
  };
  return (
    <form noValidate onSubmit={submit} className="space-y-4">
      <StepHeading title="Your income" body="Your pay day schedules the automatic split. The salary amount is only used to preview your rules; real splits use what actually arrives." />
      <FormError message={save.error ? errorMessage(save.error) : null} />
      <TextField label="Employer (optional)" placeholder="e.g. Talent Nation" value={employer} onChange={(e) => setEmployer(e.target.value)} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Monthly Salary Amount (₦)" inputMode="decimal" placeholder="850,000" value={salary} onChange={(e) => setSalary(e.target.value)} error={errors.salary} />
        <SelectField label="Payday day" value={payDay} onChange={(e) => setPayDay(e.target.value)} error={errors.payDay}>
          <option value="">Choose…</option>
          {Array.from({ length: 31 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>Day {d}</option>)}
        </SelectField>
      </div>
      <Button type="submit" loading={save.isPending}>Save and continue</Button>
    </form>
  );
}

function ListStep({ kind, onAdd, onNext }: { kind: "wallet" | "beneficiary"; onAdd: () => void; onNext: () => void }) {
  const wallets = useWallets();
  const beneficiaries = useBeneficiaries();
  const query = kind === "wallet" ? wallets : beneficiaries;
  const items = (query.data ?? []).map((x) =>
    "bank_name" in x
      ? { id: x.id, name: x.name, detail: `${x.bank_name} · ****${x.account_number.slice(-4)}` }
      : { id: x.id, name: x.name, detail: x.target_amount ? `Target ${formatNaira(x.target_amount)}` : "No target" });
  return (
    <div>
      <StepHeading
        title={kind === "wallet" ? "Savings wallets" : "Recipients"}
        body={kind === "wallet"
          ? "Wallets are pots inside PaySplit, e.g. Emergency fund or Rent. Money moved here stays yours."
          : "People you pay every month. We check the account name with the bank before saving."} />
      {query.isPending ? (
        <p className="text-sm text-muted">Loading…</p>
      ) : query.isError ? (
        <p className="text-sm text-danger" role="alert">{errorMessage(query.error)} <button type="button" className="underline" onClick={() => query.refetch()}>Try again</button></p>
      ) : items.length === 0 ? (
        <p className="rounded-[12px] bg-page p-4 text-sm text-muted">None yet. {kind === "wallet" ? "Create your first wallet." : "Add the first person you send money to."}</p>
      ) : (
        <ul className="divide-y divide-line rounded-[12px] border border-line">
          {items.map((i) => (
            <li key={i.id} className="flex justify-between gap-3 px-4 py-3 text-sm">
              <span className="font-medium">{i.name}</span>
              <span className="text-muted">{i.detail}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-5 flex flex-wrap gap-3">
        <Button variant="secondary" onClick={onAdd}><PlusIcon /> {kind === "wallet" ? "Create wallet" : "Add recipient"}</Button>
        <Button onClick={onNext}>{items.length ? "Continue" : "Skip for now"}</Button>
      </div>
    </div>
  );
}

function RulesStep({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const rules = useRules();
  const active = (rules.data ?? []).filter((r) => r.is_active);
  return (
    <div>
      <StepHeading title="Split rules" body="Rules say how much of each salary goes where: a fixed amount or a percentage, run in the order you choose. Whatever isn't allocated stays in your salary account." />
      {rules.isPending ? (
        <p className="text-sm text-muted">Loading…</p>
      ) : rules.isError ? (
        <p className="text-sm text-danger" role="alert">{errorMessage(rules.error)} <button type="button" className="underline" onClick={() => rules.refetch()}>Try again</button></p>
      ) : active.length ? (
        <ul className="divide-y divide-line rounded-[12px] border border-line">
          {active.map((r) => (
            <li key={r.id} className="flex justify-between gap-3 px-4 py-3 text-sm">
              <span className="font-medium">{r.name || r.destination_name}</span>
              <span className="text-muted">{r.rule_type === "fixed" ? formatNaira(r.value) : `${r.value / 100}%`} → {r.destination_name}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-[12px] bg-page p-4 text-sm text-muted">No active rules yet. Add one and preview it against your salary.</p>
      )}
      <div className="mt-5 flex flex-wrap gap-3">
        <Button variant="secondary" onClick={() => { onClose(); navigate("/rules?new=1"); }}><PlusIcon /> Add a rule</Button>
        <Button onClick={onClose}>{active.length ? "Finish" : "Close for now"}</Button>
      </div>
    </div>
  );
}
