import * as React from "react";
import { Building2, LogOut, ShieldAlert } from "lucide-react";
import { Button, Card } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthContext";

interface StudioBlockedScreenProps {
  code: string;
  detail: string;
  onCleared: () => void;
}

export function StudioBlockedScreen({
  code,
  detail,
  onCleared,
}: StudioBlockedScreenProps) {
  const { availableStudios, switchStudio, logout } = useAuth();
  const [isSwitching, setIsSwitching] = React.useState(false);

  const otherOperationalStudios = availableStudios.filter(
    (s) => s.is_operational
  );

  const isSuspended = code === "STUDIO_SUSPENDED";

  const handleSwitch = async (studioId: string) => {
    setIsSwitching(true);
    try {
      await switchStudio(studioId);
      onCleared();
    } finally {
      setIsSwitching(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    onCleared();
    window.location.assign("/login");
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-10">
      <Card className="w-full max-w-lg space-y-5 p-6 sm:p-8">
        <div className="flex items-start gap-3.5">
          <div className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-800">
            <ShieldAlert className="h-6 w-6" aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <h1 className="text-xl font-bold text-slate-900">
              {isSuspended
                ? "Assinatura do Estúdio Suspensa"
                : "Acesso Operacional do Estúdio Desativado"}
            </h1>
            <p className="text-sm text-muted-foreground">{detail}</p>
          </div>
        </div>

        <div className="rounded-lg border border-amber-200 bg-amber-50/80 p-4 text-xs leading-relaxed text-amber-950">
          <p className="font-semibold">Como regularizar o acesso:</p>
          <p className="mt-1">
            Todos os cadastros de clientes, fichas de anamnese, histórico de
            estoque e livro-caixa do estúdio estão preservados com segurança.
            Entre em contato com o administrador da plataforma SaaS ou com o
            proprietário do estúdio para reativar a assinatura.
          </p>
        </div>

        {otherOperationalStudios.length > 0 && (
          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Alternar para outro estúdio ativo da sua conta
            </p>
            {otherOperationalStudios.map((st) => (
              <button
                key={st.studio_id}
                type="button"
                disabled={isSwitching}
                onClick={() => handleSwitch(st.studio_id)}
                className="flex w-full items-center justify-between rounded-lg border border-border bg-card p-3.5 text-left text-sm font-medium hover:bg-slate-50"
              >
                <span className="flex items-center gap-2 text-slate-900">
                  <Building2 className="h-4 w-4" aria-hidden="true" />
                  {st.studio_name} ({st.role})
                </span>
                <span className="text-xs font-semibold text-sky-700">
                  Acessar
                </span>
              </button>
            ))}
          </div>
        )}

        <div className="flex justify-end border-t border-border pt-4">
          <Button variant="outline" onClick={handleLogout}>
            <LogOut className="h-4 w-4" aria-hidden="true" />
            Encerrar sessão
          </Button>
        </div>
      </Card>
    </main>
  );
}
