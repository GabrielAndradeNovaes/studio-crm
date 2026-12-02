import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  CheckCircle2,
  DollarSign,
  PauseCircle,
  Pencil,
  PlayCircle,
  Plus,
  Sparkles,
  Trash2,
} from "lucide-react";
import { AccessibleTabs } from "@/components/ui/AccessibleTabs";
import { ModalDialog } from "@/components/ui/ModalDialog";
import { Badge, Button, Card, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthContext";
import { SERVICE_CATEGORY_OPTIONS } from "@/features/piercing/PiercingServicesPage";
import { ApiError, apiFetch } from "@/lib/api";
import {
  formatCurrencyBRL,
  formatUtcInStudioTimezone,
  shiftPlainDateIso,
  todayIsoInTimezone,
} from "@/lib/dates";
import type {
  CommissionItemRecord,
  CommissionPayoutResult,
  CommissionResolvePreviewData,
  CommissionRuleRecord,
  CommissionRuleTargetType,
  CommissionStatus,
  MyCommissionsSummary,
  PaymentMethodCode,
  PiercingItemType,
  PiercingProductItem,
  PiercingServiceCategory,
  PiercingServiceItem,
  SaleItemKind,
  TeamMemberDirectory,
  TeamMemberOwner,
} from "@/lib/types";

const STATUS_BADGE: Record<
  CommissionStatus,
  { label: string; tone: "warning" | "success" | "neutral" }
> = {
  PENDING: { label: "Pendente", tone: "warning" },
  PAID: { label: "Paga", tone: "success" },
  REVERSED: { label: "Estornada", tone: "neutral" },
};

const TARGET_TYPE_OPTIONS: Array<{
  value: CommissionRuleTargetType;
  label: string;
  helper: string;
}> = [
  {
    value: "SERVICE_CATEGORY",
    label: "Categoria de Serviço",
    helper: "Ex.: todas as Trocas de Joia ou Recolocações",
  },
  {
    value: "SERVICE",
    label: "Serviço Específico",
    helper: "Ex.: Perfuração Microdermal ou Daith",
  },
  {
    value: "PRODUCT_TYPE",
    label: "Tipo de Produto",
    helper: "Joias vs. Produtos Pós-Piercing",
  },
  {
    value: "PRODUCT",
    label: "Produto Específico",
    helper: "Ex.: Joia Ouro 18k sob encomenda",
  },
];

const PRODUCT_TYPE_OPTIONS: Array<{ value: PiercingItemType; label: string }> =
  [
    { value: "JEWELRY", label: "Joia" },
    { value: "AFTERCARE_PRODUCT", label: "Produto Pós-Piercing" },
  ];

function parsePctValue(raw: string): number | null {
  const cleaned = raw.trim().replace(",", ".");
  if (!cleaned) return null;
  const num = Number(cleaned);
  if (!Number.isFinite(num) || num < 0 || num > 100) return null;
  return Math.round(num * 100) / 100;
}

function formatPctDisplay(num: number): string {
  return Number.isInteger(num) ? `${num}%` : `${num.toFixed(2)}%`;
}

export function CommissionsPage() {
  const { currentStudio } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const studioTz = currentStudio?.timezone || "America/Sao_Paulo";
  const isOwner = currentStudio?.role === "OWNER";
  const hasPiercing = Boolean(
    currentStudio?.enabled_modules?.includes("piercing")
  );
  const todayIso = todayIsoInTimezone(studioTz);

  const initialTab = searchParams.get("tab") === "rules" ? "rules" : "statement";
  const [activeTab, setActiveTab] = React.useState<string>(initialTab);

  // Sincroniza query param `tab` e filtro vindo da tela Equipe (`professionalId`)
  const urlProfParam = searchParams.get("professionalId") || "";
  const [ruleScopeFilter, setRuleScopeFilter] =
    React.useState<string>(urlProfParam);
  const [ruleTargetFilter, setRuleTargetFilter] = React.useState<string>("");
  const [ruleActiveOnly, setRuleActiveOnly] = React.useState<boolean>(false);

  React.useEffect(() => {
    const nextTab = searchParams.get("tab") === "rules" ? "rules" : "statement";
    setActiveTab(nextTab);
    const profFromUrl = searchParams.get("professionalId");
    if (profFromUrl) {
      setRuleScopeFilter(profFromUrl);
    }
  }, [searchParams]);

  const handleTabChange = (nextId: string) => {
    setActiveTab(nextId);
    const nextParams = new URLSearchParams(searchParams);
    if (nextId === "rules") {
      nextParams.set("tab", "rules");
    } else {
      nextParams.delete("tab");
      nextParams.delete("professionalId");
    }
    setSearchParams(nextParams, { replace: true });
  };

  // --- Estados do Extrato & Repasse ---
  const [dateFrom, setDateFrom] = React.useState(() =>
    shiftPlainDateIso(todayIso, -30)
  );
  const [dateTo, setDateTo] = React.useState(todayIso);
  const [profFilter, setProfFilter] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("");
  const [selectedIds, setSelectedIds] = React.useState<string[]>([]);

  const [payoutOpen, setPayoutOpen] = React.useState(false);
  const [payoutMethod, setPayoutMethod] =
    React.useState<PaymentMethodCode>("PIX");
  const [payoutNotes, setPayoutNotes] = React.useState("");
  const [payoutError, setPayoutError] = React.useState<string | null>(null);

  // --- Estados do Motor de Regras ---
  const [ruleModalOpen, setRuleModalOpen] = React.useState(false);
  const [editingRule, setEditingRule] =
    React.useState<CommissionRuleRecord | null>(null);
  const [deletingRule, setDeletingRule] =
    React.useState<CommissionRuleRecord | null>(null);
  const [ruleFormError, setRuleFormError] = React.useState<string | null>(null);
  const [pctFieldError, setPctFieldError] = React.useState<string | null>(null);

  const [ruleName, setRuleName] = React.useState("");
  const [ruleProfId, setRuleProfId] = React.useState<string>(""); // "" => Todos os profissionais (Global)
  const [ruleTargetType, setRuleTargetType] =
    React.useState<CommissionRuleTargetType>("SERVICE_CATEGORY");
  const [ruleServiceCategory, setRuleServiceCategory] =
    React.useState<PiercingServiceCategory>("JEWELRY_CHANGE");
  const [ruleServiceId, setRuleServiceId] = React.useState<string>("");
  const [ruleProductType, setRuleProductType] =
    React.useState<PiercingItemType>("JEWELRY");
  const [ruleProductId, setRuleProductId] = React.useState<string>("");
  const [ruleCommissionPct, setRuleCommissionPct] =
    React.useState<string>("100.00");
  const [ruleIsActive, setRuleIsActive] = React.useState<boolean>(true);

  // --- Simulador rápido de precedência (`resolve-preview`) ---
  const [previewProfId, setPreviewProfId] = React.useState<string>("");
  const [previewItemKind, setPreviewItemKind] =
    React.useState<SaleItemKind>("PIERCING_SERVICE");
  const [previewItemId, setPreviewItemId] = React.useState<string>("");

  // --- Queries ---
  const directoryQuery = useQuery({
    queryKey: ["team-directory", currentStudio?.studio_id],
    queryFn: () => apiFetch<TeamMemberDirectory[]>("/team/directory"),
    enabled: Boolean(currentStudio && isOwner),
  });

  const ownerTeamQuery = useQuery({
    queryKey: ["team-owner", currentStudio?.studio_id],
    queryFn: () => apiFetch<TeamMemberOwner[]>("/team"),
    enabled: Boolean(currentStudio && isOwner),
  });

  const servicesCatalogQuery = useQuery({
    queryKey: ["piercing-services-rules", currentStudio?.studio_id],
    queryFn: () => apiFetch<PiercingServiceItem[]>("/piercing/services"),
    enabled: Boolean(currentStudio && isOwner && hasPiercing),
  });

  const productsCatalogQuery = useQuery({
    queryKey: ["piercing-products-rules", currentStudio?.studio_id],
    queryFn: () => apiFetch<PiercingProductItem[]>("/piercing/products"),
    enabled: Boolean(currentStudio && isOwner && hasPiercing),
  });

  const commissionRulesQuery = useQuery({
    queryKey: [
      "finance-commission-rules",
      currentStudio?.studio_id,
      ruleScopeFilter,
      ruleTargetFilter,
      ruleActiveOnly,
    ],
    queryFn: () => {
      const params = new URLSearchParams();
      if (ruleScopeFilter === "__GLOBAL__") {
        params.set("global_only", "true");
      } else if (ruleScopeFilter) {
        params.set("professional_id", ruleScopeFilter);
      }
      if (ruleTargetFilter) {
        params.set("target_type", ruleTargetFilter);
      }
      if (ruleActiveOnly) {
        params.set("active_only", "true");
      }
      const qs = params.toString();
      return apiFetch<CommissionRuleRecord[]>(
        `/finance/commission-rules${qs ? `?${qs}` : ""}`
      );
    },
    enabled: Boolean(currentStudio && isOwner),
  });

  const previewQuery = useQuery({
    queryKey: [
      "finance-commission-preview",
      currentStudio?.studio_id,
      previewProfId,
      previewItemKind,
      previewItemId,
    ],
    queryFn: () => {
      const params = new URLSearchParams();
      params.set("professional_id", previewProfId);
      params.set("item_kind", previewItemKind);
      if (previewItemKind === "PIERCING_SERVICE") {
        params.set("service_id", previewItemId);
      } else if (previewItemKind === "PIERCING_PRODUCT") {
        params.set("product_id", previewItemId);
      }
      return apiFetch<CommissionResolvePreviewData>(
        `/finance/commission-rules/resolve-preview?${params.toString()}`
      );
    },
    enabled: Boolean(
      currentStudio && isOwner && previewProfId && previewItemId
    ),
  });

  const ownerCommissionsQuery = useQuery({
    queryKey: [
      "finance-commissions",
      currentStudio?.studio_id,
      currentStudio?.role,
      profFilter,
      statusFilter,
      dateFrom,
      dateTo,
    ],
    queryFn: () => {
      const params = new URLSearchParams();
      params.set("date_from", dateFrom);
      params.set("date_to", dateTo);
      if (profFilter) params.set("professional_id", profFilter);
      if (statusFilter) params.set("status", statusFilter);
      return apiFetch<CommissionItemRecord[]>(
        `/finance/commissions?${params.toString()}`
      );
    },
    enabled: Boolean(currentStudio && isOwner),
  });

  const myCommissionsQuery = useQuery({
    queryKey: [
      "finance-my-commissions",
      currentStudio?.studio_id,
      currentStudio?.role,
      dateFrom,
      dateTo,
    ],
    queryFn: () =>
      apiFetch<MyCommissionsSummary>(
        `/finance/my-commissions?date_from=${dateFrom}&date_to=${dateTo}`
      ),
    enabled: Boolean(currentStudio && !isOwner),
  });

  // Inicializa defaults amigáveis no simulador quando dados chegam
  React.useEffect(() => {
    if (!previewProfId && ownerTeamQuery.data && ownerTeamQuery.data.length > 0) {
      const firstActive =
        ownerTeamQuery.data.find((m) => m.is_active && m.role === "PROFESSIONAL") ||
        ownerTeamQuery.data.find((m) => m.is_active);
      if (firstActive) {
        setPreviewProfId(firstActive.user_id);
      }
    }
  }, [ownerTeamQuery.data, previewProfId]);

  React.useEffect(() => {
    if (previewItemKind === "PIERCING_SERVICE") {
      const firstSvc = servicesCatalogQuery.data?.[0]?.id || "";
      setPreviewItemId(firstSvc);
    } else if (previewItemKind === "PIERCING_PRODUCT") {
      const firstProd = productsCatalogQuery.data?.[0]?.id || "";
      setPreviewItemId(firstProd);
    }
  }, [previewItemKind, servicesCatalogQuery.data, productsCatalogQuery.data]);

  // Limpa seleção ao trocar filtros do extrato
  React.useEffect(() => {
    setSelectedIds([]);
  }, [profFilter, statusFilter, dateFrom, dateTo]);

  const ownerItems = ownerCommissionsQuery.data || [];
  const selectedRecords = ownerItems.filter((c) => selectedIds.includes(c.id));
  const selectedProfessionalId =
    selectedRecords[0]?.professional_id || profFilter || "";

  const selectedTotalCents = selectedRecords.reduce(
    (acc, item) => acc + Math.round(Number(item.commission_amount) * 100),
    0
  );

  const hasSelectedPositiveForProf = (profId: string): boolean =>
    selectedRecords.some(
      (c) => c.professional_id === profId && Number(c.commission_amount) > 0
    );

  const toggleSelect = (item: CommissionItemRecord) => {
    if (item.status !== "PENDING") return;
    const isItemNegative = Number(item.commission_amount) < 0;

    setSelectedIds((prev) => {
      const mandatoryNegativeIds = ownerItems
        .filter(
          (c) =>
            c.status === "PENDING" &&
            c.professional_id === item.professional_id &&
            Number(c.commission_amount) < 0
        )
        .map((c) => c.id);

      // Se é um ajuste negativo e já há comissões positivas selecionadas deste profissional, mantém travado
      if (isItemNegative && prev.includes(item.id)) {
        const otherPositivesStillSelected = ownerItems.some(
          (c) =>
            prev.includes(c.id) &&
            c.professional_id === item.professional_id &&
            Number(c.commission_amount) > 0
        );
        if (otherPositivesStillSelected) {
          return prev;
        }
        return prev.filter((id) => id !== item.id);
      }

      if (prev.includes(item.id)) {
        const remaining = prev.filter((id) => id !== item.id);
        const anyPositiveRemaining = ownerItems.some(
          (c) =>
            remaining.includes(c.id) &&
            c.professional_id === item.professional_id &&
            Number(c.commission_amount) > 0
        );
        // Se desmarcou o último item positivo do profissional, limpa os ajustes negativos auto-incluídos
        if (!anyPositiveRemaining) {
          return remaining.filter((id) => !mandatoryNegativeIds.includes(id));
        }
        return remaining;
      }

      const switchingProfessional =
        selectedRecords.length > 0 &&
        selectedRecords[0].professional_id !== item.professional_id;
      const baseSelection = switchingProfessional ? [] : prev;

      const merged = new Set<string>([...baseSelection, item.id]);
      if (!isItemNegative) {
        for (const negId of mandatoryNegativeIds) {
          merged.add(negId);
        }
      }
      return Array.from(merged);
    });
  };

  const selectAllPendingForProf = () => {
    const targetProf =
      profFilter ||
      ownerItems.find((i) => i.status === "PENDING")?.professional_id;
    if (!targetProf) return;
    const ids = ownerItems
      .filter(
        (i) => i.status === "PENDING" && i.professional_id === targetProf
      )
      .map((i) => i.id);
    setSelectedIds(ids);
  };

  const payoutMutation = useMutation({
    mutationFn: () =>
      apiFetch<CommissionPayoutResult>("/finance/commissions/payout", {
        method: "POST",
        body: JSON.stringify({
          professional_id: selectedProfessionalId,
          commission_ids: selectedIds,
          payment_method: payoutMethod,
          notes: payoutNotes.trim() || null,
        }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["finance-commissions"] });
      queryClient.invalidateQueries({ queryKey: ["finance-transactions"] });
      queryClient.invalidateQueries({ queryKey: ["finance-dashboard"] });
      setSelectedIds([]);
      setPayoutNotes("");
      setPayoutError(null);
      setPayoutOpen(false);
    },
    onError: (err) => {
      setPayoutError(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível liquidar o repasse."
      );
    },
  });

  // --- Handlers & Mutations das Regras de Comissão ---
  const openCreateRuleModal = (preselectedProfId?: string) => {
    setEditingRule(null);
    setRuleFormError(null);
    setPctFieldError(null);
    setRuleName("");
    setRuleProfId(preselectedProfId ?? "");
    setRuleTargetType("SERVICE_CATEGORY");
    setRuleServiceCategory("JEWELRY_CHANGE");
    setRuleServiceId(servicesCatalogQuery.data?.[0]?.id || "");
    setRuleProductType("JEWELRY");
    setRuleProductId(productsCatalogQuery.data?.[0]?.id || "");
    setRuleCommissionPct("100.00");
    setRuleIsActive(true);
    setRuleModalOpen(true);
  };

  const openEditRuleModal = (rule: CommissionRuleRecord) => {
    setEditingRule(rule);
    setRuleFormError(null);
    setPctFieldError(null);
    setRuleName(rule.name);
    setRuleProfId(rule.professional_id || "");
    setRuleTargetType(rule.target_type);
    setRuleServiceCategory(rule.service_category || "JEWELRY_CHANGE");
    setRuleServiceId(
      rule.service_id || servicesCatalogQuery.data?.[0]?.id || ""
    );
    setRuleProductType(rule.product_item_type || "JEWELRY");
    setRuleProductId(
      rule.product_id || productsCatalogQuery.data?.[0]?.id || ""
    );
    setRuleCommissionPct(rule.commission_pct);
    setRuleIsActive(rule.is_active);
    setRuleModalOpen(true);
  };

  const saveRuleMutation = useMutation({
    mutationFn: () => {
      const pctNum = parsePctValue(ruleCommissionPct);
      if (pctNum === null) {
        throw new Error("Informe um percentual válido entre 0 e 100.");
      }

      const payload: Record<string, unknown> = {
        name: ruleName.trim(),
        professional_id: ruleProfId || null,
        target_type: ruleTargetType,
        service_id: ruleTargetType === "SERVICE" ? ruleServiceId || null : null,
        service_category:
          ruleTargetType === "SERVICE_CATEGORY" ? ruleServiceCategory : null,
        product_id: ruleTargetType === "PRODUCT" ? ruleProductId || null : null,
        product_item_type:
          ruleTargetType === "PRODUCT_TYPE" ? ruleProductType : null,
        commission_pct: pctNum.toFixed(2),
        is_active: ruleIsActive,
      };

      if (editingRule) {
        return apiFetch<CommissionRuleRecord>(
          `/finance/commission-rules/${editingRule.id}`,
          {
            method: "PATCH",
            body: JSON.stringify(payload),
          }
        );
      }
      return apiFetch<CommissionRuleRecord>("/finance/commission-rules", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["finance-commission-rules"] });
      queryClient.invalidateQueries({
        queryKey: ["finance-commission-preview"],
      });
      setRuleModalOpen(false);
    },
    onError: (err) => {
      setRuleFormError(
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
            ? err.message
            : "Erro ao salvar regra de comissão."
      );
    },
  });

  const toggleRuleActiveMutation = useMutation({
    mutationFn: ({ id, nextActive }: { id: string; nextActive: boolean }) =>
      apiFetch<CommissionRuleRecord>(`/finance/commission-rules/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: nextActive }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["finance-commission-rules"] });
      queryClient.invalidateQueries({
        queryKey: ["finance-commission-preview"],
      });
    },
    onError: (err) => {
      alert(
        err instanceof ApiError
          ? err.detail
          : "Não foi possível alterar o status da regra."
      );
    },
  });

  const deleteRuleMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<void>(`/finance/commission-rules/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["finance-commission-rules"] });
      queryClient.invalidateQueries({
        queryKey: ["finance-commission-preview"],
      });
      setDeletingRule(null);
    },
    onError: (err) => {
      alert(
        err instanceof ApiError ? err.detail : "Erro ao remover regra."
      );
    },
  });

  // =========================================================================
  // VISÃO DO PROFISSIONAL (`Minhas Comissões`)
  // =========================================================================
  if (!isOwner) {
    const summary = myCommissionsQuery.data;
    return (
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Minhas Comissões
          </h1>
          <p className="text-sm text-muted-foreground">
            Acompanhe seus ganhos por perfuração, troca/recolocação e produtos, com transparência da regra aplicada em cada atendimento.
          </p>
        </div>

        <Card className="p-4">
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <Label htmlFor="my-comm-from">De</Label>
              <Input
                id="my-comm-from"
                name="date_from"
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="min-h-[42px] w-40"
              />
            </div>
            <div>
              <Label htmlFor="my-comm-to">Até</Label>
              <Input
                id="my-comm-to"
                name="date_to"
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="min-h-[42px] w-40"
              />
            </div>
          </div>
        </Card>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Card className="p-4">
            <p className="text-xs font-semibold uppercase text-muted-foreground">
              A Receber (Pendente)
            </p>
            <p className="mt-2 text-2xl font-bold text-amber-700">
              {formatCurrencyBRL(summary?.pending_total || "0.00")}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs font-semibold uppercase text-muted-foreground">
              Total Já Pago
            </p>
            <p className="mt-2 text-2xl font-bold text-emerald-700">
              {formatCurrencyBRL(summary?.paid_total || "0.00")}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs font-semibold uppercase text-muted-foreground">
              Estornadas
            </p>
            <p className="mt-2 text-2xl font-bold text-slate-600">
              {formatCurrencyBRL(summary?.reversed_total || "0.00")}
            </p>
          </Card>
        </div>

        <Card className="p-5">
          <div
            tabIndex={0}
            role="region"
            aria-labelledby="my-commissions-caption"
            className="table-wrapper"
          >
            <table
              className="responsive-data-table text-left text-sm"
              style={
                {
                  "--label-2": '"Regra Aplicada"',
                  "--label-3": '"Data"',
                  "--label-4": '"Base / %"',
                  "--label-5": '"Comissão"',
                  "--label-6": '"Status"',
                } as React.CSSProperties
              }
            >
              <caption id="my-commissions-caption" className="sr-only">
                Extrato individual de comissões do profissional
              </caption>
              <thead className="bg-secondary text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="px-3 py-2.5">Item</th>
                  <th className="px-3 py-2.5">Regra Aplicada</th>
                  <th className="px-3 py-2.5">Data</th>
                  <th className="px-3 py-2.5">Base / %</th>
                  <th className="px-3 py-2.5">Comissão</th>
                  <th className="px-3 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody>
                {summary?.items.map((item) => {
                  const dt = formatUtcInStudioTimezone(
                    item.created_at,
                    studioTz
                  );
                  const st = STATUS_BADGE[item.status];
                  return (
                    <tr key={item.id} className="border-b border-border">
                      <th
                        scope="row"
                        className="px-3 py-2.5 font-semibold text-slate-900"
                      >
                        {item.description}
                      </th>
                      <td className="px-3 py-2.5 text-xs text-muted-foreground">
                        {item.commission_rule_label || "Regra padrão do vínculo"}
                      </td>
                      <td className="px-3 py-2.5">{dt.dateLabel}</td>
                      <td className="px-3 py-2.5 text-xs">
                        {formatCurrencyBRL(item.base_amount)} (
                        {item.commission_pct_snapshot}%)
                      </td>
                      <td className="px-3 py-2.5 font-bold">
                        {formatCurrencyBRL(item.commission_amount)}
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge tone={st.tone}>{st.label}</Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {summary?.items.length === 0 && (
              <p className="py-6 text-center text-sm text-muted-foreground">
                Nenhuma comissão registrada no período.
              </p>
            )}
          </div>
        </Card>
      </div>
    );
  }

  // =========================================================================
  // VISÃO DO OWNER (`Extrato & Repasses` + `Regras de Comissão`)
  // =========================================================================
  const totalPendingOwnerCents = ownerItems
    .filter((i) => i.status === "PENDING")
    .reduce((acc, i) => acc + Math.round(Number(i.commission_amount) * 100), 0);

  const parsedFormPct = parsePctValue(ruleCommissionPct);
  const effectiveProfPct = parsedFormPct !== null ? parsedFormPct : 0;
  const effectiveStudioPct = Math.max(
    0,
    Math.round((100 - effectiveProfPct) * 100) / 100
  );

  const statementTabContent = (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          Selecione itens pendentes de um profissional para liquidar em lote único no livro-caixa.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={selectAllPendingForProf}
          >
            Selecionar pendentes do profissional
          </Button>
          <Button
            disabled={selectedIds.length === 0 || selectedTotalCents <= 0}
            onClick={() => {
              setPayoutError(null);
              setPayoutOpen(true);
            }}
          >
            <DollarSign className="h-4 w-4" aria-hidden="true" />
            Registrar Repasse (
            {formatCurrencyBRL((selectedTotalCents / 100).toFixed(2))})
          </Button>
        </div>
      </div>

      <search aria-label="Filtrar extrato de comissões">
        <Card className="p-4">
          <form
            onSubmit={(e) => e.preventDefault()}
            className="flex flex-wrap items-end justify-between gap-3"
          >
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <Label htmlFor="comm-prof">Profissional</Label>
                <select
                  id="comm-prof"
                  name="professional_id"
                  value={profFilter}
                  onChange={(e) => setProfFilter(e.target.value)}
                  className="flex min-h-[42px] rounded-md border border-input bg-card px-3 text-sm"
                >
                  <option value="">Todos os profissionais</option>
                  {directoryQuery.data?.map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.name} ({m.role})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <Label htmlFor="comm-status">Status</Label>
                <select
                  id="comm-status"
                  name="status"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="flex min-h-[42px] rounded-md border border-input bg-card px-3 text-sm"
                >
                  <option value="">Todos</option>
                  <option value="PENDING">Pendentes</option>
                  <option value="PAID">Pagas</option>
                  <option value="REVERSED">Estornadas</option>
                </select>
              </div>

              <div>
                <Label htmlFor="comm-from">De</Label>
                <Input
                  id="comm-from"
                  name="date_from"
                  type="date"
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                  className="min-h-[42px] w-40"
                />
              </div>

              <div>
                <Label htmlFor="comm-to">Até</Label>
                <Input
                  id="comm-to"
                  name="date_to"
                  type="date"
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                  className="min-h-[42px] w-40"
                />
              </div>
            </div>

            <div className="text-right text-xs text-muted-foreground">
              Total pendente listado:{" "}
              <strong className="text-sm text-amber-800">
                {formatCurrencyBRL((totalPendingOwnerCents / 100).toFixed(2))}
              </strong>
            </div>
          </form>
        </Card>
      </search>

      <Card className="p-5">
        <div
          tabIndex={0}
          role="region"
          aria-labelledby="owner-commissions-caption"
          className="table-wrapper"
        >
          <table
            className="responsive-data-table text-left text-sm"
            style={
              {
                "--label-2": '"Profissional"',
                "--label-3": '"Regra Aplicada"',
                "--label-4": '"Data"',
                "--label-5": '"Base / %"',
                "--label-6": '"Valor"',
                "--label-7": '"Status"',
              } as React.CSSProperties
            }
          >
            <caption id="owner-commissions-caption" className="sr-only">
              Extrato consolidado de comissões da equipe
            </caption>
            <thead className="bg-secondary text-xs uppercase text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5">Item / Seleção</th>
                <th className="px-3 py-2.5">Profissional</th>
                <th className="px-3 py-2.5">Regra Aplicada</th>
                <th className="px-3 py-2.5">Data</th>
                <th className="px-3 py-2.5">Base / %</th>
                <th className="px-3 py-2.5">Comissão</th>
                <th className="px-3 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody>
              {ownerItems.map((item) => {
                const dt = formatUtcInStudioTimezone(item.created_at, studioTz);
                const st = STATUS_BADGE[item.status];
                const checked = selectedIds.includes(item.id);
                const isNegative = Number(item.commission_amount) < 0;

                return (
                  <tr key={item.id} className="border-b border-border">
                    <th
                      scope="row"
                      className="px-3 py-2.5 font-semibold text-slate-900"
                    >
                      <div className="flex items-center gap-2.5">
                        {item.status === "PENDING" ? (
                          <>
                            <input
                              id={`chk-comm-${item.id}`}
                              type="checkbox"
                              checked={checked}
                              disabled={
                                isNegative &&
                                checked &&
                                hasSelectedPositiveForProf(item.professional_id)
                              }
                              title={
                                isNegative &&
                                checked &&
                                hasSelectedPositiveForProf(item.professional_id)
                                  ? "Ajuste compensatório negativo obrigatório ao liquidar comissões deste profissional"
                                  : undefined
                              }
                              onChange={() => toggleSelect(item)}
                              className="h-4 w-4 rounded border-input disabled:cursor-not-allowed disabled:opacity-70"
                            />
                            <label
                              htmlFor={`chk-comm-${item.id}`}
                              className="cursor-pointer"
                            >
                              {item.description}
                              {isNegative && (
                                <span className="ml-1.5 text-[11px] font-normal text-red-700">
                                  (compensação obrigatória)
                                </span>
                              )}
                            </label>
                          </>
                        ) : (
                          <>
                            <CheckCircle2
                              className="h-4 w-4 text-slate-400"
                              aria-hidden="true"
                            />
                            <span>{item.description}</span>
                          </>
                        )}
                      </div>
                    </th>
                    <td className="px-3 py-2.5">{item.professional_name}</td>
                    <td className="px-3 py-2.5 text-xs text-muted-foreground">
                      {item.commission_rule_label || "Padrão do vínculo"}
                    </td>
                    <td className="px-3 py-2.5">{dt.dateLabel}</td>
                    <td className="px-3 py-2.5 text-xs">
                      {formatCurrencyBRL(item.base_amount)} (
                      {item.commission_pct_snapshot}%)
                    </td>
                    <td
                      className={`px-3 py-2.5 font-bold ${
                        isNegative ? "text-red-700" : "text-slate-900"
                      }`}
                    >
                      {formatCurrencyBRL(item.commission_amount)}
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge tone={st.tone}>{st.label}</Badge>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          {ownerItems.length === 0 && (
            <p className="py-6 text-center text-sm text-muted-foreground">
              Nenhuma comissão encontrada com os filtros selecionados.
            </p>
          )}
        </div>
      </Card>
    </div>
  );

  const rulesList = commissionRulesQuery.data || [];

  const rulesTabContent = (
    <div className="space-y-6">
      {/* 1. Cabeçalho de ação rápida + Precedência */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">
            Regras Personalizadas por Categoria, Serviço e Produto
          </h2>
          <p className="text-xs text-muted-foreground">
            Ordem automática de prioridade: 1º Profissional + Item específico → 2º Profissional + Categoria/Tipo → 3º Estúdio + Item → 4º Estúdio + Categoria/Tipo → 5º Padrão do vínculo na Equipe.
          </p>
        </div>
        <Button onClick={() => openCreateRuleModal(ruleScopeFilter && ruleScopeFilter !== "__GLOBAL__" ? ruleScopeFilter : "")}>
          <Plus className="h-4 w-4" aria-hidden="true" />
          Nova Regra de Comissão
        </Button>
      </div>

      {/* 2. Resumo das Regras Padrão da Equipe (Fallback) */}
      <Card className="p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              Resumo das Regras Padrão da Equipe (Fallback Geral)
            </h3>
            <p className="text-xs text-muted-foreground">
              Aplicadas automaticamente quando nenhuma regra personalizada acima corresponder ao item vendido.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {ownerTeamQuery.data
            ?.filter((m) => m.is_active)
            .map((member) => {
              const svcProf = Number(member.commission_service_pct);
              const svcStudio = Math.max(0, 100 - svcProf);
              const prodProf = Number(member.commission_product_pct);
              const prodStudio = Math.max(0, 100 - prodProf);

              return (
                <div
                  key={member.membership_id}
                  className="flex flex-col justify-between gap-3 rounded-lg border border-border bg-secondary/40 p-3.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-semibold text-sm text-slate-900">
                        {member.name}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {member.role}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => openCreateRuleModal(member.user_id)}
                    >
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      Exceção
                    </Button>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-md bg-card p-2 border border-border">
                      <span className="block text-muted-foreground">
                        Serviço padrão
                      </span>
                      <strong className="text-slate-900">
                        {formatPctDisplay(svcProf)} prof.
                      </strong>{" "}
                      <span className="text-muted-foreground">
                        / {formatPctDisplay(svcStudio)} estúdio
                      </span>
                    </div>
                    <div className="rounded-md bg-card p-2 border border-border">
                      <span className="block text-muted-foreground">
                        Joia / Produto
                      </span>
                      <strong className="text-slate-900">
                        {formatPctDisplay(prodProf)} prof.
                      </strong>{" "}
                      <span className="text-muted-foreground">
                        / {formatPctDisplay(prodStudio)} estúdio
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}
        </div>
      </Card>

      {/* 3. Simulador Rápido de Divisão (`resolve-preview`) */}
      {hasPiercing && (
        <Card className="p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-amber-600" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-slate-900">
              Simulador Instantâneo de Divisão (Conferência do Estúdio)
            </h3>
          </div>

          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <Label htmlFor="sim-prof">Profissional</Label>
              <select
                id="sim-prof"
                value={previewProfId}
                onChange={(e) => setPreviewProfId(e.target.value)}
                className="flex min-h-[44px] w-full rounded-md border border-input bg-card px-3 text-sm"
              >
                <option value="">Selecione...</option>
                {ownerTeamQuery.data
                  ?.filter((m) => m.is_active)
                  .map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.name}
                    </option>
                  ))}
              </select>
            </div>

            <div>
              <Label htmlFor="sim-kind">Tipo de Item</Label>
              <select
                id="sim-kind"
                value={previewItemKind}
                onChange={(e) =>
                  setPreviewItemKind(e.target.value as SaleItemKind)
                }
                className="flex min-h-[44px] w-full rounded-md border border-input bg-card px-3 text-sm"
              >
                <option value="PIERCING_SERVICE">Serviço do Catálogo</option>
                <option value="PIERCING_PRODUCT">Joia / Produto</option>
              </select>
            </div>

            <div>
              <Label htmlFor="sim-item">Item Simulado</Label>
              <select
                id="sim-item"
                value={previewItemId}
                onChange={(e) => setPreviewItemId(e.target.value)}
                className="flex min-h-[44px] w-full rounded-md border border-input bg-card px-3 text-sm"
              >
                <option value="">Selecione o item...</option>
                {previewItemKind === "PIERCING_SERVICE"
                  ? servicesCatalogQuery.data?.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name} ({formatCurrencyBRL(s.base_price)})
                      </option>
                    ))
                  : productsCatalogQuery.data?.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({formatCurrencyBRL(p.sale_price)})
                      </option>
                    ))}
              </select>
            </div>
          </div>

          {previewQuery.data && (
            <div
              role="status"
              aria-live="polite"
              className="flex flex-col gap-2 rounded-lg border border-border bg-secondary/50 p-3.5 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="text-xs">
                <span className="font-semibold text-slate-900">
                  Regra vencedora:{" "}
                </span>
                <span className="text-muted-foreground">
                  {previewQuery.data.rule_label}
                </span>
              </div>
              <div className="flex items-center gap-2 text-xs font-bold">
                <Badge tone="info">
                  Profissional: {previewQuery.data.commission_pct}%
                </Badge>
                <Badge tone="success">
                  Estúdio: {previewQuery.data.studio_pct}%
                </Badge>
              </div>
            </div>
          )}
        </Card>
      )}

      {/* 4. Filtros & Tabela de Regras Personalizadas Salvas */}
      <search aria-label="Filtrar regras personalizadas salvas">
        <Card className="p-4">
          <form
            onSubmit={(e) => e.preventDefault()}
            className="flex flex-wrap items-end gap-3"
          >
            <div>
              <Label htmlFor="filter-rule-scope">Escopo / Profissional</Label>
              <select
                id="filter-rule-scope"
                name="scope"
                value={ruleScopeFilter}
                onChange={(e) => setRuleScopeFilter(e.target.value)}
                className="flex min-h-[44px] rounded-md border border-input bg-card px-3 text-sm"
              >
                <option value="">Todas as regras (Estúdio + Equipe)</option>
                <option value="__GLOBAL__">
                  Apenas Padrão Global do Estúdio
                </option>
                {ownerTeamQuery.data?.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    Apenas {m.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <Label htmlFor="filter-rule-target">Aplicada em</Label>
              <select
                id="filter-rule-target"
                name="target_type"
                value={ruleTargetFilter}
                onChange={(e) => setRuleTargetFilter(e.target.value)}
                className="flex min-h-[44px] rounded-md border border-input bg-card px-3 text-sm"
              >
                <option value="">Todos os alvos</option>
                {TARGET_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex min-h-[44px] items-center gap-2 px-1">
              <input
                id="filter-rule-active"
                name="active_only"
                type="checkbox"
                checked={ruleActiveOnly}
                onChange={(e) => setRuleActiveOnly(e.target.checked)}
                className="h-4 w-4"
              />
              <label
                htmlFor="filter-rule-active"
                className="text-sm font-medium text-foreground"
              >
                Somente regras ativas
              </label>
            </div>
          </form>
        </Card>
      </search>

      <Card className="p-5">
        <div
          tabIndex={0}
          role="region"
          aria-labelledby="saved-rules-caption"
          className="table-wrapper"
        >
          <table
            className="responsive-data-table text-left text-sm"
            style={
              {
                "--label-2": '"Profissional"',
                "--label-3": '"Alvo"',
                "--label-4": '"Divisão (%)"',
                "--label-5": '"Status"',
                "--label-6": '"Ações"',
              } as React.CSSProperties
            }
          >
            <caption id="saved-rules-caption" className="sr-only">
              Regras de comissão personalizadas cadastradas no estúdio
            </caption>
            <thead className="bg-secondary text-xs uppercase text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5">Regra</th>
                <th className="px-3 py-2.5">Profissional / Escopo</th>
                <th className="px-3 py-2.5">Aplicar em</th>
                <th className="px-3 py-2.5">Divisão (Prof. / Estúdio)</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5 text-right">Ações</th>
              </tr>
            </thead>
            <tbody>
              {rulesList.map((rule) => (
                <tr key={rule.id} className="border-b border-border">
                  <th
                    scope="row"
                    className="px-3 py-3 font-semibold text-slate-900"
                  >
                    {rule.name}
                  </th>
                  <td className="px-3 py-3">
                    {rule.professional_name ? (
                      <Badge tone="info">{rule.professional_name}</Badge>
                    ) : (
                      <Badge tone="neutral">Todos (Padrão do Estúdio)</Badge>
                    )}
                  </td>
                  <td className="px-3 py-3 text-xs font-medium text-slate-800">
                    {rule.target_display_label}
                  </td>
                  <td className="px-3 py-3">
                    <div className="space-y-1">
                      <div className="text-xs font-semibold text-slate-900">
                        {rule.commission_pct}% Prof.{" "}
                        <span className="text-muted-foreground">
                          / {rule.studio_pct}% Estúdio
                        </span>
                      </div>
                      <div
                        aria-hidden="true"
                        className="flex h-1.5 w-32 overflow-hidden rounded-full bg-secondary"
                      >
                        <div
                          className="bg-primary transition-all"
                          style={{
                            width: `${Math.min(
                              100,
                              Math.max(0, Number(rule.commission_pct))
                            )}%`,
                          }}
                        />
                      </div>
                    </div>
                  </td>
                  <td className="px-3 py-3">
                    <button
                      type="button"
                      aria-pressed={rule.is_active}
                      disabled={toggleRuleActiveMutation.isPending}
                      onClick={() =>
                        toggleRuleActiveMutation.mutate({
                          id: rule.id,
                          nextActive: !rule.is_active,
                        })
                      }
                      className="inline-flex min-h-[38px] items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1 text-xs font-semibold hover:bg-secondary focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                    >
                      {rule.is_active ? (
                        <>
                          <PlayCircle
                            className="h-3.5 w-3.5 text-emerald-600"
                            aria-hidden="true"
                          />
                          <span>Ativa</span>
                        </>
                      ) : (
                        <>
                          <PauseCircle
                            className="h-3.5 w-3.5 text-slate-500"
                            aria-hidden="true"
                          />
                          <span>Pausada</span>
                        </>
                      )}
                    </button>
                  </td>
                  <td className="px-3 py-3 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => openEditRuleModal(rule)}
                      >
                        <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                        Editar
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setDeletingRule(rule)}
                        aria-label={`Excluir regra ${rule.name}`}
                      >
                        <Trash2
                          className="h-3.5 w-3.5 text-red-600"
                          aria-hidden="true"
                        />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {rulesList.length === 0 && (
            <div className="py-8 text-center space-y-2">
              <p className="text-sm text-muted-foreground">
                Nenhuma regra personalizada cadastrada para este filtro.
              </p>
              <p className="text-xs text-muted-foreground">
                Exemplo: cadastre &ldquo;Troca de joia 100% Profissional&rdquo; ou &ldquo;Joias 0% Profissional (100% Estúdio)&rdquo;.
              </p>
            </div>
          )}
        </div>
      </Card>
    </div>
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">
          Gestão, Regras &amp; Repasse de Comissões
        </h1>
        <p className="text-sm text-muted-foreground">
          Motor flexível de divisão por profissional, categoria de serviço e produto, com histórico congelado por venda.
        </p>
      </div>

      <AccessibleTabs
        ariaLabel="Seções de comissões do estúdio"
        activeTabId={activeTab}
        onTabChange={handleTabChange}
        tabs={[
          {
            id: "statement",
            label: "Extrato & Repasses",
            content: statementTabContent,
          },
          {
            id: "rules",
            label: `Regras de Comissão (${rulesList.length})`,
            content: rulesTabContent,
          },
        ]}
      />

      {/* Modal de Repasse em Lote */}
      <ModalDialog
        open={payoutOpen}
        onClose={() => setPayoutOpen(false)}
        title="Confirmar Repasse de Comissões"
        description={`Profissional: ${
          selectedRecords[0]?.professional_name || ""
        } • ${selectedIds.length} item(ns) selecionado(s).`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            payoutMutation.mutate();
          }}
          className="space-y-4"
        >
          {payoutError && (
            <div
              role="alert"
              className="rounded-md bg-red-50 p-3 text-sm text-red-900"
            >
              {payoutError}
            </div>
          )}

          <div className="rounded-lg bg-slate-900 p-4 text-white">
            <p className="text-xs uppercase text-slate-300">
              Valor Líquido do Repasse (EXPENSE / COMMISSION_PAYOUT)
            </p>
            <p className="mt-1 text-2xl font-bold">
              {formatCurrencyBRL((selectedTotalCents / 100).toFixed(2))}
            </p>
          </div>

          <div>
            <Label htmlFor="payout-method">Meio de Pagamento *</Label>
            <select
              id="payout-method"
              name="payment_method"
              value={payoutMethod}
              onChange={(e) =>
                setPayoutMethod(e.target.value as PaymentMethodCode)
              }
              className="flex min-h-[46px] w-full rounded-md border border-input bg-card px-3 text-sm"
            >
              <option value="PIX">PIX</option>
              <option value="CASH">Dinheiro</option>
              <option value="DEBIT_CARD">Transferência / Débito</option>
            </select>
          </div>

          <div>
            <Label htmlFor="payout-notes">Observações</Label>
            <Input
              id="payout-notes"
              name="notes"
              value={payoutNotes}
              onChange={(e) => setPayoutNotes(e.target.value)}
              placeholder="Ex.: Fechamento quinzenal"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" onClick={() => setPayoutOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={payoutMutation.isPending}>
              {payoutMutation.isPending
                ? "Liquidando..."
                : "Confirmar Pagamento"}
            </Button>
          </div>
        </form>
      </ModalDialog>

      {/* Modal Criar / Editar Regra de Comissão */}
      <ModalDialog
        open={ruleModalOpen}
        onClose={() => setRuleModalOpen(false)}
        title={
          editingRule
            ? `Editar Regra: ${editingRule.name}`
            : "Nova Regra de Comissão"
        }
        description="Alterar ou criar uma regra vale para as próximas vendas sem modificar comissões passadas."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const check = parsePctValue(ruleCommissionPct);
            if (check === null) {
              setPctFieldError(
                "Informe um percentual entre 0% e 100% (ex.: 0, 50 ou 100)."
              );
              return;
            }
            saveRuleMutation.mutate();
          }}
          className="space-y-4"
        >
          {ruleFormError && (
            <div
              role="alert"
              className="rounded-md bg-red-50 p-3 text-sm text-red-900"
            >
              {ruleFormError}
            </div>
          )}

          <div>
            <Label htmlFor="rule-name">Nome de Identificação da Regra *</Label>
            <Input
              id="rule-name"
              name="name"
              required
              minLength={2}
              maxLength={120}
              value={ruleName}
              onChange={(e) => {
                setRuleFormError(null);
                setRuleName(e.target.value);
              }}
              placeholder="Ex.: Troca de joia 100% Isabela"
            />
          </div>

          <div>
            <Label htmlFor="rule-prof">Profissional *</Label>
            <select
              id="rule-prof"
              name="professional_id"
              value={ruleProfId}
              onChange={(e) => setRuleProfId(e.target.value)}
              className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
            >
              <option value="">
                Todos os profissionais (Padrão Global do Estúdio)
              </option>
              {ownerTeamQuery.data
                ?.filter((m) => m.is_active)
                .map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.name} ({m.role})
                  </option>
                ))}
            </select>
          </div>

          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">
              Aplicar em *
            </legend>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {TARGET_TYPE_OPTIONS.map((opt) => (
                <div
                  key={opt.value}
                  className="flex min-h-[52px] items-start gap-2.5 rounded-md border border-border px-3 py-2.5 text-sm"
                >
                  <input
                    id={`rule-target-${opt.value}`}
                    type="radio"
                    name="target_type"
                    value={opt.value}
                    checked={ruleTargetType === opt.value}
                    onChange={() => setRuleTargetType(opt.value)}
                    className="mt-1 h-4 w-4 shrink-0"
                  />
                  <label
                    htmlFor={`rule-target-${opt.value}`}
                    className="w-full cursor-pointer"
                  >
                    <span className="block font-medium text-foreground">
                      {opt.label}
                    </span>
                    <span className="block text-xs text-muted-foreground">
                      {opt.helper}
                    </span>
                  </label>
                </div>
              ))}
            </div>
          </fieldset>

          {ruleTargetType === "SERVICE_CATEGORY" && (
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium text-foreground">
                Categoria de Serviço *
              </legend>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {SERVICE_CATEGORY_OPTIONS.map((cat) => (
                  <div
                    key={cat.value}
                    className="flex min-h-[46px] items-center gap-2.5 rounded-md border border-border px-3 py-2 text-sm"
                  >
                    <input
                      id={`rule-svc-cat-${cat.value}`}
                      type="radio"
                      name="service_category"
                      value={cat.value}
                      checked={ruleServiceCategory === cat.value}
                      onChange={() => setRuleServiceCategory(cat.value)}
                      className="h-4 w-4 shrink-0"
                    />
                    <label
                      htmlFor={`rule-svc-cat-${cat.value}`}
                      className="w-full cursor-pointer font-medium text-foreground"
                    >
                      {cat.label}
                    </label>
                  </div>
                ))}
              </div>
            </fieldset>
          )}

          {ruleTargetType === "SERVICE" && (
            <div>
              <Label htmlFor="rule-service-id">Serviço Específico *</Label>
              <select
                id="rule-service-id"
                name="service_id"
                required
                value={ruleServiceId}
                onChange={(e) => setRuleServiceId(e.target.value)}
                className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
              >
                <option value="">Selecione um serviço...</option>
                {servicesCatalogQuery.data?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} — {formatCurrencyBRL(s.base_price)}
                  </option>
                ))}
              </select>
            </div>
          )}

          {ruleTargetType === "PRODUCT_TYPE" && (
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium text-foreground">
                Tipo de Produto *
              </legend>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {PRODUCT_TYPE_OPTIONS.map((pt) => (
                  <div
                    key={pt.value}
                    className="flex min-h-[46px] items-center gap-2.5 rounded-md border border-border px-3 py-2 text-sm"
                  >
                    <input
                      id={`rule-prod-type-${pt.value}`}
                      type="radio"
                      name="product_item_type"
                      value={pt.value}
                      checked={ruleProductType === pt.value}
                      onChange={() => setRuleProductType(pt.value)}
                      className="h-4 w-4 shrink-0"
                    />
                    <label
                      htmlFor={`rule-prod-type-${pt.value}`}
                      className="w-full cursor-pointer font-medium text-foreground"
                    >
                      {pt.label}
                    </label>
                  </div>
                ))}
              </div>
            </fieldset>
          )}

          {ruleTargetType === "PRODUCT" && (
            <div>
              <Label htmlFor="rule-product-id">Produto Específico *</Label>
              <select
                id="rule-product-id"
                name="product_id"
                required
                value={ruleProductId}
                onChange={(e) => setRuleProductId(e.target.value)}
                className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
              >
                <option value="">Selecione um produto...</option>
                {productsCatalogQuery.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} — {formatCurrencyBRL(p.sale_price)}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Divisão Visual em Tempo Real */}
          <div className="space-y-2 rounded-lg border border-border bg-secondary/40 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Label htmlFor="rule-pct" className="mb-0">
                % Profissional (0 a 100) *
              </Label>
              <div className="flex flex-wrap gap-1.5">
                {[
                  { label: "0% (Estúdio)", val: "0.00" },
                  { label: "40%", val: "40.00" },
                  { label: "50% (Meio a Meio)", val: "50.00" },
                  { label: "100% (Profissional)", val: "100.00" },
                ].map((preset) => (
                  <button
                    key={preset.val}
                    type="button"
                    onClick={() => {
                      setPctFieldError(null);
                      setRuleCommissionPct(preset.val);
                    }}
                    className="rounded-md border border-border bg-card px-2.5 py-1 text-xs font-semibold hover:bg-secondary focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 sm:items-center">
              <div>
                <Input
                  id="rule-pct"
                  name="commission_pct"
                  type="text"
                  inputMode="decimal"
                  required
                  aria-invalid={Boolean(pctFieldError)}
                  aria-describedby={pctFieldError ? "rule-pct-err" : undefined}
                  value={ruleCommissionPct}
                  onChange={(e) => {
                    if (pctFieldError) setPctFieldError(null);
                    setRuleCommissionPct(e.target.value);
                  }}
                  onBlur={() => {
                    if (parsePctValue(ruleCommissionPct) === null) {
                      setPctFieldError(
                        "Informe um número entre 0 e 100."
                      );
                    }
                  }}
                />
                {pctFieldError && (
                  <p
                    id="rule-pct-err"
                    role="alert"
                    className="mt-1 text-xs font-medium text-red-700"
                  >
                    {pctFieldError}
                  </p>
                )}
              </div>

              <div className="rounded-md border border-border bg-card p-3 text-xs space-y-1.5">
                <div className="flex items-center justify-between font-semibold">
                  <span className="text-slate-900">
                    Profissional: {formatPctDisplay(effectiveProfPct)}
                  </span>
                  <span className="text-emerald-800">
                    % Estúdio: {formatPctDisplay(effectiveStudioPct)}
                  </span>
                </div>
                <div
                  aria-hidden="true"
                  className="flex h-2 w-full overflow-hidden rounded-full bg-emerald-200"
                >
                  <div
                    className="bg-primary transition-all"
                    style={{ width: `${effectiveProfPct}%` }}
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <input
              id="rule-is-active"
              name="is_active"
              type="checkbox"
              checked={ruleIsActive}
              onChange={(e) => setRuleIsActive(e.target.checked)}
              className="h-4 w-4"
            />
            <label
              htmlFor="rule-is-active"
              className="text-sm font-medium text-foreground"
            >
              Regra ativa imediatamente para novas vendas no PDV
            </label>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" onClick={() => setRuleModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={saveRuleMutation.isPending}>
              {saveRuleMutation.isPending ? "Salvando..." : "Salvar regra"}
            </Button>
          </div>
        </form>
      </ModalDialog>

      {/* Modal de Confirmação de Exclusão da Regra */}
      <ModalDialog
        open={Boolean(deletingRule)}
        onClose={() => setDeletingRule(null)}
        title="Excluir regra de comissão?"
        description={
          deletingRule
            ? `A regra "${deletingRule.name}" será desativada e arquivada. Todas as vendas anteriores permanecem com seus valores congelados.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button
            variant="outline"
            autoFocus
            onClick={() => setDeletingRule(null)}
          >
            Cancelar
          </Button>
          <Button
            variant="destructive"
            disabled={deleteRuleMutation.isPending}
            onClick={() => {
              if (deletingRule) {
                deleteRuleMutation.mutate(deletingRule.id);
              }
            }}
          >
            {deleteRuleMutation.isPending ? "Excluindo..." : "Excluir regra"}
          </Button>
        </div>
      </ModalDialog>
    </div>
  );
}
