import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ShieldAlert } from "lucide-react";
import { Badge, Button, Card, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthContext";
import { apiFetch } from "@/lib/api";
import {
  formatUtcInStudioTimezone,
  shiftPlainDateIso,
  todayIsoInTimezone,
} from "@/lib/dates";
import type {
  AuditAction,
  AuditLogPage,
  TeamMemberDirectory,
} from "@/lib/types";

const ACTION_META: Record<
  AuditAction,
  { label: string; tone: "neutral" | "info" | "warning" | "success" | "danger" }
> = {
  READ_SENSITIVE: { label: "Leitura Sensível (LGPD)", tone: "warning" },
  REFUND: { label: "Estorno Contábil", tone: "danger" },
  SOFT_DELETE: { label: "Arquivamento (Soft Delete)", tone: "danger" },
  PASSWORD_RESET: { label: "Redefinição de Senha", tone: "warning" },
  PASSWORD_CHANGED: { label: "Troca de Senha", tone: "info" },
  COMMISSION_PAYOUT: { label: "Repasse de Comissão", tone: "success" },
  DEPOSIT_RECEIVED: { label: "Sinal Recebido", tone: "success" },
  DEPOSIT_REFUNDED: { label: "Sinal Estornado", tone: "danger" },
  INVENTORY_MOVEMENT: { label: "Movimento Kardex", tone: "info" },
  CREATE: { label: "Criação", tone: "neutral" },
  UPDATE: { label: "Atualização", tone: "neutral" },
  LOGIN: { label: "Login", tone: "neutral" },
  SWITCH_STUDIO: { label: "Troca de Estúdio", tone: "neutral" },
  TEAM_INVITED: { label: "Convite de Equipe", tone: "info" },
  INVITATION_ACCEPTED: { label: "Aceite de Convite", tone: "success" },
  MARKETING_OPT_IN: { label: "Opt-in Marketing (LGPD)", tone: "success" },
  MARKETING_OPT_OUT: { label: "Opt-out Marketing (LGPD)", tone: "warning" },
  CAMPAIGN_CREATED: { label: "Campanha WhatsApp Criada", tone: "info" },
  CAMPAIGN_CANCELLED: { label: "Campanha WhatsApp Cancelada", tone: "danger" },
};

const PAGE_LIMIT = 50;

export function AuditLogsPage() {
  const { currentStudio } = useAuth();
  const studioTz = currentStudio?.timezone || "America/Sao_Paulo";
  const todayIso = todayIsoInTimezone(studioTz);

  const [actionFilter, setActionFilter] = React.useState("");
  const [entityFilter, setEntityFilter] = React.useState("");
  const [actorFilter, setActorFilter] = React.useState("");
  const [dateFrom, setDateFrom] = React.useState(() =>
    shiftPlainDateIso(todayIso, -30)
  );
  const [dateTo, setDateTo] = React.useState(todayIso);
  const [offset, setOffset] = React.useState(0);

  React.useEffect(() => {
    setOffset(0);
  }, [actionFilter, entityFilter, actorFilter, dateFrom, dateTo]);

  const directoryQuery = useQuery({
    queryKey: ["team-directory", currentStudio?.studio_id],
    queryFn: () => apiFetch<TeamMemberDirectory[]>("/team/directory"),
    enabled: Boolean(currentStudio),
  });

  const auditQuery = useQuery({
    queryKey: [
      "audit-logs",
      currentStudio?.studio_id,
      currentStudio?.role,
      actionFilter,
      entityFilter,
      actorFilter,
      dateFrom,
      dateTo,
      offset,
    ],
    queryFn: () => {
      const params = new URLSearchParams();
      params.set("offset", String(offset));
      params.set("limit", String(PAGE_LIMIT));
      if (actionFilter) params.set("action", actionFilter);
      if (entityFilter) params.set("entity_name", entityFilter);
      if (actorFilter) params.set("actor_user_id", actorFilter);
      if (dateFrom) params.set("date_from", dateFrom);
      if (dateTo) params.set("date_to", dateTo);
      return apiFetch<AuditLogPage>(`/audit-logs?${params.toString()}`);
    },
    enabled: Boolean(currentStudio),
  });

  const total = auditQuery.data?.total ?? 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold text-slate-900">
          <ShieldAlert className="h-6 w-6 text-slate-800" aria-hidden="true" />
          Trilha de Auditoria LGPD
        </h1>
        <p className="text-sm text-muted-foreground">
          Histórico imutável de acessos a fichas clínicas sensíveis, estornos,
          arquivamentos e eventos de segurança no fuso{" "}
          <strong>{studioTz}</strong>.
        </p>
      </div>

      <search aria-label="Filtros da trilha de auditoria">
        <Card className="p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div>
              <Label htmlFor="aud-action">Ação</Label>
              <select
                id="aud-action"
                value={actionFilter}
                onChange={(e) => setActionFilter(e.target.value)}
                className="flex min-h-[42px] w-full rounded-md border border-input bg-card px-2.5 text-sm"
              >
                <option value="">Todas as ações</option>
                {(Object.keys(ACTION_META) as AuditAction[]).map((act) => (
                  <option key={act} value={act}>
                    {ACTION_META[act].label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <Label htmlFor="aud-entity">Entidade</Label>
              <select
                id="aud-entity"
                value={entityFilter}
                onChange={(e) => setEntityFilter(e.target.value)}
                className="flex min-h-[42px] w-full rounded-md border border-input bg-card px-2.5 text-sm"
              >
                <option value="">Todas</option>
                <option value="anamnesis_records">Fichas de Anamnese</option>
                <option value="sales">Vendas (PDV)</option>
                <option value="financial_transactions">Livro-Caixa</option>
                <option value="commissions">Comissões</option>
                <option value="piercing_products">Estoque de Joias</option>
                <option value="appointments">Agendamentos</option>
                <option value="clients">Clientes</option>
                <option value="users">Usuários / Senhas</option>
              </select>
            </div>

            <div>
              <Label htmlFor="aud-actor">Usuário / Autor</Label>
              <select
                id="aud-actor"
                value={actorFilter}
                onChange={(e) => setActorFilter(e.target.value)}
                className="flex min-h-[42px] w-full rounded-md border border-input bg-card px-2.5 text-sm"
              >
                <option value="">Todos os membros</option>
                {directoryQuery.data?.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.name} ({m.role})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <Label htmlFor="aud-from">De</Label>
              <Input
                id="aud-from"
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="min-h-[42px]"
              />
            </div>

            <div>
              <Label htmlFor="aud-to">Até</Label>
              <Input
                id="aud-to"
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="min-h-[42px]"
              />
            </div>
          </div>
        </Card>
      </search>

      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>
            Total encontrado: <strong className="text-slate-900">{total}</strong>{" "}
            evento(s)
          </span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={offset === 0}
              onClick={() => setOffset((o) => Math.max(0, o - PAGE_LIMIT))}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              Anterior
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={offset + PAGE_LIMIT >= total}
              onClick={() => setOffset((o) => o + PAGE_LIMIT)}
            >
              Próxima
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </Button>
          </div>
        </div>

        <div className="table-wrapper">
          <table
            className="responsive-data-table text-left text-sm"
            style={
              {
                "--label-2": '"Autor"',
                "--label-3": '"Ação"',
                "--label-4": '"Entidade"',
                "--label-5": '"IP"',
                "--label-6": '"Metadados"',
              } as React.CSSProperties
            }
          >
            <thead className="bg-secondary text-xs uppercase text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5">Data / Hora</th>
                <th className="px-3 py-2.5">Autor</th>
                <th className="px-3 py-2.5">Ação</th>
                <th className="px-3 py-2.5">Entidade</th>
                <th className="px-3 py-2.5">IP</th>
                <th className="px-3 py-2.5">Detalhes</th>
              </tr>
            </thead>
            <tbody>
              {auditQuery.data?.items.map((log) => {
                const dt = formatUtcInStudioTimezone(log.created_at, studioTz);
                const meta = ACTION_META[log.action] || {
                  label: log.action,
                  tone: "neutral" as const,
                };
                return (
                  <tr key={log.id} className="border-b border-border">
                    <th
                      scope="row"
                      className="px-3 py-2.5 font-semibold text-slate-900"
                    >
                      {dt.dateLabel} • {dt.timeLabel}
                    </th>
                    <td className="px-3 py-2.5">
                      <div className="font-medium text-slate-900">
                        {log.actor_name || "Autoatendimento Público"}
                      </div>
                      {log.actor_email && (
                        <div className="text-xs text-muted-foreground">
                          {log.actor_email}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge tone={meta.tone}>{meta.label}</Badge>
                    </td>
                    <td className="px-3 py-2.5 text-xs">
                      <span className="font-semibold">{log.entity_name}</span>{" "}
                      <span className="text-muted-foreground">
                        #{log.entity_id.slice(0, 8)}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-xs text-muted-foreground">
                      {log.ip_address || "—"}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-muted-foreground">
                      {log.metadata_diff ? (
                        <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-800">
                          {JSON.stringify(log.metadata_diff)}
                        </code>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          {auditQuery.data?.items.length === 0 && (
            <p className="py-6 text-center text-sm text-muted-foreground">
              Nenhum evento de auditoria encontrado neste filtro.
            </p>
          )}
        </div>
      </Card>
    </div>
  );
}
