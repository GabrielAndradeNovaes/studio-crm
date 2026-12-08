import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  Ban,
  CheckCircle2,
  ExternalLink,
  Send,
  SkipForward,
  UserX,
} from "lucide-react";
import { Badge, Button, Card } from "@/components/ui/primitives";
import { ModalDialog } from "@/components/ui/ModalDialog";
import { useAuth } from "@/features/auth/AuthContext";
import { ApiError, apiFetch } from "@/lib/api";
import type {
  MarketingCampaignDetail,
  MarketingCampaignRecipientItem,
  MarketingCampaignSummary,
  MarketingRecipientStatus,
} from "@/lib/types";

const RECIPIENT_STATUS_META: Record<
  MarketingRecipientStatus,
  { label: string; tone: "warning" | "success" | "danger" | "neutral" | "info" }
> = {
  PENDING: { label: "Pendente", tone: "warning" },
  SENT: { label: "Enviado", tone: "success" },
  FAILED: { label: "Falhou", tone: "danger" },
  SKIPPED: { label: "Pulado", tone: "neutral" },
  OPTED_OUT: { label: "Opt-out LGPD", tone: "danger" },
};

function formatPhoneDisplay(digits: string): string {
  if (digits.startsWith("55") && digits.length === 13) {
    return `+55 (${digits.slice(2, 4)}) ${digits.slice(4, 9)}-${digits.slice(9)}`;
  }
  if (digits.startsWith("55") && digits.length === 12) {
    return `+55 (${digits.slice(2, 4)}) ${digits.slice(4, 8)}-${digits.slice(8)}`;
  }
  return `+${digits}`;
}

export function MarketingCampaignQueuePage() {
  const { campaignId } = useParams<{ campaignId: string }>();
  const { currentStudio } = useAuth();
  const queryClient = useQueryClient();
  const isOwner = currentStudio?.role === "OWNER";

  const [statusFilter, setStatusFilter] = React.useState<string>("");
  const [cancelModalOpen, setCancelModalOpen] = React.useState(false);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const detailQuery = useQuery({
    queryKey: [
      "marketing-campaign-detail",
      currentStudio?.studio_id,
      currentStudio?.role,
      campaignId,
      statusFilter,
    ],
    queryFn: () => {
      const qs = statusFilter ? `?recipient_status=${statusFilter}` : "";
      return apiFetch<MarketingCampaignDetail>(
        `/marketing/campaigns/${campaignId}${qs}`
      );
    },
    enabled: Boolean(currentStudio && campaignId),
  });

  const updateRecipientMutation = useMutation({
    mutationFn: (args: {
      recipientId: string;
      status: "SENT" | "FAILED" | "SKIPPED" | "OPTED_OUT";
      errorMessage?: string;
    }) =>
      apiFetch<MarketingCampaignRecipientItem>(
        `/marketing/campaigns/${campaignId}/recipients/${args.recipientId}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            status: args.status,
            error_message: args.errorMessage || null,
          }),
        }
      ),
    onSuccess: () => {
      setActionError(null);
      queryClient.invalidateQueries({
        queryKey: ["marketing-campaign-detail"],
      });
      queryClient.invalidateQueries({ queryKey: ["marketing-campaigns"] });
      queryClient.invalidateQueries({ queryKey: ["clients"] });
    },
    onError: (err) => {
      setActionError(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível atualizar o status do destinatário."
      );
    },
  });

  const cancelCampaignMutation = useMutation({
    mutationFn: () =>
      apiFetch<MarketingCampaignSummary>(
        `/marketing/campaigns/${campaignId}/cancel`,
        {
          method: "POST",
        }
      ),
    onSuccess: () => {
      setCancelModalOpen(false);
      queryClient.invalidateQueries({
        queryKey: ["marketing-campaign-detail"],
      });
      queryClient.invalidateQueries({ queryKey: ["marketing-campaigns"] });
    },
    onError: (err) => {
      setActionError(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível cancelar a campanha."
      );
    },
  });

  const campaign = detailQuery.data;
  if (detailQuery.isLoading) {
    return (
      <Card className="p-8 text-center text-sm text-muted-foreground">
        Carregando fila da campanha...
      </Card>
    );
  }

  if (detailQuery.isError || !campaign) {
    return (
      <Card className="space-y-3 p-6 text-center">
        <p className="text-sm font-semibold text-red-800">
          {detailQuery.error instanceof ApiError
            ? detailQuery.error.detail
            : "Campanha não encontrada."}
        </p>
        <Link
          to="/marketing/campaigns"
          className="inline-block text-sm font-semibold text-primary underline"
        >
          Voltar para Campanhas
        </Link>
      </Card>
    );
  }

  const processedCount = campaign.total_recipients - campaign.pending_count;
  const pct =
    campaign.total_recipients > 0
      ? Math.round((processedCount / campaign.total_recipients) * 100)
      : 0;
  const isActiveCampaign = campaign.status === "ACTIVE";

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <Link
            to="/marketing/campaigns"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Voltar para Campanhas WhatsApp
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-bold text-slate-900">
              {campaign.name}
            </h1>
            <Badge
              tone={
                campaign.status === "COMPLETED"
                  ? "success"
                  : campaign.status === "CANCELLED"
                    ? "danger"
                    : "info"
              }
            >
              {campaign.status === "COMPLETED"
                ? "Concluída"
                : campaign.status === "CANCELLED"
                  ? "Cancelada"
                  : "Fila Ativa"}
            </Badge>
          </div>
        </div>

        {isOwner && isActiveCampaign && (
          <Button
            type="button"
            variant="destructive"
            size="sm"
            onClick={() => setCancelModalOpen(true)}
          >
            <Ban className="h-4 w-4" aria-hidden="true" />
            Cancelar Campanha
          </Button>
        )}
      </div>

      {/* Barra de Progresso + Contadores Agregados em SQL */}
      <Card className="space-y-4 p-5">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-sm font-semibold text-slate-800">
            <span id="queue-progress-label">
              Progresso da Fila: {processedCount} de {campaign.total_recipients}{" "}
              processados ({pct}%)
            </span>
            <span>Enviados com sucesso: {campaign.sent_count}</span>
          </div>
          <progress
            className="crm-progress"
            value={processedCount}
            max={Math.max(1, campaign.total_recipients)}
            aria-labelledby="queue-progress-label"
          />
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-center">
            <p className="text-xl font-bold text-amber-950">
              {campaign.pending_count}
            </p>
            <p className="text-xs font-semibold text-amber-900">Pendentes</p>
          </div>
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-center">
            <p className="text-xl font-bold text-emerald-950">
              {campaign.sent_count}
            </p>
            <p className="text-xs font-semibold text-emerald-900">Enviados</p>
          </div>
          <div className="rounded-lg border border-border bg-slate-50 p-3 text-center">
            <p className="text-xl font-bold text-slate-900">
              {campaign.skipped_count + campaign.failed_count}
            </p>
            <p className="text-xs font-semibold text-muted-foreground">
              Ignorados / Falha
            </p>
          </div>
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-center">
            <p className="text-xl font-bold text-red-950">
              {campaign.opted_out_count}
            </p>
            <p className="text-xs font-semibold text-red-900">Opt-out LGPD</p>
          </div>
        </div>
      </Card>

      {actionError && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-3.5 text-sm text-red-900"
        >
          {actionError}
        </div>
      )}

      {/* Filtro de Status da Fila */}
      <search aria-label="Filtrar destinatários da fila">
        <div className="flex flex-wrap gap-2">
          {[
            { value: "", label: `Todos (${campaign.total_recipients})` },
            { value: "PENDING", label: `Pendentes (${campaign.pending_count})` },
            { value: "SENT", label: `Enviados (${campaign.sent_count})` },
            { value: "SKIPPED", label: `Pulados (${campaign.skipped_count})` },
            {
              value: "OPTED_OUT",
              label: `Opt-out (${campaign.opted_out_count})`,
            },
          ].map((tab) => (
            <Button
              key={tab.value}
              type="button"
              size="sm"
              variant={statusFilter === tab.value ? "primary" : "outline"}
              onClick={() => setStatusFilter(tab.value)}
            >
              {tab.label}
            </Button>
          ))}
        </div>
      </search>

      {/* Lista de Destinatários */}
      <div className="space-y-3">
        {campaign.recipients.length === 0 && (
          <Card className="p-8 text-center text-sm text-muted-foreground">
            Nenhum destinatário neste filtro.
          </Card>
        )}

        {campaign.recipients.map((rec) => {
          const stMeta = RECIPIENT_STATUS_META[rec.status] || {
            label: rec.status,
            tone: "neutral" as const,
          };
          const canOperate = isActiveCampaign && rec.status === "PENDING";

          return (
            <Card key={rec.id} className="space-y-3 p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-bold text-slate-900">
                    {rec.client_name_snapshot}
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    {formatPhoneDisplay(rec.phone_e164)}
                  </p>
                </div>
                <Badge tone={stMeta.tone}>{stMeta.label}</Badge>
              </div>

              <div className="whitespace-pre-wrap rounded-lg border border-border bg-slate-50 p-3 text-sm text-slate-800">
                {rec.rendered_message}
              </div>

              {canOperate && (
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  {rec.wa_me_url && (
                    <a
                      href={rec.wa_me_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex min-h-[42px] items-center justify-center gap-1.5 rounded-md bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-emerald-800"
                    >
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                      Abrir no WhatsApp
                    </a>
                  )}

                  {rec.wa_me_url && (
                    <Button
                      type="button"
                      size="sm"
                      disabled={updateRecipientMutation.isPending}
                      onClick={() => {
                        window.open(
                          rec.wa_me_url!,
                          "_blank",
                          "noopener,noreferrer"
                        );
                        updateRecipientMutation.mutate({
                          recipientId: rec.id,
                          status: "SENT",
                        });
                      }}
                    >
                      <Send className="h-3.5 w-3.5" aria-hidden="true" />
                      Abrir &amp; Marcar Enviado
                    </Button>
                  )}

                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={updateRecipientMutation.isPending}
                    onClick={() =>
                      updateRecipientMutation.mutate({
                        recipientId: rec.id,
                        status: "SENT",
                      })
                    }
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Marcar Enviado
                  </Button>

                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={updateRecipientMutation.isPending}
                    onClick={() =>
                      updateRecipientMutation.mutate({
                        recipientId: rec.id,
                        status: "SKIPPED",
                      })
                    }
                  >
                    <SkipForward className="h-3.5 w-3.5" aria-hidden="true" />
                    Pular
                  </Button>

                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    disabled={updateRecipientMutation.isPending}
                    onClick={() =>
                      updateRecipientMutation.mutate({
                        recipientId: rec.id,
                        status: "OPTED_OUT",
                      })
                    }
                    className="text-red-700 hover:bg-red-50"
                  >
                    <UserX className="h-3.5 w-3.5" aria-hidden="true" />
                    Pediu para sair (Opt-out)
                  </Button>
                </div>
              )}
            </Card>
          );
        })}
      </div>

      {/* Modal Confirmar Cancelamento */}
      <ModalDialog
        open={cancelModalOpen}
        onClose={() => setCancelModalOpen(false)}
        title="Cancelar campanha ativa?"
        description="Os envios pendentes serão bloqueados e a campanha ficará registrada como Cancelada para auditoria."
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => setCancelModalOpen(false)}
          >
            Voltar
          </Button>
          <Button
            type="button"
            variant="destructive"
            disabled={cancelCampaignMutation.isPending}
            onClick={() => cancelCampaignMutation.mutate()}
          >
            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
            Confirmar cancelamento
          </Button>
        </div>
      </ModalDialog>
    </div>
  );
}
