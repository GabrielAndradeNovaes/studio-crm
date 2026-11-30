import * as React from "react";
import { Link, useSearchParams } from "react-router-dom";
import { CheckCircle2, Eye, EyeOff, KeyRound, Sparkles } from "lucide-react";
import { Button, Card, Input, Label } from "@/components/ui/primitives";
import { ApiError, apiFetch } from "@/lib/api";

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";

  const [newPassword, setNewPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [isInvalidSynced, setIsInvalidSynced] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [successMsg, setSuccessMsg] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);

  const syncAriaValidity = (el: HTMLInputElement) => {
    const userInvalid = el.matches(":user-invalid");
    setIsInvalidSynced(userInvalid);
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setErrorMsg(null);
    setIsSubmitting(true);
    try {
      const res = await apiFetch<{ message: string }>("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({
          token,
          new_password: newPassword,
        }),
        skipAuthRefresh: true,
      });
      setSuccessMsg(res.message);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível redefinir a senha."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <main className="min-h-screen bg-slate-50 px-4 py-10 sm:py-16">
      <div className="mx-auto w-full max-w-md space-y-6">
        <div className="text-center">
          <div className="mx-auto mb-3 inline-flex h-12 w-12 items-center justify-center rounded-xl bg-slate-900 text-white shadow-sm">
            <Sparkles className="h-6 w-6" aria-hidden="true" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Criar Nova Senha
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Ao concluir, todas as sessões anteriores serão encerradas por
            segurança.
          </p>
        </div>

        <Card className="p-6">
          {!token ? (
            <div className="space-y-4 text-sm">
              <div
                role="alert"
                className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-amber-950"
              >
                <span role="img" aria-label="Erro">
                  ❌
                </span>{" "}
                Token de redefinição ausente na URL. Solicite um novo link de
                recuperação.
              </div>
              <Link to="/esqueci-senha" className="block">
                <Button className="w-full">Solicitar novo link</Button>
              </Link>
            </div>
          ) : successMsg ? (
            <div className="space-y-4">
              <div
                role="status"
                className="flex items-start gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950"
              >
                <CheckCircle2
                  className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700"
                  aria-hidden="true"
                />
                <p>{successMsg}</p>
              </div>
              <Link to="/login" className="block">
                <Button className="w-full">Entrar com a nova senha</Button>
              </Link>
            </div>
          ) : (
            <form
              method="post"
              action="/redefinir-senha"
              onSubmit={handleSubmit}
              className="space-y-4"
            >
              {errorMsg && (
                <div
                  role="alert"
                  className="rounded-lg border border-red-200 bg-red-50 p-3.5 text-sm text-red-900"
                >
                  <span role="img" aria-label="Erro">
                    ❌
                  </span>{" "}
                  {errorMsg}
                </div>
              )}

              <div className="mwg-pw-field">
                <Label htmlFor="reset-new-password">Nova senha *</Label>
                <ul
                  id="reset-password-rules"
                  className="mwg-pw-rules mb-2 list-inside list-disc text-xs text-muted-foreground"
                >
                  <li>Mínimo de 8 caracteres</li>
                  <li>Pelo menos uma letra e um número</li>
                </ul>

                <div className="relative">
                  <Input
                    id="reset-new-password"
                    name="new-password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    enterKeyHint="done"
                    required
                    minLength={8}
                    pattern="(?=.*[A-Za-z])(?=.*\d).{8,}"
                    aria-invalid={isInvalidSynced ? "true" : "false"}
                    aria-describedby={
                      isInvalidSynced
                        ? "reset-password-rules reset-password-error"
                        : "reset-password-rules"
                    }
                    value={newPassword}
                    onChange={(e) => {
                      setNewPassword(e.target.value);
                      syncAriaValidity(e.currentTarget);
                    }}
                    onBlur={(e) => syncAriaValidity(e.currentTarget)}
                    onInvalid={(e) => syncAriaValidity(e.currentTarget)}
                    className="pr-12"
                  />
                  <button
                    type="button"
                    aria-pressed={showPassword}
                    aria-label={
                      showPassword ? "Ocultar nova senha" : "Mostrar nova senha"
                    }
                    onClick={() => setShowPassword((prev) => !prev)}
                    className="absolute inset-y-0 right-1 my-auto inline-flex h-10 w-10 items-center justify-center rounded-md text-muted-foreground hover:bg-secondary"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>

                <div
                  id="reset-password-error"
                  className="mwg-pw-error mt-1.5 items-center gap-1.5 text-xs font-medium text-red-700"
                >
                  <span role="img" aria-label="Erro">
                    ❌
                  </span>
                  Informe uma senha com pelo menos 8 caracteres, incluindo letra
                  e número.
                </div>
              </div>

              <Button type="submit" className="w-full" disabled={isSubmitting}>
                <KeyRound className="h-4 w-4" aria-hidden="true" />
                {isSubmitting ? "Salvando nova senha..." : "Redefinir senha"}
              </Button>
            </form>
          )}
        </Card>
      </div>
    </main>
  );
}
