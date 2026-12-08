import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { ErrorBoundary } from "@/components/layout/ErrorBoundary";
import { AnamnesisPage } from "@/features/anamnesis/AnamnesisPage";
import { PublicAnamnesisPage } from "@/features/anamnesis/PublicAnamnesisPage";
import { AppointmentsPage } from "@/features/appointments/AppointmentsPage";
import { AuditLogsPage } from "@/features/audit/AuditLogsPage";
import { AcceptInvitationPage } from "@/features/auth/AcceptInvitationPage";
import { AccountSecurityPage } from "@/features/auth/AccountSecurityPage";
import { AuthProvider, useAuth } from "@/features/auth/AuthContext";
import { ForgotPasswordPage } from "@/features/auth/ForgotPasswordPage";
import { LoginPage } from "@/features/auth/LoginPage";
import { OnboardingPage } from "@/features/auth/OnboardingPage";
import { ResetPasswordPage } from "@/features/auth/ResetPasswordPage";
import { ClientsPage } from "@/features/clients/ClientsPage";
import { CommissionsPage } from "@/features/finance/CommissionsPage";
import { FinanceCashflowPage } from "@/features/finance/FinanceCashflowPage";
import { MarketingCampaignQueuePage } from "@/features/marketing/MarketingCampaignQueuePage";
import { MarketingCampaignsPage } from "@/features/marketing/MarketingCampaignsPage";
import { DownsizePage } from "@/features/piercing/DownsizePage";
import { PiercingInventoryPage } from "@/features/piercing/PiercingInventoryPage";
import { PiercingServicesPage } from "@/features/piercing/PiercingServicesPage";
import { PosPage } from "@/features/pos/PosPage";
import { OverviewPage } from "@/features/studio/OverviewPage";
import { StudioSettingsPage } from "@/features/studio/StudioSettingsPage";
import { SuperAdminPage } from "@/features/studio/SuperAdminPage";
import { TeamPage } from "@/features/studio/TeamPage";
import { ThemeProvider } from "@/features/theme/ThemeContext";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { isBootstrapping, isAuthenticated } = useAuth();
  if (isBootstrapping) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground">
        Carregando sessão segura...
      </div>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}

function OwnerRoute({ children }: { children: React.ReactNode }) {
  const { currentStudio } = useAuth();
  if (currentStudio?.role !== "OWNER") {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

function StaffOperationalRoute({ children }: { children: React.ReactNode }) {
  const { currentStudio } = useAuth();
  if (
    currentStudio?.role !== "OWNER" &&
    currentStudio?.role !== "RECEPTION"
  ) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

function ModuleRoute({
  moduleName,
  children,
}: {
  moduleName: string;
  children: React.ReactNode;
}) {
  const { currentStudio } = useAuth();
  if (!currentStudio?.enabled_modules?.includes(moduleName)) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

function SuperAdminRoute({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  if (!user?.is_superadmin) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}

export function App() {
  return (
    <ErrorBoundary>
      <ThemeProvider>
        <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              {/* Rotas Públicas */}
              <Route path="/login" element={<LoginPage />} />
              <Route path="/onboarding" element={<OnboardingPage />} />
              <Route path="/esqueci-senha" element={<ForgotPasswordPage />} />
              <Route path="/redefinir-senha" element={<ResetPasswordPage />} />
              <Route path="/aceitar-convite" element={<AcceptInvitationPage />} />
              <Route path="/anamnese/:token" element={<PublicAnamnesisPage />} />

            {/* Rotas Operacionais Protegidas */}
            <Route
              element={
                <ProtectedRoute>
                  <AppShell />
                </ProtectedRoute>
              }
            >
              <Route path="/" element={<OverviewPage />} />
              <Route path="/appointments" element={<AppointmentsPage />} />
              <Route
                path="/pos"
                element={
                  <StaffOperationalRoute>
                    <PosPage />
                  </StaffOperationalRoute>
                }
              />
              <Route
                path="/finance/cashflow"
                element={
                  <StaffOperationalRoute>
                    <FinanceCashflowPage />
                  </StaffOperationalRoute>
                }
              />
              <Route
                path="/finance/commissions"
                element={<CommissionsPage />}
              />
              <Route path="/clients" element={<ClientsPage />} />
              <Route
                path="/marketing/campaigns"
                element={
                  <ModuleRoute moduleName="whatsapp_marketing">
                    <StaffOperationalRoute>
                      <MarketingCampaignsPage />
                    </StaffOperationalRoute>
                  </ModuleRoute>
                }
              />
              <Route
                path="/marketing/campaigns/:campaignId"
                element={
                  <ModuleRoute moduleName="whatsapp_marketing">
                    <StaffOperationalRoute>
                      <MarketingCampaignQueuePage />
                    </StaffOperationalRoute>
                  </ModuleRoute>
                }
              />
              <Route path="/anamnesis" element={<AnamnesisPage />} />
              <Route
                path="/piercing/downsize"
                element={
                  <ModuleRoute moduleName="piercing">
                    <DownsizePage />
                  </ModuleRoute>
                }
              />
              <Route
                path="/piercing/services"
                element={
                  <ModuleRoute moduleName="piercing">
                    <PiercingServicesPage />
                  </ModuleRoute>
                }
              />
              <Route
                path="/piercing/inventory"
                element={
                  <ModuleRoute moduleName="piercing">
                    <PiercingInventoryPage />
                  </ModuleRoute>
                }
              />
              <Route path="/team" element={<TeamPage />} />
              <Route path="/account" element={<AccountSecurityPage />} />
              <Route
                path="/audit-logs"
                element={
                  <OwnerRoute>
                    <AuditLogsPage />
                  </OwnerRoute>
                }
              />
              <Route
                path="/settings"
                element={
                  <OwnerRoute>
                    <StudioSettingsPage />
                  </OwnerRoute>
                }
              />
              <Route
                path="/admin"
                element={
                  <SuperAdminRoute>
                    <SuperAdminPage />
                  </SuperAdminRoute>
                }
              />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
    </ThemeProvider>
    </ErrorBoundary>
  );
}
