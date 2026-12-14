import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout, RequireAuth } from "./components/AppLayout";
import { LoadingState } from "./components/ui";
import Landing from "./pages/Landing";

const Dashboard = lazy(() => import("./pages/dashboard/Dashboard"));
const Kyc = lazy(() => import("./pages/kyc/Kyc"));
const Destinations = lazy(() => import("./pages/destinations/Destinations"));
const Rules = lazy(() => import("./pages/rules/Rules"));

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<LoadingState />}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route
            element={
              <RequireAuth>
                <AppLayout />
              </RequireAuth>
            }
          >
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/kyc" element={<Kyc />} />
            <Route path="/destinations" element={<Destinations />} />
            <Route path="/destinations/wallets/new" element={<Destinations />} />
            <Route path="/rules" element={<Rules />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
