import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Megaphone,
  MessageCircle,
  Pencil,
  Plus,
  Send,
  Sparkles,
  Trash2,
  Users,
} from "lucide-react";
import { Badge, Button, Card, Input, Label } from "@/components/ui/primitives";
import { ModalDialog } from "@/components/ui/ModalDialog";
import { useAuth } from "@/features/auth/AuthContext";
import { SERVICE_CATEGORY_OPTIONS } from "@/features/piercing/PiercingServicesPage";
import { ApiError, apiFetch } from "@/lib/api";
import { todayIsoInTimezone } from "@/lib/dates";
import {
  BODY_REGION_OPTIONS,
  type AudienceFilterPayload,
  type AudiencePreviewData,
  type BodyRegion,
  type MarketingCampaignDetail,
  type MarketingCampaignStatus,
  type MarketingCampaignSummary,
  type MarketingTemplateCategory,
  type MarketingTemplateItem,
  type PiercingProductItem,
  type PiercingServiceCategory,
  type PiercingServiceItem,
} from "@/lib/types";

const TEMPLATE_VARIABLES: Array<{ token: string; label: string }> = [
  { token: "{primeiro_nome}", label: "Primeiro Nome" },
  { token: "{nome_completo}", label: "Nome Completo" },
  { token: "{ultimo_servico}", label: "Último Serviço" },
  { token: "{regiao}", label: "Região (ex.: orelha)" },
  { token: "{nome_estudio}", label: "Nome do Estúdio" },
];

const TEMPLATE_CATEGORIES: Array<{
  value: MarketingTemplateCategory;
  label: string;
  tone: "info" | "warning" | "success" | "neutral";
}> = [
  { value: "PROMOTION", label: "Promoção / Joias", tone: "info" },
  { value: "REACTIVATION", label: "Reativação de Inativos", tone: "warning" },
  { value: "BIRTHDAY", label: "Aniversariantes", tone: "success" },
  { value: "ANNOUNCEMENT", label: "Comunicado / Agenda", tone: "neutral" },
];

const MONTH_OPTIONS = [
  { value: 1, label: "Janeiro" },
  { value: 2, label: "Fevereiro" },
  { value: 3, label: "Março" },
  { value: 4, label: "Abril" },
  { value: 5, label: "Maio" },
  { value: 6, label: "Junho" },
  { value: 7, label: "Julho" },
  { value: 8, label: "Agosto" },
  { value: 9, label: "Setembro" },
  { value: 10, label: "Outubro" },
  { value: 11, label: "Novembro" },
  { value: 12, label: "Dezembro" },
];

const CAMPAIGN_STATUS_META: Record<
  MarketingCampaignStatus,
  { label: string; tone: "info" | "success" | "danger" | "neutral" }
> = {
  DRAFT: { label: "Rascunho", tone: "neutral" },
  ACTIVE: { label: "Fila Ativa", tone: "info" },
  COMPLETED: { label: "Concluída", tone: "success" },
  CANCELLED: { label: "Cancelada", tone: "danger" },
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

export function MarketingCampaignsPage() {
  const { currentStudio } = useAuth();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const isOwner = currentStudio?.role === "OWNER";
  const hasPiercing = Boolean(
    currentStudio?.enabled_modules?.includes("piercing")
  );
  const studioTz = currentStudio?.timezone || "America/Sao_Paulo";
  const currentMonth = Number(todayIsoInTimezone(studioTz).slice(5, 7)) || 1;

  const [activeTab, setActiveTab] = React.useState<
    "campaigns" | "builder" | "templates"
  >("campaigns");
  const [statusFilter, setStatusFilter] = React.useState<string>("");

  // --- Construtor de Nova Campanha (exclusivo OWNER) ---
  const [campName, setCampName] = React.useState(
    "Promoção de Joias — Perfurações Orelha (90 dias)"
  );
  const [selectedTemplateId, setSelectedTemplateId] = React.useState<string>("");
  const [messageTemplate, setMessageTemplate] = React.useState(
    "Oi {primeiro_nome}! Aqui é do {nome_estudio}. Vimos que você cuidou da sua {regiao} ({ultimo_servico}) com a gente e chegaram joias novas em titânio com condição especial esta semana! Quer ver o catálogo?"
  );
  const [selectedRegions, setSelectedRegions] = React.useState<BodyRegion[]>([
    "EAR",
  ]);
  const [selectedCategory, setSelectedCategory] =
    React.useState<PiercingServiceCategory | "">("");
  const [selectedServiceId, setSelectedServiceId] = React.useState<string>("");
  const [selectedProductId, setSelectedProductId] = React.useState<string>("");
  const [performedWithinDays, setPerformedWithinDays] =
    React.useState<string>("90");
  const [inactiveForDays, setInactiveForDays] = React.useState<string>("");
  const [birthdayMonth, setBirthdayMonth] = React.useState<string>("");
  const [minTotalSpent, setMinTotalSpent] = React.useState<string>("");
  const [cooldownDays, setCooldownDays] = React.useState<string>("15");
  const [manuallyExcludedIds, setManuallyExcludedIds] = React.useState<
    string[]
  >([]);
  const [builderError, setBuilderError] = React.useState<string | null>(null);

  // --- CRUD de Templates (exclusivo OWNER) ---
  const [tplModalOpen, setTplModalOpen] = React.useState(false);
  const [editingTpl, setEditingTpl] =
    React.useState<MarketingTemplateItem | null>(null);
  const [deletingTpl, setDeletingTpl] =
    React.useState<MarketingTemplateItem | null>(null);
  const [tplName, setTplName] = React.useState("");
  const [tplCategory, setTplCategory] =
    React.useState<MarketingTemplateCategory>("PROMOTION");
  const [tplBody, setTplBody] = React.useState("");
  const [tplIsActive, setTplIsActive] = React.useState(true);
  const [tplError, setTplError] = React.useState<string | null>(null);

  // --- Queries com escopo (studio_id, role) ---
  const campaignsQuery = useQuery({
    queryKey: [
      "marketing-campaigns",
      currentStudio?.studio_id,
      currentStudio?.role,
      statusFilter,
    ],
    queryFn: () => {
      const qs = statusFilter ? `?status=${statusFilter}` : "";
      return apiFetch<MarketingCampaignSummary[]>(`/marketing/campaigns${qs}`);
    },
    enabled: Boolean(currentStudio),
  });

  const templatesQuery = useQuery({
    queryKey: [
      "marketing-templates",
      currentStudio?.studio_id,
      currentStudio?.role,
    ],
    queryFn: () => apiFetch<MarketingTemplateItem[]>("/marketing/templates"),
    enabled: Boolean(currentStudio && isOwner),
  });

  const servicesQuery = useQuery({
    queryKey: [
      "piercing-services-marketing",
      currentStudio?.studio_id,
      currentStudio?.role,
    ],
    queryFn: () => apiFetch<PiercingServiceItem[]>("/piercing/services"),
    enabled: Boolean(currentStudio && isOwner && hasPiercing),
  });

  const productsQuery = useQuery({
    queryKey: [
      "piercing-products-marketing",
      currentStudio?.studio_id,
      currentStudio?.role,
    ],
    queryFn: () => apiFetch<PiercingProductItem[]>("/piercing/products"),
    enabled: Boolean(currentStudio && isOwner && hasPiercing),
  });

  const filterPayload = React.useMemo<AudienceFilterPayload>(() => {
    const parsedWithin = Number(performedWithinDays);
    const parsedInactive = Number(inactiveForDays);
    const parsedBday = Number(birthdayMonth);
    const parsedCooldown =
      cooldownDays.trim() === "" ? 15 : Number(cooldownDays);
    const cleanedMinSpent = minTotalSpent.trim().replace(",", ".");

    return {
      body_regions: selectedRegions.length > 0 ? selectedRegions : null,
      service_categories: selectedCategory ? [selectedCategory] : null,
      service_ids: selectedServiceId ? [selectedServiceId] : null,
      product_ids: selectedProductId ? [selectedProductId] : null,
      performed_within_days:
        performedWithinDays.trim() && Number.isFinite(parsedWithin) && parsedWithin >= 1
          ? Math.min(1095, Math.floor(parsedWithin))
          : null,
      inactive_for_days:
        inactiveForDays.trim() && Number.isFinite(parsedInactive) && parsedInactive >= 1
          ? Math.min(1095, Math.floor(parsedInactive))
          : null,
      birthday_month:
        birthdayMonth.trim() && Number.isFinite(parsedBday) && parsedBday >= 1 && parsedBday <= 12
          ? Math.floor(parsedBday)
          : null,
      min_total_spent:
        cleanedMinSpent && Number.isFinite(Number(cleanedMinSpent)) && Number(cleanedMinSpent) > 0
          ? cleanedMinSpent
          : null,
      exclude_contacted_within_days:
        Number.isFinite(parsedCooldown) && parsedCooldown >= 0
          ? Math.min(365, Math.floor(parsedCooldown))
          : 15,
    };
  }, [
    selectedRegions,
    selectedCategory,
    selectedServiceId,
    selectedProductId,
    performedWithinDays,
    inactiveForDays,
    birthdayMonth,
    minTotalSpent,
    cooldownDays,
  ]);

  const previewQuery = useQuery({
    queryKey: [
      "marketing-audience-preview",
      currentStudio?.studio_id,
      currentStudio?.role,
      filterPayload,
      messageTemplate,
    ],
    queryFn: () =>
      apiFetch<AudiencePreviewData>("/marketing/audience/preview", {
        method: "POST",
        body: JSON.stringify({
          ...filterPayload,
          message_template: messageTemplate.trim() || null,
          limit: 200,
        }),
      }),
    enabled: Boolean(currentStudio && isOwner && activeTab === "builder"),
    retry: false,
  });

  const applyPreset = (
    preset: "ear_90d" | "inactive_90d" | "birthday_month" | "all_opted_in"
  ) => {
    setManuallyExcludedIds([]);
    setBuilderError(null);
    setSelectedCategory("");
    setSelectedServiceId("");
    setSelectedProductId("");
    setMinTotalSpent("");

    if (preset === "ear_90d") {
      setCampName("Promoção de Joias — Perfurações Orelha (90 dias)");
      setSelectedRegions(["EAR"]);
      setPerformedWithinDays("90");
      setInactiveForDays("");
      setBirthdayMonth("");
      setMessageTemplate(
        "Oi {primeiro_nome}! Aqui é do {nome_estudio}. Vimos que você cuidou da sua {regiao} ({ultimo_servico}) com a gente e chegaram joias novas em titânio com condição especial esta semana! Quer ver o catálogo?"
      );
    } else if (preset === "inactive_90d") {
      setCampName("Reativação de Clientes (+90 dias sem visita)");
      setSelectedRegions([]);
      setPerformedWithinDays("");
      setInactiveForDays("90");
      setBirthdayMonth("");
      setMessageTemplate(
        "Oi {primeiro_nome}! Tudo bem? Aqui é do {nome_estudio}. Faz um tempinho desde {ultimo_servico} e preparamos novidades incríveis no estúdio para você renovar seu visual. Vamos agendar uma avaliação?"
      );
    } else if (preset === "birthday_month") {
      const mLabel =
        MONTH_OPTIONS.find((m) => m.value === currentMonth)?.label || "Mês";
      setCampName(`Aniversariantes de ${mLabel}`);
      setSelectedRegions([]);
      setPerformedWithinDays("");
      setInactiveForDays("");
      setBirthdayMonth(String(currentMonth));
      setMessageTemplate(
        "Parabéns pelo seu mês, {primeiro_nome}! 🎉 A equipe do {nome_estudio} preparou um mimo especial de aniversário para sua próxima perfuração ou joia. Chame a gente aqui para resgatar!"
      );
    } else {
      setCampName("Novidades do Estúdio — Base Opt-in");
      setSelectedRegions([]);
      setPerformedWithinDays("");
      setInactiveForDays("");
      setBirthdayMonth("");
    }
  };

  const toggleRegion = (reg: BodyRegion) => {
    setManuallyExcludedIds([]);
    setSelectedRegions((prev) =>
      prev.includes(reg) ? prev.filter((r) => r !== reg) : [...prev, reg]
    );
  };

  const toggleManualExclude = (clientId: string) => {
    setManuallyExcludedIds((prev) =>
      prev.includes(clientId)
        ? prev.filter((id) => id !== clientId)
        : [...prev, clientId]
    );
  };

  const createCampaignMutation = useMutation({
    mutationFn: () =>
      apiFetch<MarketingCampaignDetail>("/marketing/campaigns", {
        method: "POST",
        body: JSON.stringify({
          name: campName.trim(),
          template_id: selectedTemplateId || null,
          channel_provider: "ASSISTED_LINK",
          message_template: messageTemplate.trim(),
          audience_filters: {
            ...filterPayload,
            excluded_client_ids:
              manuallyExcludedIds.length > 0 ? manuallyExcludedIds : null,
          },
        }),
      }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["marketing-campaigns"] });
      navigate(`/marketing/campaigns/${created.id}`);
    },
    onError: (err) => {
      setBuilderError(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível criar a campanha."
      );
    },
  });

  const openCreateTemplate = () => {
    setEditingTpl(null);
    setTplName("");
    setTplCategory("PROMOTION");
    setTplBody(
      "Oi {primeiro_nome}! Aqui é do {nome_estudio}. Temos novidades especiais para sua {regiao}!"
    );
    setTplIsActive(true);
    setTplError(null);
    setTplModalOpen(true);
  };

  const openEditTemplate = (tpl: MarketingTemplateItem) => {
    setEditingTpl(tpl);
    setTplName(tpl.name);
    setTplCategory(tpl.category);
    setTplBody(tpl.message_body);
    setTplIsActive(tpl.is_active);
    setTplError(null);
    setTplModalOpen(true);
  };

  const saveTemplateMutation = useMutation({
    mutationFn: () => {
      const body = {
        name: tplName.trim(),
        category: tplCategory,
        message_body: tplBody.trim(),
        is_active: tplIsActive,
      };
      if (editingTpl) {
        return apiFetch<MarketingTemplateItem>(
          `/marketing/templates/${editingTpl.id}`,
          {
            method: "PATCH",
            body: JSON.stringify(body),
          }
        );
      }
      return apiFetch<MarketingTemplateItem>("/marketing/templates", {
        method: "POST",
        body: JSON.stringify(body),
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["marketing-templates"] });
      setTplModalOpen(false);
    },
    onError: (err) => {
      setTplError(
        err instanceof ApiError
          ? err.detail
          : "Erro ao salvar modelo de mensagem."
      );
    },
  });

  const deleteTemplateMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<void>(`/marketing/templates/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["marketing-templates"] });
      setDeletingTpl(null);
    },
  });

  const previewClients = previewQuery.data?.eligible_clients || [];
  const finalSelectedCount = Math.max(
    0,
    (previewQuery.data?.eligible_count || 0) -
      previewClients.filter((c) => manuallyExcludedIds.includes(c.client_id))
        .length
  );
  const firstIncludedClient = previewClients.find(
    (c) => !manuallyExcludedIds.includes(c.client_id)
  );
  const liveBubbleText =
    firstIncludedClient?.rendered_preview ||
    previewQuery.data?.sample_rendered_message ||
    messageTemplate;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Campanhas &amp; Segmentação WhatsApp
          </h1>
          <p className="text-sm text-muted-foreground">
            Reengajamento segmentado por região anatômica e histórico real, com travas automáticas de LGPD e proteção a menores.
          </p>
        </div>

        {isOwner && activeTab !== "builder" && (
          <Button
            type="button"
            onClick={() => {
              setBuilderError(null);
              setActiveTab("builder");
            }}
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Nova Campanha
          </Button>
        )}
      </div>

      {/* Abas de Navegação */}
      <div className="flex flex-wrap gap-2 border-b border-border pb-3">
        <Button
          type="button"
          size="sm"
          variant={activeTab === "campaigns" ? "primary" : "outline"}
          onClick={() => setActiveTab("campaigns")}
        >
          <Megaphone className="h-4 w-4" aria-hidden="true" />
          Campanhas &amp; Filas
        </Button>

        {isOwner && (
          <>
            <Button
              type="button"
              size="sm"
              variant={activeTab === "builder" ? "primary" : "outline"}
              onClick={() => setActiveTab("builder")}
            >
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              Construtor de Campanha
            </Button>
            <Button
              type="button"
              size="sm"
              variant={activeTab === "templates" ? "primary" : "outline"}
              onClick={() => setActiveTab("templates")}
            >
              <MessageCircle className="h-4 w-4" aria-hidden="true" />
              Templates ({templatesQuery.data?.length ?? 0})
            </Button>
          </>
        )}
      </div>

      {/* =====================================================================
          ABA 1: LISTAGEM DE CAMPANHAS
         ===================================================================== */}
      {activeTab === "campaigns" && (
        <div className="space-y-4">
          <search aria-label="Filtrar campanhas por status">
            <div className="flex flex-wrap gap-2">
              {[
                { value: "", label: "Todas" },
                { value: "ACTIVE", label: "Fila Ativa" },
                { value: "COMPLETED", label: "Concluídas" },
                { value: "CANCELLED", label: "Canceladas" },
              ].map((opt) => (
                <Button
                  key={opt.value}
                  type="button"
                  size="sm"
                  variant={statusFilter === opt.value ? "primary" : "outline"}
                  onClick={() => setStatusFilter(opt.value)}
                >
                  {opt.label}
                </Button>
              ))}
            </div>
          </search>

          {campaignsQuery.data?.length === 0 && (
            <Card className="p-8 text-center text-sm text-muted-foreground">
              <Megaphone
                className="mx-auto mb-2 h-8 w-8 text-slate-400"
                aria-hidden="true"
              />
              Nenhuma campanha registrada para este filtro.
            </Card>
          )}

          <div className="space-y-3">
            {campaignsQuery.data?.map((camp) => {
              const meta = CAMPAIGN_STATUS_META[camp.status] || {
                label: camp.status,
                tone: "neutral" as const,
              };
              const processedCount = camp.total_recipients - camp.pending_count;
              const pct =
                camp.total_recipients > 0
                  ? Math.round((processedCount / camp.total_recipients) * 100)
                  : 0;

              return (
                <Card key={camp.id} className="p-5">
                  <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                    <div className="min-w-0 flex-1 space-y-2.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-base font-bold text-slate-900">
                          {camp.name}
                        </h2>
                        <Badge tone={meta.tone}>{meta.label}</Badge>
                        <Badge tone="neutral">Fila Assistida wa.me</Badge>
                      </div>

                      <p className="line-clamp-2 text-xs text-muted-foreground">
                        {camp.message_template}
                      </p>

                      <div className="space-y-1">
                        <div className="flex items-center justify-between text-xs font-medium text-slate-700">
                          <span id={`prog-lbl-${camp.id}`}>
                            Enviados: <strong>{camp.sent_count}</strong> de{" "}
                            <strong>{camp.total_recipients}</strong> destinatários
                            ({pct}% processado)
                          </span>
                          <span>Pendentes: {camp.pending_count}</span>
                        </div>
                        <progress
                          className="crm-progress"
                          value={processedCount}
                          max={Math.max(1, camp.total_recipients)}
                          aria-labelledby={`prog-lbl-${camp.id}`}
                        />
                      </div>

                      <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
                        <span>Enviados: {camp.sent_count}</span>
                        <span>Pendentes: {camp.pending_count}</span>
                        <span>
                          Pulados/Falhas: {camp.skipped_count + camp.failed_count}
                        </span>
                        <span>Opt-out LGPD: {camp.opted_out_count}</span>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      <Link
                        to={`/marketing/campaigns/${camp.id}`}
                        className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground shadow-sm hover:opacity-90"
                      >
                        <Send className="h-4 w-4" aria-hidden="true" />
                        {camp.status === "ACTIVE"
                          ? "Operar Fila WhatsApp"
                          : "Ver Relatório da Fila"}
                      </Link>
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        </div>
      )}

      {/* =====================================================================
          ABA 2: CONSTRUTOR DE NOVA CAMPANHA (EXCLUSIVO OWNER)
         ===================================================================== */}
      {isOwner && activeTab === "builder" && (
        <form
          aria-label="Criar nova campanha segmentada de WhatsApp"
          onSubmit={(e) => {
            e.preventDefault();
            createCampaignMutation.mutate();
          }}
          className="grid grid-cols-1 gap-6 lg:grid-cols-12"
        >
          {/* Coluna Esquerda: Filtros + Editor */}
          <div className="space-y-5 lg:col-span-7">
            <Card className="space-y-4 p-5">
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  1. Atalhos Inteligentes de Segmentação
                </h2>
                <p className="text-xs text-muted-foreground">
                  Escolha um cenário pronto ou combine os filtros personalizados abaixo.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => applyPreset("ear_90d")}
                >
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  Fizeram na Orelha (90 dias)
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => applyPreset("inactive_90d")}
                >
                  <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                  Inativos há +90 dias
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => applyPreset("birthday_month")}
                >
                  <Users className="h-3.5 w-3.5" aria-hidden="true" />
                  Aniversariantes do Mês
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => applyPreset("all_opted_in")}
                >
                  Limpar filtros (Toda Base Opt-in)
                </Button>
              </div>

              <fieldset className="space-y-2 pt-1">
                <legend className="text-sm font-semibold text-foreground">
                  Região Anatômica do Atendimento
                </legend>
                <div className="flex flex-wrap gap-2">
                  {BODY_REGION_OPTIONS.map((reg) => {
                    const checked = selectedRegions.includes(reg.value);
                    return (
                      <label
                        key={reg.value}
                        className={`inline-flex min-h-[40px] cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                          checked
                            ? "border-primary bg-secondary text-foreground ring-1 ring-ring"
                            : "border-border bg-card text-muted-foreground hover:bg-secondary/50"
                        }`}
                      >
                        <input
                          type="checkbox"
                          name={`region_${reg.value}`}
                          checked={checked}
                          onChange={() => toggleRegion(reg.value)}
                          className="h-3.5 w-3.5"
                        />
                        {reg.label}
                      </label>
                    );
                  })}
                </div>
              </fieldset>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <Label htmlFor="mkt-cat">Categoria de Serviço</Label>
                  <select
                    id="mkt-cat"
                    name="service_category"
                    value={selectedCategory}
                    onChange={(e) => {
                      setManuallyExcludedIds([]);
                      setSelectedCategory(
                        e.target.value as PiercingServiceCategory | ""
                      );
                    }}
                    className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3 text-sm"
                  >
                    <option value="">Qualquer categoria</option>
                    {SERVICE_CATEGORY_OPTIONS.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <Label htmlFor="mkt-svc">Serviço Específico</Label>
                  <select
                    id="mkt-svc"
                    name="service_id"
                    value={selectedServiceId}
                    onChange={(e) => {
                      setManuallyExcludedIds([]);
                      setSelectedServiceId(e.target.value);
                    }}
                    className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3 text-sm"
                  >
                    <option value="">Qualquer serviço</option>
                    {servicesQuery.data?.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <Label htmlFor="mkt-prod">Comprou Joia / Produto</Label>
                  <select
                    id="mkt-prod"
                    name="product_id"
                    value={selectedProductId}
                    onChange={(e) => {
                      setManuallyExcludedIds([]);
                      setSelectedProductId(e.target.value);
                    }}
                    className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3 text-sm"
                  >
                    <option value="">Qualquer produto</option>
                    {productsQuery.data?.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <Label htmlFor="mkt-within">Nos últimos (dias)</Label>
                  <Input
                    id="mkt-within"
                    name="performed_within_days"
                    inputMode="numeric"
                    value={performedWithinDays}
                    onChange={(e) => {
                      setManuallyExcludedIds([]);
                      setPerformedWithinDays(e.target.value);
                    }}
                    placeholder="Ex.: 90"
                  />
                </div>
                <div>
                  <Label htmlFor="mkt-inactive">Inativos há + (dias)</Label>
                  <Input
                    id="mkt-inactive"
                    name="inactive_for_days"
                    inputMode="numeric"
                    value={inactiveForDays}
                    onChange={(e) => {
                      setManuallyExcludedIds([]);
                      setInactiveForDays(e.target.value);
                    }}
                    placeholder="Ex.: 90"
                  />
                </div>
                <div>
                  <Label htmlFor="mkt-bday">Mês de Aniversário</Label>
                  <select
                    id="mkt-bday"
                    name="birthday_month"
                    value={birthdayMonth}
                    onChange={(e) => {
                      setManuallyExcludedIds([]);
                      setBirthdayMonth(e.target.value);
                    }}
                    className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3 text-sm"
                  >
                    <option value="">Todos os meses</option>
                    {MONTH_OPTIONS.map((m) => (
                      <option key={m.value} value={m.value}>
                        {m.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <Label htmlFor="mkt-cooldown">Cooldown Anti-Spam (dias)</Label>
                  <Input
                    id="mkt-cooldown"
                    name="exclude_contacted_within_days"
                    inputMode="numeric"
                    value={cooldownDays}
                    onChange={(e) => setCooldownDays(e.target.value)}
                    placeholder="15"
                  />
                </div>
              </div>

              <div>
                <Label htmlFor="mkt-min-spent">
                  Ticket Acumulado Mínimo em Vendas Concluídas (R$ — opcional)
                </Label>
                <Input
                  id="mkt-min-spent"
                  name="min_total_spent"
                  inputMode="decimal"
                  value={minTotalSpent}
                  onChange={(e) => {
                    setManuallyExcludedIds([]);
                    setMinTotalSpent(e.target.value);
                  }}
                  placeholder="Ex.: 250.00"
                />
              </div>
            </Card>

            {/* Editor de Mensagem + Balão WhatsApp */}
            <Card className="space-y-4 p-5">
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  2. Nome da Campanha &amp; Mensagem Personalizada
                </h2>
                <p className="text-xs text-muted-foreground">
                  Insira variáveis dinâmicas seguras para personalizar cada envio automaticamente.
                </p>
              </div>

              <div>
                <Label htmlFor="mkt-camp-name">Nome da Campanha *</Label>
                <Input
                  id="mkt-camp-name"
                  name="campaign_name"
                  required
                  minLength={2}
                  maxLength={140}
                  value={campName}
                  onChange={(e) => setCampName(e.target.value)}
                />
              </div>

              {templatesQuery.data && templatesQuery.data.length > 0 && (
                <div>
                  <Label htmlFor="mkt-load-tpl">
                    Carregar Modelo Salvo (opcional)
                  </Label>
                  <select
                    id="mkt-load-tpl"
                    name="template_id"
                    value={selectedTemplateId}
                    onChange={(e) => {
                      const tid = e.target.value;
                      setSelectedTemplateId(tid);
                      const found = templatesQuery.data?.find(
                        (t) => t.id === tid
                      );
                      if (found) {
                        setMessageTemplate(found.message_body);
                      }
                    }}
                    className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3 text-sm"
                  >
                    <option value="">Digitar mensagem personalizada...</option>
                    {templatesQuery.data
                      .filter((t) => t.is_active)
                      .map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name}
                        </option>
                      ))}
                  </select>
                </div>
              )}

              <div className="space-y-2">
                <Label htmlFor="mkt-msg-body">
                  Texto da Mensagem WhatsApp * (máx. 2.000 caracteres)
                </Label>
                <div className="flex flex-wrap gap-1.5">
                  {TEMPLATE_VARIABLES.map((v) => (
                    <button
                      key={v.token}
                      type="button"
                      onClick={() =>
                        setMessageTemplate((prev) =>
                          prev.endsWith(" ") || !prev
                            ? `${prev}${v.token}`
                            : `${prev} ${v.token}`
                        )
                      }
                      className="inline-flex min-h-[34px] items-center rounded-full border border-border bg-secondary px-2.5 py-1 text-xs font-semibold text-foreground hover:opacity-85"
                    >
                      + {v.token}
                    </button>
                  ))}
                </div>
                <textarea
                  id="mkt-msg-body"
                  name="message_template"
                  required
                  minLength={2}
                  maxLength={2000}
                  rows={4}
                  value={messageTemplate}
                  onChange={(e) => setMessageTemplate(e.target.value)}
                  className="w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
                />
              </div>

              {/* Balão de Prévia Estilo WhatsApp */}
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4">
                <p className="mb-1.5 text-xs font-bold uppercase tracking-wide text-emerald-900">
                  Prévia no WhatsApp{" "}
                  {firstIncludedClient
                    ? `(${firstIncludedClient.full_name})`
                    : "(Exemplo)"}
                </p>
                <div className="rounded-xl rounded-tl-none border border-emerald-300 bg-white p-3.5 text-sm leading-relaxed text-slate-900 shadow-sm">
                  <p className="whitespace-pre-wrap">{liveBubbleText}</p>
                </div>
              </div>
            </Card>
          </div>

          {/* Coluna Direita: Funil LGPD/ECA Ao Vivo + Confirmação */}
          <div className="space-y-5 lg:col-span-5">
            <Card className="space-y-4 p-5">
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  3. Funil de Audiência &amp; Conformidade LGPD/ECA
                </h2>
                <p className="text-xs text-muted-foreground">
                  Menores de 18 anos e clientes sem opt-in são bloqueados automaticamente no servidor.
                </p>
              </div>

              {previewQuery.isError && (
                <div
                  role="alert"
                  className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-900"
                >
                  {previewQuery.error instanceof ApiError
                    ? previewQuery.error.detail
                    : "Verifique as variáveis da mensagem ou os filtros selecionados."}
                </div>
              )}

              {builderError && (
                <div
                  role="alert"
                  className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900"
                >
                  {builderError}
                </div>
              )}

              <div className="grid grid-cols-2 gap-2.5 text-center">
                <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-3">
                  <p className="text-2xl font-extrabold text-emerald-900">
                    {finalSelectedCount}
                  </p>
                  <p className="text-xs font-semibold text-emerald-800">
                    Elegíveis na Fila
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-slate-50 p-3">
                  <p className="text-2xl font-bold text-slate-900">
                    {previewQuery.data?.matched_before_compliance_count ?? 0}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Encontrados no Filtro
                  </p>
                </div>
                <div className="rounded-lg border border-border bg-slate-50 p-2.5">
                  <p className="text-lg font-bold text-slate-800">
                    {previewQuery.data?.excluded_no_opt_in_count ?? 0}
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Excluídos sem Opt-in
                  </p>
                </div>
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5">
                  <p className="text-lg font-bold text-amber-900">
                    {previewQuery.data?.excluded_minors_count ?? 0}
                  </p>
                  <p className="text-[11px] text-amber-900">
                    Excluídos &lt; 18 (ECA)
                  </p>
                </div>
              </div>

              {(previewQuery.data?.excluded_cooldown_count ?? 0) > 0 && (
                <p className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
                  <strong>
                    {previewQuery.data?.excluded_cooldown_count} cliente(s)
                  </strong>{" "}
                  protegido(s) pelo cooldown anti-spam (já contatados recentemente).
                </p>
              )}

              <div className="space-y-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  Destinatários Elegíveis (desmarque quem não deseja incluir)
                </p>
                <div className="max-h-72 space-y-1.5 overflow-y-auto rounded-lg border border-border p-2">
                  {previewClients.length === 0 && (
                    <p className="p-4 text-center text-xs text-muted-foreground">
                      {previewQuery.isLoading
                        ? "Calculando audiência..."
                        : "Nenhum cliente adulto com opt-in corresponde a estes filtros."}
                    </p>
                  )}
                  {previewClients.map((c) => {
                    const included = !manuallyExcludedIds.includes(c.client_id);
                    return (
                      <label
                        key={c.client_id}
                        className="flex min-h-[44px] cursor-pointer items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs hover:bg-secondary/40"
                      >
                        <div className="flex items-center gap-2.5">
                          <input
                            type="checkbox"
                            name={`include_${c.client_id}`}
                            checked={included}
                            onChange={() => toggleManualExclude(c.client_id)}
                            className="h-4 w-4 shrink-0"
                          />
                          <div>
                            <p className="font-semibold text-foreground">
                              {c.full_name} ({c.age}a)
                            </p>
                            <p className="text-[11px] text-muted-foreground">
                              {formatPhoneDisplay(c.phone_e164)}
                              {c.last_service_name
                                ? ` • ${c.last_service_name}`
                                : ""}
                            </p>
                          </div>
                        </div>
                        <Badge tone="neutral">{c.last_region_label}</Badge>
                      </label>
                    );
                  })}
                </div>
              </div>

              <Button
                type="submit"
                className="w-full"
                disabled={
                  createCampaignMutation.isPending || finalSelectedCount === 0
                }
              >
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                {createCampaignMutation.isPending
                  ? "Congelando fila segura..."
                  : `Criar Campanha (${finalSelectedCount} destinatários)`}
              </Button>
            </Card>
          </div>
        </form>
      )}

      {/* =====================================================================
          ABA 3: TEMPLATES REUTILIZÁVEIS (EXCLUSIVO OWNER)
         ===================================================================== */}
      {isOwner && activeTab === "templates" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="text-sm text-muted-foreground">
              Salve modelos padronizados de promoção, reativação e aniversário para sua equipe.
            </p>
            <Button type="button" size="sm" onClick={openCreateTemplate}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Novo Template
            </Button>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {templatesQuery.data?.length === 0 && (
              <Card className="col-span-full p-8 text-center text-sm text-muted-foreground">
                Nenhum template salvo ainda. Crie seu primeiro modelo acima!
              </Card>
            )}
            {templatesQuery.data?.map((tpl) => {
              const catMeta =
                TEMPLATE_CATEGORIES.find((c) => c.value === tpl.category) ||
                TEMPLATE_CATEGORIES[0];
              return (
                <Card
                  key={tpl.id}
                  className="flex flex-col justify-between space-y-3 p-5"
                >
                  <div className="space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="font-bold text-slate-900">{tpl.name}</h3>
                      <div className="flex gap-1.5">
                        <Badge tone={catMeta.tone}>{catMeta.label}</Badge>
                        <Badge tone={tpl.is_active ? "success" : "neutral"}>
                          {tpl.is_active ? "Ativo" : "Inativo"}
                        </Badge>
                      </div>
                    </div>
                    <p className="whitespace-pre-wrap rounded-lg border border-border bg-slate-50 p-3 text-xs text-slate-800">
                      {tpl.message_body}
                    </p>
                  </div>

                  <div className="flex items-center justify-between border-t border-border pt-3">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        setSelectedTemplateId(tpl.id);
                        setMessageTemplate(tpl.message_body);
                        setActiveTab("builder");
                      }}
                    >
                      Usar em Nova Campanha
                    </Button>
                    <div className="inline-flex gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => openEditTemplate(tpl)}
                      >
                        <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                        Editar
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        aria-label={`Arquivar ${tpl.name}`}
                        onClick={() => setDeletingTpl(tpl)}
                      >
                        <Trash2
                          className="h-3.5 w-3.5 text-red-600"
                          aria-hidden="true"
                        />
                      </Button>
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        </div>
      )}

      {/* Modal Criar / Editar Template */}
      <ModalDialog
        open={tplModalOpen}
        onClose={() => setTplModalOpen(false)}
        title={editingTpl ? "Editar Template WhatsApp" : "Novo Template WhatsApp"}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveTemplateMutation.mutate();
          }}
          className="space-y-4"
        >
          {tplError && (
            <div
              role="alert"
              className="rounded-md bg-red-50 p-3 text-sm text-red-900"
            >
              {tplError}
            </div>
          )}

          <div>
            <Label htmlFor="tpl-name">Nome do Modelo *</Label>
            <Input
              id="tpl-name"
              name="name"
              required
              minLength={2}
              maxLength={120}
              value={tplName}
              onChange={(e) => setTplName(e.target.value)}
              placeholder="Ex.: Promoção Joias de Titânio — Orelha"
            />
          </div>

          <div>
            <Label htmlFor="tpl-cat">Categoria *</Label>
            <select
              id="tpl-cat"
              name="category"
              value={tplCategory}
              onChange={(e) =>
                setTplCategory(e.target.value as MarketingTemplateCategory)
              }
              className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3 text-sm"
            >
              {TEMPLATE_CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-2">
            <Label htmlFor="tpl-body">Texto da Mensagem *</Label>
            <div className="flex flex-wrap gap-1.5">
              {TEMPLATE_VARIABLES.map((v) => (
                <button
                  key={v.token}
                  type="button"
                  onClick={() =>
                    setTplBody((prev) =>
                      prev.endsWith(" ") || !prev
                        ? `${prev}${v.token}`
                        : `${prev} ${v.token}`
                    )
                  }
                  className="inline-flex min-h-[32px] items-center rounded-full border border-border bg-secondary px-2.5 py-0.5 text-xs font-semibold text-foreground"
                >
                  + {v.token}
                </button>
              ))}
            </div>
            <textarea
              id="tpl-body"
              name="message_body"
              required
              minLength={2}
              maxLength={2000}
              rows={4}
              value={tplBody}
              onChange={(e) => setTplBody(e.target.value)}
              className="w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
            />
          </div>

          <label className="flex items-center gap-2 text-sm font-medium">
            <input
              type="checkbox"
              name="is_active"
              checked={tplIsActive}
              onChange={(e) => setTplIsActive(e.target.checked)}
              className="h-4 w-4"
            />
            Template ativo para seleção rápida
          </label>

          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setTplModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button type="submit" disabled={saveTemplateMutation.isPending}>
              {saveTemplateMutation.isPending ? "Salvando..." : "Salvar template"}
            </Button>
          </div>
        </form>
      </ModalDialog>

      {/* Modal Confirmar Exclusão de Template */}
      <ModalDialog
        open={Boolean(deletingTpl)}
        onClose={() => setDeletingTpl(null)}
        title="Arquivar modelo de mensagem?"
        description={
          deletingTpl
            ? `O modelo "${deletingTpl.name}" será arquivado sem afetar campanhas anteriores.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => setDeletingTpl(null)}
          >
            Cancelar
          </Button>
          <Button
            type="button"
            variant="destructive"
            disabled={deleteTemplateMutation.isPending}
            onClick={() => {
              if (deletingTpl) {
                deleteTemplateMutation.mutate(deletingTpl.id);
              }
            }}
          >
            <AlertTriangle className="h-4 w-4" aria-hidden="true" />
            Confirmar arquivamento
          </Button>
        </div>
      </ModalDialog>
    </div>
  );
}
