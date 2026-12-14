import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, errorMessage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { PageHeader } from "../../components/AppLayout";
import { Button, Card, cx, ErrorState, FormError, LoadingState, Modal, Notice, SelectField, TextField } from "../../components/ui";
import { SelfieCapture } from "./Camera";

type KycState = {
  kyc_status: "unverified" | "pending" | "verified" | "failed";
  step: "profile" | "identity" | "biometrics" | "done";
  status: "in_progress" | "verified" | "failed";
  date_of_birth: string | null;
  id_type: "bvn" | "nin" | null;
  id_number_masked: string | null;
  biometric_attempts: number;
  failure_reason: string | null;
  verified_at: string | null;
  has_collection_account: boolean;
  detail?: string;
  code?: string;
  collection_account_error?: string;
};

const MAX_ATTEMPTS = 5;
const TEST_MODE = (import.meta.env.VITE_TEST_MODE ?? "true") !== "false";
const STEPS = [
  { key: "profile", label: "Profile Basics" },
  { key: "identity", label: "Identity Verification" },
  { key: "biometrics", label: "Biometrics Liveness" },
] as const;

export default function Kyc() {
  const query = useQuery({ queryKey: ["kyc"], queryFn: () => api<KycState>("/api/kyc/") });
  // The raw BVN/NIN is needed again for the selfie match. It is kept in memory only, never stored.
  const [idNumber, setIdNumber] = useState("");
  const [viewStep, setViewStep] = useState<KycState["step"] | null>(null);

  if (query.isPending) return <LoadingState label="Loading your verification…" />;
  if (query.isError) return <ErrorState message={errorMessage(query.error)} onRetry={() => query.refetch()} />;

  const kyc = query.data;
  const step = viewStep ?? kyc.step;
  const stepIndex = STEPS.findIndex((s) => s.key === step);
  const serverIndex = STEPS.findIndex((s) => s.key === kyc.step);

  return (
    <>
      <PageHeader title="Complete KYC" crumb="Onboarding" />
      <Card className="grid gap-4 p-3 lg:grid-cols-[minmax(280px,380px)_1fr] lg:p-4">
        <aside className="rounded-[14px] bg-gradient-to-b from-primary-50 to-white px-6 py-10 text-center">
          <DocIllustration />
          <ol className="mt-8 space-y-5" aria-label="Verification steps">
            {STEPS.map((s, i) => {
              const done = kyc.status === "verified" || i < serverIndex;
              const current = i === stepIndex && kyc.status !== "verified";
              return (
                <li key={s.key} className="flex flex-col items-center gap-1.5" aria-current={current ? "step" : undefined}>
                  <StepIcon state={done ? "done" : current ? "current" : "todo"} />
                  <span className={cx("text-lg", current ? "font-medium text-primary" : done ? "text-ink" : "text-subtle")}>{s.label}</span>
                  <span className="sr-only">{done ? "(completed)" : current ? "(current step)" : "(not started)"}</span>
                </li>
              );
            })}
          </ol>
          <p className="mx-auto mt-10 max-w-[260px] text-sm text-ink">
            Your identity is checked by our verification partner. We keep only a masked copy of your ID number, never your selfie.
          </p>
        </aside>

        <section className="rounded-[14px] border border-line bg-page/60 p-2">
          <div className="flex h-11 items-center justify-between px-3">
            {stepIndex > 0 && kyc.status !== "verified" ? (
              <button type="button" onClick={() => setViewStep(STEPS[stepIndex - 1].key)} className="flex items-center gap-1 text-sm text-ink hover:text-primary">
                <span aria-hidden="true">‹</span> Previous
              </button>
            ) : (
              <span />
            )}
            {TEST_MODE && <span className="rounded-full bg-warning-bg px-2.5 py-0.5 text-xs font-medium text-warning">Test mode</span>}
          </div>
          <div className="rounded-[12px] bg-white px-5 py-10 sm:px-14">
            {kyc.status === "verified" ? (
              <Verified kyc={kyc} />
            ) : kyc.status === "failed" ? (
              <ErrorState message="We couldn't verify your identity after several attempts, so verification is locked for your safety. Please contact support." />
            ) : step === "profile" ? (
              <ProfileStep kyc={kyc} onDone={() => setViewStep(null)} />
            ) : step === "identity" ? (
              <IdentityStep kyc={kyc} onDone={(n) => { setIdNumber(n); setViewStep(null); }} onEditProfile={() => setViewStep("profile")} />
            ) : (
              <BiometricsStep kyc={kyc} idNumber={idNumber} setIdNumber={setIdNumber} />
            )}
          </div>
        </section>
      </Card>
    </>
  );
}

/* ---------- Step 1: profile ---------- */

const eighteenYearsAgo = () => {
  const d = new Date();
  d.setFullYear(d.getFullYear() - 18);
  return d.toISOString().slice(0, 10);
};

const profileSchema = z.object({
  first_name: z.string().trim().min(1, "Enter your first name as it appears on your ID."),
  last_name: z.string().trim().min(1, "Enter your last name as it appears on your ID."),
  date_of_birth: z
    .string()
    .min(1, "Enter your date of birth.")
    .refine((v) => v <= eighteenYearsAgo(), "You must be at least 18 to use PaySplit."),
  phone: z.string().trim().regex(/^\+?[0-9]{7,15}$/, "Enter a valid phone number, e.g. 08031234567."),
});
type ProfileValues = z.infer<typeof profileSchema>;

function useKycMutation<T>(path: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: T) => api<KycState>(path, { method: "POST", body }),
    onSuccess: (data) => queryClient.setQueryData(["kyc"], data),
  });
}

function ProfileStep({ kyc, onDone }: { kyc: KycState; onDone: () => void }) {
  const { user, reloadUser } = useAuth();
  const save = useKycMutation<ProfileValues>("/api/kyc/profile/");
  const { register, handleSubmit, formState, setError } = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: {
      first_name: user?.first_name ?? "",
      last_name: user?.last_name ?? "",
      phone: user?.phone ?? "",
      date_of_birth: kyc.date_of_birth ?? "",
    },
  });

  const submit = handleSubmit(async (values) => {
    try {
      await save.mutateAsync(values);
      await reloadUser();
      onDone();
    } catch (err) {
      if (err instanceof ApiError) for (const [f, m] of Object.entries(err.fieldErrors)) setError(f as keyof ProfileValues, { message: m });
    }
  });

  return (
    <form onSubmit={submit} noValidate className="space-y-5">
      <StepTitle title="Profile Basics" subtitle="Your legal name and date of birth must match your BVN or NIN record." />
      <FormError message={save.error && !(save.error instanceof ApiError && Object.keys(save.error.fieldErrors).length) ? errorMessage(save.error) : null} />
      <SelectField label="Country" disabled defaultValue="NG" hint="PaySplit is available in Nigeria only for now.">
        <option value="NG">Nigeria</option>
      </SelectField>
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="First name" autoComplete="given-name" error={formState.errors.first_name?.message} {...register("first_name")} />
        <TextField label="Last name" autoComplete="family-name" error={formState.errors.last_name?.message} {...register("last_name")} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="Date of birth" type="date" max={eighteenYearsAgo()} autoComplete="bday" error={formState.errors.date_of_birth?.message} {...register("date_of_birth")} />
        <TextField label="Mobile phone number" type="tel" autoComplete="tel" placeholder="08031234567" error={formState.errors.phone?.message} {...register("phone")} />
      </div>
      {TEST_MODE && (
        <Notice>
          Test mode: the sandbox checks your name and date of birth against fixed test people. Use{" "}
          <strong>John Adamu, born 1 May 2000</strong> with BVN 22222222222, or{" "}
          <strong>John Musa, born 1 January 1982</strong> with NIN 70123456789.
        </Notice>
      )}
      <Button type="submit" size="lg" className="w-full" loading={formState.isSubmitting}>
        Continue
      </Button>
    </form>
  );
}

/* ---------- Step 2: BVN / NIN ---------- */

function IdentityStep({ kyc, onDone, onEditProfile }: { kyc: KycState; onDone: (idNumber: string) => void; onEditProfile: () => void }) {
  const [idType, setIdType] = useState<"bvn" | "nin">(kyc.id_type ?? "bvn");
  const [number, setNumber] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const verify = useKycMutation<{ id_type: string; id_number: string }>("/api/kyc/identity/");
  const label = idType === "bvn" ? "Bank Verification Number (BVN)" : "National Identification Number (NIN)";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!/^\d{11}$/.test(number)) {
      setFieldError(`Enter your 11-digit ${idType.toUpperCase()}.`);
      return;
    }
    setFieldError(null);
    try {
      await verify.mutateAsync({ id_type: idType, id_number: number });
      onDone(number);
    } catch {
      /* shown below */
    }
  };

  return (
    <form onSubmit={submit} noValidate className="space-y-5">
      <StepTitle title="Select Verification Region" subtitle="Provide the government identification that matches your profile." />
      <div className="grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Identity region">
        <RegionCard title="Nigeria Identity" body="BVN + NIN" selected />
        <RegionCard title="International ID" body="Passport / Driver's License (coming soon)" disabled />
      </div>
      <div>
        <p className="mb-2 text-sm font-medium">Select identity verification method *</p>
        <div className="inline-flex rounded-[10px] bg-page p-1" role="radiogroup" aria-label="Verification method">
          {(["bvn", "nin"] as const).map((t) => (
            <button
              key={t}
              type="button"
              role="radio"
              aria-checked={idType === t}
              onClick={() => setIdType(t)}
              className={cx("rounded-[8px] px-3 py-1.5 text-sm", idType === t ? "bg-white font-medium shadow-sm" : "text-muted")}
            >
              {t === "bvn" ? "Bank Verification Number (BVN)" : "National ID (NIN)"}
            </button>
          ))}
        </div>
      </div>
      <TextField
        label={label}
        inputMode="numeric"
        autoComplete="off"
        maxLength={11}
        placeholder={TEST_MODE ? (idType === "bvn" ? "Sandbox BVN: 22222222222" : "Sandbox NIN: 70123456789") : "11 digits"}
        value={number}
        onChange={(e) => setNumber(e.target.value.replace(/\D/g, ""))}
        error={fieldError ?? undefined}
        hint={
          idType === "bvn"
            ? "Dial *565*0# on your registered mobile number to check your BVN. It is sent securely to our verification partner and never shown in full again."
            : "Your NIN is on your NIN slip or the NIMC app. It is sent securely to our verification partner and never shown in full again."
        }
      />
      <FormError message={verify.error ? errorMessage(verify.error) : null} />
      {verify.error instanceof ApiError && (verify.error.code === "name_mismatch" || verify.error.code === "dob_mismatch") && (
        <Button variant="secondary" className="w-full" onClick={onEditProfile}>Edit profile basics</Button>
      )}
      {TEST_MODE && (
        <Notice>
          Sandbox test identity: {idType === "bvn" ? <>BVN 22222222222 belongs to <strong>John Adamu, born 1 May 2000</strong></> : <>NIN 70123456789 belongs to <strong>John Musa, born 1 January 1982</strong></>}. Your profile basics must match.
        </Notice>
      )}
      <Button type="submit" size="lg" className="w-full" loading={verify.isPending}>
        Verify {idType.toUpperCase()}
      </Button>
    </form>
  );
}

function RegionCard({ title, body, selected, disabled }: { title: string; body: string; selected?: boolean; disabled?: boolean }) {
  return (
    <div
      role="radio"
      aria-checked={!!selected}
      aria-disabled={disabled || undefined}
      className={cx("flex items-start justify-between rounded-[12px] border p-3.5", selected ? "border-ink" : "border-line", disabled && "opacity-60")}
    >
      <div>
        <p className="text-sm font-medium">{title}</p>
        <p className="text-xs text-muted">{body}</p>
      </div>
      <span className={cx("mt-0.5 h-5 w-5 rounded-full border-2", selected ? "border-ink bg-[radial-gradient(circle,#171918_40%,transparent_45%)]" : "border-line")} aria-hidden="true" />
    </div>
  );
}

/* ---------- Step 3: selfie + liveness ---------- */

function BiometricsStep({ kyc, idNumber, setIdNumber }: { kyc: KycState; idNumber: string; setIdNumber: (v: string) => void }) {
  const { reloadUser } = useAuth();
  const queryClient = useQueryClient();
  const [selfie, setSelfie] = useState<string | null>(null);
  const [approved, setApproved] = useState<KycState | null>(null);
  const [numberError, setNumberError] = useState<string | null>(null);
  const submit = useKycMutation<{ id_number: string; selfie_image: string }>("/api/kyc/biometrics/");
  const navigate = useNavigate();
  const attemptsLeft = MAX_ATTEMPTS - kyc.biometric_attempts;

  const send = async () => {
    if (!/^\d{11}$/.test(idNumber)) {
      setNumberError(`Re-enter your 11-digit ${kyc.id_type?.toUpperCase() ?? "ID"} number.`);
      return;
    }
    setNumberError(null);
    if (!selfie) return;
    try {
      const result = await submit.mutateAsync({ id_number: idNumber, selfie_image: selfie });
      setIdNumber("");
      setApproved(result);
      await reloadUser();
      void queryClient.invalidateQueries();
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) {
        setSelfie(null); // ask for a fresh photo
        void queryClient.invalidateQueries({ queryKey: ["kyc"] });
      }
    }
  };

  return (
    <div className="space-y-5">
      <StepTitle title="Biometric Liveness Verification" subtitle="Make sure you're in good lighting and look directly into the camera." />
      {!idNumber && (
        <TextField
          label={`Your ${kyc.id_type?.toUpperCase() ?? "ID"} number (${kyc.id_number_masked ?? ""})`}
          hint="For your security we don't keep your full number, so please enter it again to match your selfie."
          inputMode="numeric"
          maxLength={11}
          onChange={(e) => setIdNumber(e.target.value.replace(/\D/g, ""))}
          error={numberError ?? undefined}
        />
      )}
      <SelfieCapture value={selfie} onChange={setSelfie} disabled={submit.isPending} />
      <FormError message={submit.error ? errorMessage(submit.error) : null} />
      {attemptsLeft < MAX_ATTEMPTS && (
        <p className="text-center text-sm text-muted">
          {attemptsLeft} attempt{attemptsLeft === 1 ? "" : "s"} left
        </p>
      )}
      <Button size="lg" className="w-full" onClick={send} disabled={!selfie} loading={submit.isPending}>
        {submit.isPending ? "Checking your selfie…" : "Submit selfie"}
      </Button>

      <Modal open={!!approved} onClose={() => navigate("/dashboard?setup=1")} title="Identity approved" hideTitle size="sm">
        <div className="flex flex-col items-center pt-2 text-center">
          <div className="grid h-24 w-24 place-items-center rounded-full bg-gradient-to-b from-[#0b1a26] to-primary text-white" aria-hidden="true">
            <svg viewBox="0 0 24 24" className="h-11 w-11" fill="none" stroke="currentColor" strokeWidth="3"><path d="m5 12.5 4.5 4.5L19 7.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </div>
          <p className="mt-5 text-xl font-semibold">Identity Approved</p>
          <p className="mt-1 text-sm text-muted">Your {approved?.id_type?.toUpperCase()} and liveness check have been confirmed by our verification partner.</p>
          {approved?.collection_account_error && (
            <div className="mt-4 w-full">
              <Notice tone="warning">Your collection account is still being set up. You can retry from Settings in a moment.</Notice>
            </div>
          )}
          <Button size="lg" className="mt-6 w-full" onClick={() => navigate("/dashboard?setup=1")}>
            Continue to Setup Checklist
          </Button>
        </div>
      </Modal>
    </div>
  );
}

/* ---------- Already verified ---------- */

function Verified({ kyc }: { kyc: KycState }) {
  const navigate = useNavigate();
  return (
    <div className="py-6 text-center">
      <div className="mx-auto grid h-16 w-16 place-items-center rounded-full bg-success-bg text-success" aria-hidden="true">
        <svg viewBox="0 0 24 24" className="h-8 w-8" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="m5 12.5 4.5 4.5L19 7.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </div>
      <h2 className="mt-4 text-xl font-semibold">You're verified</h2>
      <p className="mt-1 text-sm text-muted">
        Verified with {kyc.id_type?.toUpperCase()} {kyc.id_number_masked}
        {kyc.verified_at && ` on ${new Date(kyc.verified_at).toLocaleDateString("en-NG", { dateStyle: "medium" })}`}.
      </p>
      <Button className="mt-6" onClick={() => navigate("/dashboard")}>
        Go to dashboard
      </Button>
    </div>
  );
}

/* ---------- Bits ---------- */

function StepTitle({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div className="mb-2">
      <h2 className="text-2xl font-semibold">{title}</h2>
      <p className="mt-1 text-muted">{subtitle}</p>
    </div>
  );
}

function StepIcon({ state }: { state: "done" | "current" | "todo" }) {
  if (state === "done")
    return (
      <span className="grid h-6 w-6 place-items-center rounded-full bg-ink text-white" aria-hidden="true">
        <svg viewBox="0 0 20 20" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="3"><path d="m5 10.5 3 3 7-7" strokeLinecap="round" /></svg>
      </span>
    );
  return (
    <span className={cx("grid h-6 w-6 place-items-center rounded-full border-2", state === "current" ? "border-primary bg-primary text-white" : "border-subtle text-subtle")} aria-hidden="true">
      <svg viewBox="0 0 20 20" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="3"><path d="m5 10.5 3 3 7-7" strokeLinecap="round" /></svg>
    </span>
  );
}

function DocIllustration() {
  return (
    <svg viewBox="0 0 80 90" className="mx-auto h-24 w-24" aria-hidden="true">
      <rect x="14" y="6" width="54" height="72" rx="6" fill="#e6edf3" />
      <rect x="8" y="12" width="54" height="72" rx="6" fill="#fff" stroke="#d5dde5" />
      <circle cx="35" cy="34" r="7" fill="#8a96a3" />
      <path d="M23 52c2-7 22-7 24 0z" fill="#8a96a3" />
      <rect x="20" y="60" width="30" height="3" rx="1.5" fill="#8a96a3" />
      <rect x="20" y="67" width="30" height="3" rx="1.5" fill="#b4bec8" />
    </svg>
  );
}
