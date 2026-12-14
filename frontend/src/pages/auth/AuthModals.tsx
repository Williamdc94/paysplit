import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, errorMessage } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { Button, FormError, LogoMark, Modal, Notice, PasswordField, TextField } from "../../components/ui";

export type AuthView = "signin" | "signup" | "verify";

/** The auth popups live in the URL (?auth=signin), so links and the back button work. */
export function useAuthModal() {
  const [params, setParams] = useSearchParams();
  const view = params.get("auth") as AuthView | null;
  const email = params.get("email") ?? "";
  const open = (next: AuthView, nextEmail?: string) =>
    setParams((p) => {
      p.set("auth", next);
      if (nextEmail) p.set("email", nextEmail);
      else if (next !== "verify") p.delete("email");
      return p;
    });
  const close = () =>
    setParams((p) => {
      p.delete("auth");
      p.delete("email");
      return p;
    });
  return { view, email, open, close };
}

export function AuthModals() {
  const { view, email, open, close } = useAuthModal();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/dashboard";
  const done = () => navigate(from, { replace: true });

  return (
    <>
      <Modal open={view === "signin"} onClose={close} title="Welcome back!" hideTitle size="md">
        <Header title="Welcome back!" subtitle="Please enter your details to sign in to your account." />
        <SignInForm onDone={done} onNeedsVerification={(e) => open("verify", e)} onSwitch={() => open("signup")} />
      </Modal>
      <Modal open={view === "signup"} onClose={close} title="Create an account" hideTitle size="md">
        <Header title="Create an account" subtitle="Enter your details to create your PaySplit account." />
        <SignUpForm onCreated={(e) => open("verify", e)} onSwitch={() => open("signin")} />
      </Modal>
      <Modal open={view === "verify"} onClose={close} title="Please check your email" hideTitle size="md">
        <Header
          title="Please check your email"
          subtitle={
            <>
              We've sent a 6-digit code to <span className="font-medium text-ink">{email || "your email"}</span>
            </>
          }
        />
        <VerifyForm email={email} onDone={done} />
      </Modal>
    </>
  );
}

function Header({ title, subtitle }: { title: string; subtitle: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-col items-center text-center">
      <LogoMark className="mb-3 h-10 w-10" tone="ink" />
      <p className="text-2xl font-semibold" aria-hidden="true">
        {title}
      </p>
      <p className="mt-1 text-sm text-muted">{subtitle}</p>
    </div>
  );
}

/* ---------- Sign in ---------- */

const signInSchema = z.object({
  email: z.email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});

function SignInForm({
  onDone,
  onNeedsVerification,
  onSwitch,
}: {
  onDone: () => void;
  onNeedsVerification: (email: string) => void;
  onSwitch: () => void;
}) {
  const { signIn, resendCode } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof signInSchema>>({
    resolver: zodResolver(signInSchema),
  });

  const submit = handleSubmit(async ({ email, password }) => {
    setFormError(null);
    try {
      await signIn(email, password);
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.code === "email_not_verified") {
        await resendCode(email).catch(() => undefined);
        onNeedsVerification(email);
        return;
      }
      setFormError(
        err instanceof ApiError && err.status === 401 ? "That email and password don't match an account." : errorMessage(err),
      );
    }
  });

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <FormError message={formError} />
      <TextField label="Email" type="email" autoComplete="email" placeholder="Enter your email" error={formState.errors.email?.message} {...register("email")} />
      <PasswordField label="Password" autoComplete="current-password" placeholder="Enter your password" error={formState.errors.password?.message} {...register("password")} />
      <Button type="submit" size="lg" className="mt-2 w-full" loading={formState.isSubmitting}>
        Sign in
      </Button>
      <p className="text-center text-sm text-muted">
        Don't have an account?{" "}
        <button type="button" onClick={onSwitch} className="font-medium text-primary underline underline-offset-2">
          Create one
        </button>
      </p>
    </form>
  );
}

/* ---------- Sign up ---------- */

const signUpSchema = z.object({
  first_name: z.string().trim().min(1, "Enter your first name.").max(150),
  last_name: z.string().trim().min(1, "Enter your last name.").max(150),
  email: z.email("Enter a valid email address."),
  phone: z
    .string()
    .trim()
    .regex(/^\+?[0-9]{7,15}$/, "Enter a valid phone number, e.g. 08031234567."),
  password: z.string().min(8, "Use at least 8 characters."),
});
type SignUpValues = z.infer<typeof signUpSchema>;

function SignUpForm({ onCreated, onSwitch }: { onCreated: (email: string) => void; onSwitch: () => void }) {
  const { signUp } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const { register, handleSubmit, formState, setError } = useForm<SignUpValues>({ resolver: zodResolver(signUpSchema) });

  const submit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      const res = await signUp(values);
      onCreated(res.email);
    } catch (err) {
      if (err instanceof ApiError && Object.keys(err.fieldErrors).length) {
        let mapped = false;
        for (const [field, message] of Object.entries(err.fieldErrors)) {
          if (field in signUpSchema.shape) {
            setError(field as keyof SignUpValues, { message });
            mapped = true;
          }
        }
        if (!mapped) setFormError(err.message);
      } else setFormError(errorMessage(err));
    }
  });

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <FormError message={formError} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField label="First name" autoComplete="given-name" placeholder="Enter first name" error={formState.errors.first_name?.message} {...register("first_name")} />
        <TextField label="Last name" autoComplete="family-name" placeholder="Enter last name" error={formState.errors.last_name?.message} {...register("last_name")} />
      </div>
      <TextField label="Email" type="email" autoComplete="email" placeholder="Enter your email" error={formState.errors.email?.message} {...register("email")} />
      <TextField label="Phone number" type="tel" autoComplete="tel" placeholder="08031234567" error={formState.errors.phone?.message} {...register("phone")} />
      <PasswordField label="Password" autoComplete="new-password" placeholder="At least 8 characters" hint="Use 8+ characters. Avoid common passwords." error={formState.errors.password?.message} {...register("password")} />
      <Button type="submit" size="lg" className="mt-2 w-full" loading={formState.isSubmitting}>
        Create account
      </Button>
      <p className="text-center text-sm text-muted">
        Already have an account?{" "}
        <button type="button" onClick={onSwitch} className="font-medium text-primary underline underline-offset-2">
          Sign in
        </button>
      </p>
    </form>
  );
}

/* ---------- Verify email (OTP) ---------- */

const RESEND_SECONDS = 60;

function VerifyForm({ email, onDone }: { email: string; onDone: () => void }) {
  const { verifyEmail, resendCode } = useAuth();
  const [digits, setDigits] = useState<string[]>(Array(6).fill(""));
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [cooldown, setCooldown] = useState(RESEND_SECONDS);
  const inputs = useRef<(HTMLInputElement | null)[]>([]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [cooldown]);

  const code = digits.join("");

  const setAt = (index: number, value: string) => {
    const clean = value.replace(/\D/g, "");
    if (clean.length > 1) {
      // pasted or autofilled the whole code
      const next = clean.slice(0, 6).split("");
      setDigits([...next, ...Array(6 - next.length).fill("")]);
      inputs.current[Math.min(next.length, 5)]?.focus();
      return;
    }
    setDigits((d) => d.map((v, i) => (i === index ? clean : v)));
    if (clean && index < 5) inputs.current[index + 1]?.focus();
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (code.length !== 6) {
      setError("Enter the 6-digit code.");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      await verifyEmail(email, code);
      onDone();
    } catch (err) {
      setError(errorMessage(err));
      setSubmitting(false);
    }
  };

  const resend = async () => {
    setError(null);
    try {
      await resendCode(email);
      setInfo("A new code is on its way. It can take a minute to arrive.");
      setCooldown(RESEND_SECONDS);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  if (!email) return <FormError message="Missing email address. Please sign up or sign in again." />;

  return (
    <form onSubmit={submit} noValidate className="space-y-5">
      <fieldset>
        <legend className="sr-only">6-digit verification code</legend>
        <div className="flex justify-center gap-2 sm:gap-3">
          {digits.map((digit, i) => (
            <input
              key={i}
              ref={(el) => {
                inputs.current[i] = el;
              }}
              value={digit}
              onChange={(e) => setAt(i, e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Backspace" && !digit && i > 0) inputs.current[i - 1]?.focus();
                if (e.key === "ArrowLeft" && i > 0) inputs.current[i - 1]?.focus();
                if (e.key === "ArrowRight" && i < 5) inputs.current[i + 1]?.focus();
              }}
              inputMode="numeric"
              autoComplete={i === 0 ? "one-time-code" : "off"}
              maxLength={i === 0 ? 6 : 1}
              aria-label={`Digit ${i + 1}`}
              aria-invalid={error ? true : undefined}
              className="h-14 w-12 rounded-[12px] border border-line text-center text-2xl text-ink focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none sm:w-14"
            />
          ))}
        </div>
      </fieldset>
      <FormError message={error} />
      {info && <Notice tone="success">{info}</Notice>}
      <p className="text-center text-sm text-muted">
        Didn't get a code?{" "}
        {cooldown > 0 ? (
          <span>Resend in {cooldown}s</span>
        ) : (
          <button type="button" onClick={resend} className="font-medium text-ink underline underline-offset-2">
            Click to resend
          </button>
        )}
      </p>
      <Button type="submit" size="lg" className="w-full" loading={submitting}>
        Verify email
      </Button>
    </form>
  );
}
