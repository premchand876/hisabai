import { Navigate, Route, Routes } from "react-router-dom";
import { lazy, Suspense, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import Landing from "./pages/Landing";
import AppShell from "./pages/AppShell";
const DashboardPage = lazy(() =>
  import("./pages/Dashboard").then((m) => ({ default: m.DashboardPage })));
import { CustomerDetailPage, CustomersPage, ExpensesPage, InvoiceCreatePage, InvoiceDetailPage, InvoicesPage, PaymentCreatePage, PaymentsPage } from "./pages/Finance";
import { DocumentDetailPage, DocumentsPage } from "./pages/Documents";
import { AgentPage } from "./pages/Agent";
import { ApprovalsPage, RemindersPage } from "./pages/Approvals";
import { ReportsPage } from "./pages/Reports";
import { SettingsPage } from "./pages/Settings";
import { ForgotPasswordPage, LoginPage, RegisterPage, ResetPasswordPage, VerifyEmailPage } from "./pages/Auth";
import { CreateBusinessPage, SelectWorkspacePage } from "./pages/Workspace";
import { useAuth } from "./lib/auth";

function RequireAuth({ children, workspace = false }: { children: ReactNode; workspace?: boolean }) {
  const { status, memberships, activeBusinessId } = useAuth();
  if (status === "loading") return (
    <div className="grid min-h-screen place-items-center bg-ivory">
      <Loader2 className="animate-spin text-secondary" size={36} />
    </div>
  );
  if (status === "anonymous") return <Navigate to="/login" replace />;
  if (workspace && !activeBusinessId) {
    if (memberships.length === 0) return <Navigate to="/onboarding/create-business" replace />;
    return <Navigate to="/select-workspace" replace />;
  }
  return <>{children}</>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/verify-email" element={<VerifyEmailPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/onboarding/create-business" element={<RequireAuth><CreateBusinessPage /></RequireAuth>} />
      <Route path="/select-workspace" element={<RequireAuth><SelectWorkspacePage /></RequireAuth>} />
      <Route path="/app" element={<RequireAuth workspace><AppShell /></RequireAuth>}>
        <Route index element={<Suspense fallback={null}><DashboardPage /></Suspense>} />
        <Route path="cash-flow" element={<Suspense fallback={null}><DashboardPage /></Suspense>} />
        <Route path="customers" element={<CustomersPage />} />
        <Route path="customers/:id" element={<CustomerDetailPage />} />
        <Route path="invoices" element={<InvoicesPage />} />
        <Route path="invoices/new" element={<InvoiceCreatePage />} />
        <Route path="invoices/:id" element={<InvoiceDetailPage />} />
        <Route path="payments" element={<PaymentsPage />} />
        <Route path="payments/new" element={<PaymentCreatePage />} />
        <Route path="expenses" element={<ExpensesPage />} />
        <Route path="documents" element={<DocumentsPage />} />
        <Route path="documents/:id" element={<DocumentDetailPage />} />
        <Route path="ai-assistant" element={<AgentPage />} />
        <Route path="approvals" element={<ApprovalsPage />} />
        <Route path="reminders" element={<RemindersPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
