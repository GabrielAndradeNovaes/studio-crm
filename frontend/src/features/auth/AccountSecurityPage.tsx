import * as React from "react";
import {
  Check,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Monitor,
  Moon,
  Palette,
  ShieldCheck,
  Sun,
} from "lucide-react";
import { Badge, Button, Card, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthContext";
import {
  COLOR_THEMES,
  type ColorSchemePreference,
  useTheme,
} from "@/features/theme/ThemeContext";
import { ApiError, apiFetch, setAccessToken } from "@/lib/api";

export function AccountSecurityPage() {
  const { user, currentStudio } = useAuth();
  const {
    colorScheme,
    systemResolvedScheme,
    themeId,
    setColorScheme,
    setThemeId,
  } = useTheme();

  const [currentPassword, setCurrentPassword] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [showCurrent, setShowCurrent] = React.useState(false);
  const [showNew, setShowNew] = React.useState(false);
  const [isNewPwInvalid, setIsNewPwInvalid] = React.useState(false);
  const [statusNotice, setStatusNotice] = React.useState<string | null>(null);
  const [errorNotice, setErrorNotice] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);

  const syncNewPwValidity = (el: HTMLInputElement) => {
    setIsNewPwInvalid(el.matches(":user-invalid"));
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setStatusNotice(null);
    setErrorNotice(null);
    setIsSubmitting(true);
    try {
      const res = await apiFetch<{
        message: string;
        access_token?: string | null;
      }>("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      if (res.access_token) {
        setAccessToken(res.access_token);
      }
      setCurrentPassword("");
      setNewPassword("");
      setIsNewPwInvalid(false);
      setStatusNotice(res.message);
    } catch (err) {
      setErrorNotice(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível alterar sua senha."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const schemeOptions: {
    value: ColorSchemePreference;
    label: string;
    helper: string;
    icon: React.ComponentType<{ className?: string }>;
  }[] = [
    {
      value: "system",
      label: "Sistema",
      helper: `Atualmente ${
        systemResolvedScheme === "dark" ? "Escuro" : "Claro"
      }`,
      icon: Monitor,
    },
    {
      value: "light",
      label: "Claro",
      helper: "Fundo claro luminoso",
      icon: Sun,
    },
    {
      value: "dark",
      label: "Escuro",
      helper: "Conforto visual noturno",
      icon: Moon,
    },
  ];

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-foreground">
          Minha Conta, Aparência &amp; Segurança
        </h1>
        <p className="text-sm text-muted-foreground">
          Personalize o tema de cores da sua interface e gerencie suas
          credenciais de acesso.
        </p>
      </div>

      {/* Identidade */}
      <Card className="space-y-3 p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-base font-bold text-foreground">{user?.name}</p>
            <p className="text-sm text-muted-foreground">{user?.email}</p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {currentStudio && <Badge tone="info">{currentStudio.role}</Badge>}
            {user?.is_superadmin && <Badge tone="success">SUPERADMIN</Badge>}
          </div>
        </div>
      </Card>

      {/* Aparência & Temas de Cores */}
      <Card className="space-y-6 p-6">
        <div className="flex items-start gap-2.5">
          <Palette
            className="mt-0.5 h-5 w-5 shrink-0 text-primary"
            aria-hidden="true"
          />
          <div>
            <h2 className="text-lg font-bold text-foreground">
              Aparência &amp; Temas de Cores
            </h2>
            <p className="text-xs text-muted-foreground">
              A preferência escolhida é aplicada instantaneamente e salva neste
              navegador.
            </p>
          </div>
        </div>

        {/* Modo Claro / Escuro / Sistema */}
        <fieldset className="space-y-2.5">
          <legend className="text-sm font-semibold text-foreground">
            Modo de Luminosidade
          </legend>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
            {schemeOptions.map((opt) => {
              const Icon = opt.icon;
              const selected = colorScheme === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setColorScheme(opt.value)}
                  className={`flex items-center justify-between rounded-lg border p-3.5 text-left transition ${
                    selected
                      ? "border-primary bg-secondary ring-2 ring-ring"
                      : "border-border bg-card hover:bg-secondary/60"
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
                    <div>
                      <p className="text-sm font-semibold text-foreground">
                        {opt.label}
                      </p>
                      <p className="text-[11px] text-muted-foreground">
                        {opt.helper}
                      </p>
                    </div>
                  </div>
                  {selected && (
                    <Check
                      className="h-4 w-4 shrink-0 text-primary"
                      aria-hidden="true"
                    />
                  )}
                </button>
              );
            })}
          </div>
        </fieldset>

        {/* Paletas de Cores */}
        <fieldset className="space-y-2.5">
          <legend className="text-sm font-semibold text-foreground">
            Paleta de Cores do Estúdio
          </legend>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {COLOR_THEMES.map((palette) => {
              const selected = themeId === palette.id;
              return (
                <button
                  key={palette.id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setThemeId(palette.id)}
                  className={`flex flex-col justify-between gap-3 rounded-xl border p-4 text-left transition ${
                    selected
                      ? "border-primary bg-secondary ring-2 ring-ring"
                      : "border-border bg-card hover:bg-secondary/60"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-bold text-foreground">
                        {palette.name}
                      </p>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        {palette.description}
                      </p>
                    </div>
                    {selected && (
                      <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground">
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                    )}
                  </div>

                  <div
                    className="flex items-center gap-2"
                    aria-hidden="true"
                  >
                    <span
                      className="h-5 w-8 rounded-md border border-black/15 shadow-inner"
                      style={{ backgroundColor: palette.swatches.primary }}
                    />
                    <span
                      className="h-5 w-8 rounded-md border border-black/10"
                      style={{ backgroundColor: palette.swatches.secondary }}
                    />
                    <span
                      className="h-5 w-8 rounded-md border border-black/10"
                      style={{ backgroundColor: palette.swatches.surface }}
                    />
                  </div>
                </button>
              );
            })}
          </div>
        </fieldset>
      </Card>

      {/* Alterar Senha */}
      <Card className="p-6">
        <div className="mb-4 flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-primary" aria-hidden="true" />
          <h2 className="text-lg font-bold text-foreground">
            Alterar minha senha
          </h2>
        </div>

        {statusNotice && (
          <div
            role="status"
            className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3.5 text-sm text-emerald-950"
          >
            <CheckCircle2
              className="h-4 w-4 shrink-0 text-emerald-700"
              aria-hidden="true"
            />
            {statusNotice}
          </div>
        )}

        {errorNotice && (
          <div
            role="alert"
            className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3.5 text-sm text-red-900"
          >
            <span role="img" aria-label="Erro">
              ❌
            </span>{" "}
            {errorNotice}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <input
            type="email"
            name="email"
            autoComplete="username"
            value={user?.email || ""}
            readOnly
            tabIndex={-1}
            className="sr-only"
            aria-hidden="true"
          />

          <div>
            <Label htmlFor="acc-current-pw">Senha atual *</Label>
            <div className="relative">
              <Input
                id="acc-current-pw"
                name="current-password"
                type={showCurrent ? "text" : "password"}
                autoComplete="current-password"
                enterKeyHint="next"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="pr-12"
              />
              <button
                type="button"
                aria-pressed={showCurrent}
                aria-label={
                  showCurrent ? "Ocultar senha atual" : "Mostrar senha atual"
                }
                onClick={() => setShowCurrent((prev) => !prev)}
                className="absolute inset-y-0 right-1 my-auto inline-flex h-10 w-10 items-center justify-center rounded-md text-muted-foreground hover:bg-secondary"
              >
                {showCurrent ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          <div className="mwg-pw-field">
            <Label htmlFor="acc-new-pw">Nova senha *</Label>
            <ul
              id="acc-pw-rules"
              className="mwg-pw-rules mb-2 list-inside list-disc text-xs text-muted-foreground"
            >
              <li>Mínimo de 8 caracteres</li>
              <li>Pelo menos uma letra e um número</li>
            </ul>
            <div className="relative">
              <Input
                id="acc-new-pw"
                name="new-password"
                type={showNew ? "text" : "password"}
                autoComplete="new-password"
                enterKeyHint="done"
                required
                minLength={8}
                pattern="(?=.*[A-Za-z])(?=.*\d).{8,}"
                aria-invalid={isNewPwInvalid ? "true" : "false"}
                aria-describedby={
                  isNewPwInvalid ? "acc-pw-rules acc-pw-error" : "acc-pw-rules"
                }
                value={newPassword}
                onChange={(e) => {
                  setNewPassword(e.target.value);
                  syncNewPwValidity(e.currentTarget);
                }}
                onBlur={(e) => syncNewPwValidity(e.currentTarget)}
                onInvalid={(e) => syncNewPwValidity(e.currentTarget)}
                className="pr-12"
              />
              <button
                type="button"
                aria-pressed={showNew}
                aria-label={
                  showNew ? "Ocultar nova senha" : "Mostrar nova senha"
                }
                onClick={() => setShowNew((prev) => !prev)}
                className="absolute inset-y-0 right-1 my-auto inline-flex h-10 w-10 items-center justify-center rounded-md text-muted-foreground hover:bg-secondary"
              >
                {showNew ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
            <div
              id="acc-pw-error"
              className="mwg-pw-error mt-1.5 items-center gap-1.5 text-xs font-medium text-destructive"
            >
              <span role="img" aria-label="Erro">
                ❌
              </span>
              Informe uma senha com pelo menos 8 caracteres, incluindo letra e
              número.
            </div>
          </div>

          <div className="flex justify-end pt-2">
            <Button type="submit" disabled={isSubmitting}>
              <KeyRound className="h-4 w-4" aria-hidden="true" />
              {isSubmitting ? "Atualizando..." : "Atualizar minha senha"}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
