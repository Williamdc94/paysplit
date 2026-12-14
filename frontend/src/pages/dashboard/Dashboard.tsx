import { useAuth } from "../../lib/auth";
import { PageHeader } from "../../components/AppLayout";
import { Card } from "../../components/ui";

/** Placeholder until the dashboard step: proves sign-in works end to end. */
export default function Dashboard() {
  const { user } = useAuth();
  return (
    <>
      <PageHeader title={`Welcome, ${user?.first_name ?? ""}`} />
      <Card className="p-6">
        <p className="text-sm text-muted">
          You're signed in as <span className="font-medium text-ink">{user?.email}</span>. KYC status:{" "}
          <span className="font-medium text-ink">{user?.kyc_status}</span>.
        </p>
      </Card>
    </>
  );
}
