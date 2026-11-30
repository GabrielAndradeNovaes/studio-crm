import * as React from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Mail, Sparkles } from "lucide-react";
import { Button, Card, Input, Label } from "@/components/ui/primitives";
import { ApiError, apiFetch } from "@/lib/api";

export function ForgotPasswordPage() {
  const [email, setEmail] = React.useState("");
  const [submittedMessage, setSubmittedMessage] = React.useState<string | null>(
    null
  );
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setErrorMsg(null);
    setIsSubmitting(true);
    try {
      const res = await apiFetch<{ message: string }>("/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email: email.trim() }),
        skipAuthRefresh: true,
      });
      setSubmittedMessage(res.message);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível enviar a solicitação no momento."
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
            Recuperar Senha
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Enviaremos um link seguro de uso único (válido por 30 minutos).
          </p>
        </div>

        <Card className="p-6">
          {submittedMessage ? (
            <div className="space-y-4">
              <div
                role="status"
                className="flex items-start gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950"
              >
                <CheckCircle2
                  className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700"
                  aria-hidden="true"
                />
                <p>{submittedMessage}</p>
              </div>
              <Link to="/login" className="block">
                <Button variant="outline" className="w-full">
                  <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                  Voltar para o login
                </Button>
              </Link>
            </div>
          ) : (
            <form
              method="post"
              action="/esqueci-senha"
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

              <div>
                <Label htmlFor="forgot-account-email">E-mail cadastrado *</Label>
                <span
                  id="forgot-email-hint"
                  className="mb-1.5 block text-xs text-muted-foreground"
                >
                  Formato: voce@estudio.com.br
                </span>
                <Input
                  id="forgot-account-email"
                  name="email"
                  type="email"
                  autoComplete="username"
                  spellCheck={false}
                  enterKeyHint="done"
                  aria-describedby="forgot-email-hint"
                  aria-invalid="false"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="voce@estudio.com.br"
                />
              </div>

              <Button type="submit" className="w-full" disabled={isSubmitting}>
                <Mail className="h-4 w-4" aria-hidden="true" />
                {isSubmitting
                  ? "Enviando instruções..."
                  : "Enviar link de redefinição"}
              </Button>

              <p className="pt-1 text-center text-sm text-muted-foreground">
                Lembrou a senha?{" "}
                <Link
                  to="/login"
                  className="font-semibold text-slate-900 underline-offset-2 hover:underline"
                >
                  Voltar para o login
                </Link>
              </p>
            </form>
          )}
        </Card>
      </div>
    </main>
  );
}
