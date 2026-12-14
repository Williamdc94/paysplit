import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout, RequireAuth } from "./components/AppLayout";
import { LoadingState } from "./components/ui";
import { NotificationsBell } from "./components/NotificationsBell";
import Landing from "./pages/Landing";

const Dashboard = lazy(() => import("./pages/dashboard/Dashboard"));
const Kyc = lazy(() => import("./pages/kyc/Kyc"));
const Destinations = lazy(() => import("./pages/destinations/Destinations"));
const Rules = lazy(() => import("./pages/rules/Rules"));
const Transactions = lazy(() => import("./pages/transactions/Transactions"));
const Receipt = lazy(() => import("./pages/transactions/Receipt"));
const Settings = lazy(() => import("./pages/settings/Settings"));
const Notifications = lazy(() => import("./pages/notifications/Notifications"));
const Analytics = lazy(() => import("./pages/analytics/Analytics"));

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<LoadingState />}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route
            element={
              <RequireAuth>
                <AppLayout notifications={<NotificationsBell />} />
              </RequireAuth>
            }
          >
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/kyc" element={<Kyc />} />
            <Route path="/destinations" element={<Destinations />} />
            <Route path="/destinations/wallets/new" element={<Destinations />} />
            <Route path="/rules" element={<Rules />} />
            <Route path="/transactions" element={<Transactions />} />
            <Route path="/transactions/:id" element={<Receipt />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/notifications" element={<Notifications />} />
            <Route path="/analytics" element={<Analytics />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
