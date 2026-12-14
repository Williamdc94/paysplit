import { Navigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { Button, Logo, LoadingState } from "../components/ui";
import { AuthModals, useAuthModal } from "./auth/AuthModals";

const SPLIT = [
  { name: "Emergency wallet", rule: "10%", amount: "₦60,000", color: "bg-primary" },
  { name: "Mum (GTBank)", rule: "₦100,000", amount: "₦100,000", color: "bg-cyan-300" },
  { name: "Brother (Access)", rule: "₦50,000", amount: "₦50,000", color: "bg-white" },
  { name: "House savings", rule: "₦200,000", amount: "₦200,000", color: "bg-sky-700" },
];

export default function Landing() {
  const { status } = useAuth();
  const { open } = useAuthModal();

  if (status === "loading") return <LoadingState label="Opening PaySplit…" />;
  if (status === "authenticated") return <Navigate to="/dashboard" replace />;

  return (
    <div className="min-h-screen bg-[radial-gradient(ellipse_at_70%_60%,#0d3a5c_0%,#05121d_45%,#020507_100%)] text-white">
      <header className="mx-auto flex max-w-[1240px] items-center justify-between px-5 py-6 sm:px-8">
        <Logo light />
        <nav aria-label="Account" className="flex items-center gap-2">
          <Button variant="dark" onClick={() => open("signin")}>
            Sign in
          </Button>
          <Button onClick={() => open("signup")}>Get started</Button>
        </nav>
      </header>

      <main className="mx-auto grid max-w-[1240px] items-center gap-14 px-5 pt-10 pb-20 sm:px-8 lg:grid-cols-[1.1fr_1fr] lg:pt-20">
        <section>
          <h1 className="text-[40px] leading-[1.1] font-semibold tracking-tight sm:text-[56px]">
            We automate salary partitions that ignite financial clarity.
          </h1>
          <p className="mt-6 max-w-xl text-lg text-white/70">
            Set your rules once. Every payday, PaySplit moves your salary into savings wallets and pays the people you
            support: on time, to the kobo, and never twice.
          </p>
          <div className="mt-9 flex flex-wrap gap-3">
            <Button size="lg" onClick={() => open("signup")}>
              Create a free account
            </Button>
            <Button size="lg" variant="dark" onClick={() => open("signin")}>
              I already have an account
            </Button>
          </div>
          <ul className="mt-10 grid max-w-xl gap-3 text-sm text-white/70 sm:grid-cols-3">
            <li>✓ Verified with BVN or NIN</li>
            <li>✓ Bank-grade audit trail</li>
            <li>✓ Pause or edit rules anytime</li>
          </ul>
        </section>

        <section aria-label="Example split" className="rounded-[24px] border border-white/10 bg-white/[0.04] p-6 backdrop-blur sm:p-8">
          <p className="text-sm text-white/60">Salary received</p>
          <p className="mt-1 text-4xl font-semibold">₦600,000</p>
          <div className="mt-6 flex h-3 overflow-hidden rounded-full bg-white/10" aria-hidden="true">
            <span className="w-[10%] bg-primary" />
            <span className="w-[16.7%] bg-cyan-300" />
            <span className="w-[8.3%] bg-white" />
            <span className="w-[33.3%] bg-sky-700" />
          </div>
          <ul className="mt-6 divide-y divide-white/10">
            {SPLIT.map((row) => (
              <li key={row.name} className="flex items-center justify-between py-3 text-sm">
                <span className="flex items-center gap-2.5">
                  <span className={`h-2.5 w-2.5 rounded-full ${row.color}`} aria-hidden="true" />
                  {row.name}
                  <span className="text-white/50">· {row.rule}</span>
                </span>
                <span className="font-medium">{row.amount}</span>
              </li>
            ))}
          </ul>
          <div className="mt-4 flex items-center justify-between rounded-xl bg-white/[0.06] px-4 py-3 text-sm">
            <span className="text-white/70">Left in your salary account</span>
            <span className="font-semibold text-emerald-300">₦190,000</span>
          </div>
        </section>
      </main>
      <AuthModals />
    </div>
  );
}
