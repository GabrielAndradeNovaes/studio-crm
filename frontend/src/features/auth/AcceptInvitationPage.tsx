import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { CheckCircle2, Eye, EyeOff, ShieldCheck, Sparkles } from "lucide-react";
import { Badge, Button, Card, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthContext";
import { ApiError, apiFetch } from "@/lib/api";
import type {
  AcceptInvitationResult,
  PublicInvitationViewData,
} from "@/lib/types";

export function AcceptInvitationPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { isAuthenticated, user, reloadSession } = useAuth();
  const token = (searchParams.get("token") || "").trim();

  const [mode, setMode] = React.useState<"new_account" | "existing_account">(
    "new_account"
  );
  const [name, setName] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [currentPassword, setCurrentPassword] = React.useState("");
  const [showPw, setShowPw] = React.useState(false);
  const [submitError, setSubmitError] = React.useState<string | null>(null);
  const [acceptedResult, setAcceptedResult] =
    React.useState<AcceptInvitationResult | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [forcePasswordAuth, setForcePasswordAuth] = React.useState(false);

  const shouldUseSessionAuth = isAuthenticated && !forcePasswordAuth;

  const inviteQuery = useQuery({
    queryKey: ["public-invitation-view", token],
    queryFn: () =>
      apiFetch<PublicInvitationViewData>(
        `/public/invitations/${encodeURIComponent(token)}`,
        { skipAuthRefresh: true }
      ),
    enabled: Boolean(token),
    retry: false,
  });

  React.useEffect(() => {
    if (inviteQuery.data?.invited_name && !name) {
      setName(inviteQuery.data.invited_name);
    }
  }, [inviteQuery.data, name]);

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    setIsSubmitting(true);

    try {
      const payload = shouldUseSessionAuth
        ? {}
        : mode === "existing_account"
          ? { current_password: currentPassword }
          : { name: name.trim(), new_password: newPassword };

      const res = await apiFetch<AcceptInvitationResult>(
        `/public/invitations/${encodeURIComponent(token)}/accept`,
        {
          method: "POST",
          body: JSON.stringify(payload),
          skipAuthRefresh: !shouldUseSessionAuth,
        }
      );
      setAcceptedResult(res);
      if (shouldUseSessionAuth) {
        await reloadSession();
      }
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.code === "AUTH_REQUIRED_FOR_EXISTING_USER") {
          setForcePasswordAuth(true);
          setMode("existing_account");
        }
        setSubmitError(err.detail);
      } else {
        setSubmitError("Não foi possível concluir o aceite do convite.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  if (!token) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background p-4">
        <Card className="w-full max-w-md space-y-4 p-6 text-center">
          <h1 className="text-xl font-bold text-foreground">
            Link de convite inválido
          </h1>
          <p className="text-sm text-muted-foreground">
            O token do convite não foi informado na URL. Solicite um novo convite ao administrador do estúdio.
          </p>
          <Link to="/login" className="inline-block text-sm font-semibold text-primary underline">
            Ir para o Login
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-4">
      <Card className="w-full max-w-lg space-y-6 p-6 sm:p-8">
        <div className="flex items-center gap-3">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-primary text-primary-foreground">
            <Sparkles className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h1 className="text-xl font-bold text-foreground">
              Convite de Equipe — Studio Flow
            </h1>
            <p className="text-xs text-muted-foreground">
              Confirmação explícita de vínculo profissional
            </p>
          </div>
        </div>

        {inviteQuery.isLoading && (
          <p className="text-sm text-muted-foreground">
            Validando convite seguro...
          </p>
        )}

        {inviteQuery.isError && !acceptedResult && (
          <div
            role="alert"
            className="space-y-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900"
          >
            <p className="font-semibold">
              {inviteQuery.error instanceof ApiError
                ? inviteQuery.error.detail
                : "Convite inválido, expirado ou já utilizado."}
            </p>
            <Link
              to="/login"
              className="inline-block font-semibold text-red-950 underline"
            >
              Voltar para o login
            </Link>
          </div>
        )}

        {acceptedResult && (
          <div
            role="status"
            className="space-y-4 rounded-lg border border-emerald-200 bg-emerald-50 p-5 text-emerald-950"
          >
            <div className="flex items-center gap-2 font-bold">
              <CheckCircle2 className="h-5 w-5 text-emerald-700" aria-hidden="true" />
              <span>Convite aceito!</span>
            </div>
            <p className="text-sm">{acceptedResult.message}</p>
            <Button
              onClick={() => navigate(shouldUseSessionAuth ? "/" : "/login")}
              className="w-full"
            >
              {shouldUseSessionAuth ? "Acessar painel do estúdio" : "Fazer login agora"}
            </Button>
          </div>
        )}

        {inviteQuery.data && !acceptedResult && (
          <form onSubmit={handleAccept} className="space-y-5">
            <div className="rounded-lg border border-border bg-secondary/50 p-4 text-sm">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">
                Estúdio convidante
              </p>
              <p className="mt-0.5 text-lg font-bold text-foreground">
                {inviteQuery.data.studio_name}
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <Badge tone="info">{inviteQuery.data.role}</Badge>
                <span>Destinatário: {inviteQuery.data.masked_email}</span>
              </div>
            </div>

            {submitError && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 p-3.5 text-sm text-red-900"
              >
                {submitError}
              </div>
            )}

            {shouldUseSessionAuth && user ? (
              <div className="space-y-2 rounded-lg border border-border p-4 text-sm">
                <p className="font-medium text-foreground">
                  Sessão autenticada como <strong>{user.email}</strong>
                </p>
                <p className="text-xs text-muted-foreground">
                  Ao confirmar abaixo, este estúdio será adicionado à sua conta mantendo seus demais vínculos intactos.
                </p>
              </div>
            ) : (
              <>
                <fieldset className="grid grid-cols-2 gap-2">
                  <legend className="sr-only">Tipo de conta</legend>
                  <button
                    type="button"
                    aria-pressed={mode === "new_account"}
                    onClick={() => {
                      setSubmitError(null);
                      setMode("new_account");
                    }}
                    className={`min-h-[44px] rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                      mode === "new_account"
                        ? "border-primary bg-secondary text-foreground ring-2 ring-ring"
                        : "border-border bg-card text-muted-foreground"
                    }`}
                  >
                    Primeiro acesso (criar senha)
                  </button>
                  <button
                    type="button"
                    aria-pressed={mode === "existing_account"}
                    onClick={() => {
                      setSubmitError(null);
                      setMode("existing_account");
                    }}
                    className={`min-h-[44px] rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                      mode === "existing_account"
                        ? "border-primary bg-secondary text-foreground ring-2 ring-ring"
                        : "border-border bg-card text-muted-foreground"
                    }`}
                  >
                    Já tenho conta no Studio Flow
                  </button>
                </fieldset>

                {mode === "new_account" ? (
                  <div className="space-y-4">
                    <div>
                      <Label htmlFor="inv-accept-name">Seu nome *</Label>
                      <Input
                        id="inv-accept-name"
                        name="name"
                        autoComplete="name"
                        required
                        minLength={2}
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                      />
                    </div>
                    <div>
                      <Label htmlFor="inv-new-pw">
                        Crie sua senha de acesso *
                      </Label>
                      <p
                        id="inv-pw-rules"
                        className="mb-1.5 text-xs text-muted-foreground"
                      >
                        Mínimo de 8 caracteres, com pelo menos uma letra e um número.
                      </p>
                      <div className="relative">
                        <Input
                          id="inv-new-pw"
                          name="new-password"
                          type={showPw ? "text" : "password"}
                          autoComplete="new-password"
                          required
                          minLength={8}
                          pattern="(?=.*[A-Za-z])(?=.*\d).{8,}"
                          aria-describedby="inv-pw-rules"
                          value={newPassword}
                          onChange={(e) => setNewPassword(e.target.value)}
                          className="pr-12"
                        />
                        <button
                          type="button"
                          aria-pressed={showPw}
                          aria-label={
                            showPw ? "Ocultar senha" : "Mostrar senha"
                          }
                          onClick={() => setShowPw((p) => !p)}
                          className="absolute inset-y-0 right-1 my-auto inline-flex h-10 w-10 items-center justify-center rounded-md text-muted-foreground hover:bg-secondary"
                        >
                          {showPw ? (
                            <EyeOff className="h-4 w-4" aria-hidden="true" />
                          ) : (
                            <Eye className="h-4 w-4" aria-hidden="true" />
                          )}
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div>
                    <Label htmlFor="inv-current-pw">
                      Confirme sua senha atual no Studio Flow *
                    </Label>
                    <div className="relative mt-1">
                      <Input
                        id="inv-current-pw"
                        name="current-password"
                        type={showPw ? "text" : "password"}
                        autoComplete="current-password"
                        required
                        value={currentPassword}
                        onChange={(e) => setCurrentPassword(e.target.value)}
                        className="pr-12"
                      />
                      <button
                        type="button"
                        aria-pressed={showPw}
                        aria-label={showPw ? "Ocultar senha" : "Mostrar senha"}
                        onClick={() => setShowPw((p) => !p)}
                        className="absolute inset-y-0 right-1 my-auto inline-flex h-10 w-10 items-center justify-center rounded-md text-muted-foreground hover:bg-secondary"
                      >
                        {showPw ? (
                          <EyeOff className="h-4 w-4" aria-hidden="true" />
                        ) : (
                          <Eye className="h-4 w-4" aria-hidden="true" />
                        )}
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}

            <Button type="submit" disabled={isSubmitting} className="w-full">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              {isSubmitting ? "Confirmando aceite..." : "Aceitar convite e vincular"}
            </Button>
          </form>
        )}
      </Card>
    </div>
  );
}
