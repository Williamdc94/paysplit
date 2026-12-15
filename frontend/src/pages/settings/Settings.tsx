import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api, ApiError, errorMessage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import type { User } from "../../lib/types";
import { koboToInput, parseNairaToKobo } from "../../lib/money";
import { formatDate } from "../../lib/format";
import { keys, useCollectionAccount } from "../../lib/queries";
import { PageHeader } from "../../components/AppLayout";
import { Badge, Button, Card, FormError, Notice, PasswordField, SelectField, Skeleton, TextField } from "../../components/ui";

export default function Settings() {
  return (
    <>
      <PageHeader title="Profile & Settings" crumb="Profile & Settings" />
      <div className="grid gap-5 lg:grid-cols-[1fr_380px]">
        <div className="space-y-5">
          <ProfileSection />
          <SalarySection />
          <PasswordSection />
        </div>
        <div className="space-y-5">
          <IdentitySection />
          <AccountSection />
        </div>
      </div>
    </>
  );
}

function Section({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  const id = title.toLowerCase().replace(/\W+/g, "-");
  return (
    <Card className="p-5 sm:p-6">
      <section aria-labelledby={id}>
        <h2 id={id} className="text-lg font-semibold">{title}</h2>
        {description && <p className="mt-1 text-sm text-muted">{description}</p>}
        <div className="mt-5">{children}</div>
      </section>
    </Card>
  );
}

function useSaveMe() {
  const { setUser } = useAuth();
  return useMutation({
    mutationFn: (body: Partial<User>) => api<User>("/api/auth/me/", { method: "PATCH", body }),
    onSuccess: (u) => setUser(u),
  });
}

/* ---------- Profile ---------- */

const profileSchema = z.object({
  first_name: z.string().trim().min(1, "Enter your first name."),
  last_name: z.string().trim().min(1, "Enter your last name."),
  phone: z.string().trim().regex(/^\+?[0-9]{7,15}$/, "Enter a valid phone number."),
});

function ProfileSection() {
  const { user } = useAuth();
  const save = useSaveMe();
  const [saved, setSaved] = useState(false);
  const verified = user?.kyc_status === "verified";
  const { register, handleSubmit, formState, reset } = useForm<z.infer<typeof profileSchema>>({ resolver: zodResolver(profileSchema) });
  useEffect(() => {
    if (user) reset({ first_name: user.first_name, last_name: user.last_name, phone: user.phone });
  }, [user, reset]);

  return (
    <Section title="Profile" description={verified ? "Your legal name is locked because it was confirmed during identity verification." : undefined}>
      <form noValidate className="space-y-4" onSubmit={handleSubmit(async (v) => {
        setSaved(false);
        await save.mutateAsync(verified ? { phone: v.phone } : v).then(() => setSaved(true)).catch(() => undefined);
      })}>
        {saved && <Notice tone="success">Profile saved.</Notice>}
        <FormError message={save.error ? errorMessage(save.error) : null} />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="First name" disabled={verified} error={formState.errors.first_name?.message} {...register("first_name")} />
          <TextField label="Last name" disabled={verified} error={formState.errors.last_name?.message} {...register("last_name")} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Email" value={user?.email ?? ""} disabled readOnly hint="Your sign-in email can't be changed." />
          <TextField label="Phone number" type="tel" error={formState.errors.phone?.message} {...register("phone")} />
        </div>
        <Button type="submit" loading={formState.isSubmitting}>Save profile</Button>
      </form>
    </Section>
  );
}

/* ---------- Salary & automation ---------- */

function SalarySection() {
  const { user } = useAuth();
  const save = useSaveMe();
  const [employer, setEmployer] = useState("");
  const [salary, setSalary] = useState("");
  const [payDay, setPayDay] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!user) return;
    setEmployer(user.employer ?? "");
    setSalary(user.expected_salary ? koboToInput(user.expected_salary) : "");
    setPayDay(user.pay_day ? String(user.pay_day) : "");
  }, [user]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaved(false);
    const kobo = salary.trim() ? parseNairaToKobo(salary) : null;
    if (salary.trim() && !kobo) return setError("Enter your monthly salary in naira, e.g. 850,000.");
    setError(null);
    await save.mutateAsync({ employer: employer.trim(), expected_salary: kobo, pay_day: payDay ? Number(payDay) : null }).then(() => setSaved(true)).catch(() => undefined);
  };

  return (
    <Section title="Salary & automation" description="Your pay day drives the scheduled split. Expected salary is only used to preview rules.">
      <form noValidate className="space-y-4" onSubmit={submit}>
        {saved && <Notice tone="success">Saved.</Notice>}
        <FormError message={save.error ? errorMessage(save.error) : null} />
        <div className="grid gap-4 sm:grid-cols-3">
          <TextField label="Employer" value={employer} onChange={(e) => setEmployer(e.target.value)} placeholder="e.g. Talent Nation" />
          <TextField label="Monthly salary (₦)" inputMode="decimal" value={salary} onChange={(e) => setSalary(e.target.value)} placeholder="850,000" error={error ?? undefined} />
          <SelectField label="Pay day" value={payDay} onChange={(e) => setPayDay(e.target.value)} hint="Later than the month's last day? We use the last day.">
            <option value="">Not set</option>
            {Array.from({ length: 31 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{ordinal(d)} of the month</option>)}
          </SelectField>
        </div>
        <Button type="submit" loading={save.isPending}>Save salary details</Button>
      </form>
      <div className="mt-6 flex items-start justify-between gap-4 rounded-[12px] border border-line p-4">
        <div>
          <p id="automation-label" className="font-medium">Automatic splitting</p>
          <p className="mt-0.5 text-sm text-muted">When on, your salary is split as soon as it arrives (and on your pay day). When off, use "Split now" on the dashboard.</p>
        </div>
        <Toggle labelledBy="automation-label" checked={!!user?.automation_enabled} disabled={save.isPending}
          onChange={(v) => save.mutate({ automation_enabled: v })} />
      </div>
    </Section>
  );
}

function Toggle({ checked, onChange, labelledBy, disabled }: { checked: boolean; onChange: (v: boolean) => void; labelledBy: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-labelledby={labelledBy} disabled={disabled} onClick={() => onChange(!checked)}
      className={`relative h-7 w-12 shrink-0 rounded-full transition-colors disabled:opacity-60 ${checked ? "bg-primary" : "bg-line"}`}>
      <span className={`absolute top-1 left-1 h-5 w-5 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-5" : ""}`} />
    </button>
  );
}

const ordinal = (n: number) => `${n}${n % 10 === 1 && n !== 11 ? "st" : n % 10 === 2 && n !== 12 ? "nd" : n % 10 === 3 && n !== 13 ? "rd" : "th"}`;

/* ---------- Password ---------- */

const passwordSchema = z
  .object({
    current_password: z.string().min(1, "Enter your current password."),
    new_password: z.string().min(8, "Use at least 8 characters."),
    confirm: z.string(),
  })
  .refine((v) => v.new_password === v.confirm, { path: ["confirm"], message: "Passwords don't match." });

function PasswordSection() {
  const { signOut } = useAuth();
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, formState, setError } = useForm<z.infer<typeof passwordSchema>>({ resolver: zodResolver(passwordSchema) });
  return (
    <Section title="Password" description="Changing your password signs you out everywhere.">
      <form noValidate className="space-y-4" onSubmit={handleSubmit(async ({ current_password, new_password }) => {
        setFormError(null);
        try {
          await api("/api/auth/change-password/", { method: "POST", body: { current_password, new_password } });
          await signOut();
          navigate("/?auth=signin", { replace: true });
        } catch (err) {
          if (err instanceof ApiError && err.fieldErrors.current_password) setError("current_password", { message: err.fieldErrors.current_password });
          else if (err instanceof ApiError && err.fieldErrors.new_password) setError("new_password", { message: err.fieldErrors.new_password });
          else setFormError(errorMessage(err));
        }
      })}>
        <FormError message={formError} />
        <PasswordField label="Current password" autoComplete="current-password" error={formState.errors.current_password?.message} {...register("current_password")} />
        <div className="grid gap-4 sm:grid-cols-2">
          <PasswordField label="New password" autoComplete="new-password" error={formState.errors.new_password?.message} {...register("new_password")} />
          <PasswordField label="Confirm new password" autoComplete="new-password" error={formState.errors.confirm?.message} {...register("confirm")} />
        </div>
        <Button type="submit" loading={formState.isSubmitting}>Change password</Button>
      </form>
    </Section>
  );
}

/* ---------- Identity ---------- */

type KycSummary = { kyc_status: string; id_type: string | null; id_number_masked: string | null; verified_at: string | null; has_collection_account: boolean };

function IdentitySection() {
  const kyc = useQuery({ queryKey: ["kyc"], queryFn: () => api<KycSummary>("/api/kyc/") });
  const status = kyc.data?.kyc_status;
  return (
    <Section title="Identity (KYC)">
      {kyc.isPending ? (
        <Skeleton className="h-16" />
      ) : kyc.isError ? (
        <div className="space-y-3">
          <p className="text-sm text-danger" role="alert">{errorMessage(kyc.error)}</p>
          <Button variant="secondary" size="sm" onClick={() => kyc.refetch()}>Try again</Button>
        </div>
      ) : (
        <div className="space-y-3 text-sm">
          <div className="flex items-center justify-between">
            <span className="text-muted">Status</span>
            <Badge tone={status === "verified" ? "success" : status === "failed" ? "danger" : "warning"}>
              {status === "verified" ? "Verified" : status === "failed" ? "Locked" : status === "pending" ? "In progress" : "Not started"}
            </Badge>
          </div>
          {kyc.data.id_number_masked && (
            <div className="flex justify-between"><span className="text-muted">{kyc.data.id_type?.toUpperCase()}</span><span className="font-mono">{kyc.data.id_number_masked}</span></div>
          )}
          {kyc.data.verified_at && <div className="flex justify-between"><span className="text-muted">Verified on</span><span>{formatDate(kyc.data.verified_at)}</span></div>}
          {status !== "verified" && status !== "failed" && <Link to="/kyc" className="inline-block font-medium text-primary hover:underline">Continue verification ›</Link>}
        </div>
      )}
    </Section>
  );
}

/* ---------- Collection account ---------- */

function AccountSection() {
  const { user, reloadUser } = useAuth();
  const queryClient = useQueryClient();
  const verified = user?.kyc_status === "verified";
  const account = useCollectionAccount(verified);
  const [idNumber, setIdNumber] = useState("");
  const retry = useMutation({
    mutationFn: () => api("/api/kyc/collection-account/", { method: "POST", body: { id_number: idNumber } }),
    onSuccess: async () => {
      setIdNumber("");
      await queryClient.invalidateQueries({ queryKey: keys.collectionAccount });
      await reloadUser();
    },
  });

  return (
    <Section title="Salary account" description="Your dedicated PaySplit collection account. Ask your employer to pay your salary here.">
      {!verified ? (
        <p className="text-sm text-muted">You'll get an account number after <Link to="/kyc" className="text-primary hover:underline">identity verification</Link>.</p>
      ) : account.isPending ? (
        <Skeleton className="h-28" />
      ) : account.isError && !(account.error instanceof ApiError && account.error.status === 404) ? (
        <div className="space-y-3">
          <p className="text-sm text-danger" role="alert">{errorMessage(account.error)}</p>
          <Button variant="secondary" size="sm" onClick={() => account.refetch()}>Try again</Button>
        </div>
      ) : account.data ? (
        <dl className="space-y-3 text-sm">
          {[["Bank", account.data.bank_name], ["Account number", account.data.account_number], ["Account name", account.data.account_name], ["Status", account.data.status]].map(([k, v]) => (
            <div key={k} className="flex justify-between gap-3"><dt className="text-muted">{k}</dt><dd className="text-right font-medium">{v || "—"}</dd></div>
          ))}
        </dl>
      ) : (
        <div className="space-y-3">
          <Notice tone="warning">Your account hasn't been opened yet. Re-enter your BVN/NIN to try again.</Notice>
          <FormError message={retry.error ? errorMessage(retry.error) : null} />
          <TextField label="BVN or NIN" inputMode="numeric" maxLength={11} value={idNumber} onChange={(e) => setIdNumber(e.target.value.replace(/\D/g, ""))} />
          <Button disabled={idNumber.length !== 11} loading={retry.isPending} onClick={() => retry.mutate()}>Open my account</Button>
        </div>
      )}
    </Section>
  );
}
