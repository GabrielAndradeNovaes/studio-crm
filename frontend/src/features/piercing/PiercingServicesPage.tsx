import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CalendarClock,
  Clock,
  Pencil,
  Plus,
  Search,
  Tag,
  Trash2,
} from "lucide-react";
import { Badge, Button, Card, Input, Label } from "@/components/ui/primitives";
import { ModalDialog } from "@/components/ui/ModalDialog";
import { useAuth } from "@/features/auth/AuthContext";
import { ApiError, apiFetch } from "@/lib/api";
import { formatCurrencyBRL } from "@/lib/dates";
import {
  BODY_REGION_OPTIONS,
  getBodyRegionLabel,
  type BodyRegion,
  type PiercingServiceCategory,
  type PiercingServiceItem,
} from "@/lib/types";

const COMMON_ANATOMICAL_SITES = [
  "Helix",
  "Conch",
  "Tragus",
  "Daith",
  "Rook",
  "Flat / Scapha",
  "Lóbulo",
  "Septo",
  "Nostril (Aba Nasal)",
  "Sobrancelha",
  "Labret / Lábio",
  "Língua",
  "Umbigo",
  "Mamilo",
  "Microdermal",
  "Geral / Qualquer Local",
];

export const SERVICE_CATEGORY_OPTIONS: Array<{
  value: PiercingServiceCategory;
  label: string;
  tone: "info" | "warning" | "success" | "neutral";
}> = [
  { value: "PIERCING", label: "Perfuração", tone: "info" },
  { value: "JEWELRY_CHANGE", label: "Troca de Joia", tone: "warning" },
  { value: "REINSERTION", label: "Recolocação / Pós-Exame", tone: "success" },
  { value: "DOWNSIZE", label: "Downsize", tone: "neutral" },
  { value: "OTHER", label: "Outro", tone: "neutral" },
];

function getServiceCategoryMeta(category: PiercingServiceCategory) {
  return (
    SERVICE_CATEGORY_OPTIONS.find((opt) => opt.value === category) ||
    SERVICE_CATEGORY_OPTIONS[0]
  );
}

export function PiercingServicesPage() {
  const { currentStudio } = useAuth();
  const queryClient = useQueryClient();
  const isOwner = currentStudio?.role === "OWNER";

  const [searchTerm, setSearchTerm] = React.useState("");
  const [siteFilter, setSiteFilter] = React.useState("");
  const [categoryFilter, setCategoryFilter] = React.useState("");
  const [regionFilter, setRegionFilter] = React.useState("");

  const [modalOpen, setModalOpen] = React.useState(false);
  const [editing, setEditing] = React.useState<PiercingServiceItem | null>(null);
  const [deletingSvc, setDeletingSvc] =
    React.useState<PiercingServiceItem | null>(null);
  const [formError, setFormError] = React.useState<string | null>(null);

  const [name, setName] = React.useState("");
  const [serviceCategory, setServiceCategory] =
    React.useState<PiercingServiceCategory>("PIERCING");
  const [anatomicalSite, setAnatomicalSite] = React.useState("Helix");
  const [bodyRegion, setBodyRegion] = React.useState<BodyRegion | "">("EAR");
  const [durationMinutes, setDurationMinutes] = React.useState("30");
  const [basePrice, setBasePrice] = React.useState("100.00");
  const [enableDownsize, setEnableDownsize] = React.useState(true);
  const [returnDays, setReturnDays] = React.useState("35");
  const [aftercare, setAftercare] = React.useState("");
  const [isActive, setIsActive] = React.useState(true);

  const servicesQuery = useQuery({
    queryKey: [
      "piercing-services",
      currentStudio?.studio_id,
      currentStudio?.role,
      searchTerm,
      siteFilter,
      categoryFilter,
      regionFilter,
    ],
    queryFn: () => {
      const params = new URLSearchParams();
      if (searchTerm.trim()) params.set("q", searchTerm.trim());
      if (siteFilter) params.set("anatomical_site", siteFilter);
      if (categoryFilter) params.set("service_category", categoryFilter);
      if (regionFilter) params.set("body_region", regionFilter);
      const qs = params.toString();
      return apiFetch<PiercingServiceItem[]>(
        `/piercing/services${qs ? `?${qs}` : ""}`
      );
    },
    enabled: Boolean(currentStudio),
  });

  const openCreate = () => {
    setEditing(null);
    setName("");
    setServiceCategory("PIERCING");
    setAnatomicalSite("Helix");
    setBodyRegion("EAR");
    setDurationMinutes("30");
    setBasePrice("100.00");
    setEnableDownsize(true);
    setReturnDays("35");
    setAftercare("");
    setIsActive(true);
    setFormError(null);
    setModalOpen(true);
  };

  const openEdit = (svc: PiercingServiceItem) => {
    setEditing(svc);
    setName(svc.name);
    setServiceCategory(svc.service_category || "PIERCING");
    setAnatomicalSite(svc.anatomical_site);
    setBodyRegion(svc.body_region || "");
    setDurationMinutes(String(svc.duration_minutes));
    setBasePrice(svc.base_price);
    const hasDownsize =
      svc.return_days_downsize !== null && svc.return_days_downsize > 0;
    setEnableDownsize(hasDownsize);
    setReturnDays(hasDownsize ? String(svc.return_days_downsize) : "");
    setAftercare(svc.aftercare_instructions || "");
    setIsActive(svc.is_active);
    setFormError(null);
    setModalOpen(true);
  };

  const handleCategoryChange = (nextCategory: PiercingServiceCategory) => {
    setServiceCategory(nextCategory);
    if (!editing) {
      if (nextCategory === "PIERCING") {
        setEnableDownsize(true);
        if (!returnDays.trim()) {
          setReturnDays("35");
        }
      } else {
        setEnableDownsize(false);
        setReturnDays("");
      }
    }
  };

  const saveMutation = useMutation({
    mutationFn: () => {
      const parsedDays =
        enableDownsize && returnDays.trim() ? Number(returnDays) : null;
      const payload = {
        name: name.trim(),
        service_category: serviceCategory,
        anatomical_site: anatomicalSite.trim(),
        body_region: bodyRegion || null,
        duration_minutes: Number(durationMinutes),
        base_price: basePrice.replace(",", "."),
        return_days_downsize:
          parsedDays !== null && parsedDays > 0 ? parsedDays : null,
        aftercare_instructions: aftercare.trim() || null,
        is_active: isActive,
      };
      if (editing) {
        return apiFetch<PiercingServiceItem>(`/piercing/services/${editing.id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
      }
      return apiFetch<PiercingServiceItem>("/piercing/services", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["piercing-services"] });
      queryClient.invalidateQueries({ queryKey: ["piercing-services-pos"] });
      setModalOpen(false);
    },
    onError: (err) => {
      setFormError(
        err instanceof ApiError ? err.detail : "Erro ao salvar serviço."
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<void>(`/piercing/services/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["piercing-services"] });
      queryClient.invalidateQueries({ queryKey: ["piercing-services-pos"] });
      setDeletingSvc(null);
    },
    onError: (err) => {
      alert(err instanceof ApiError ? err.detail : "Erro ao remover serviço.");
    },
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            Catálogo de Serviços &amp; Perfurações
          </h1>
          <p className="text-sm text-muted-foreground">
            Perfurações, trocas de joia, recolocações pós-exame e retornos de downsize com comissionamento por categoria.
          </p>
        </div>

        {isOwner && (
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            Novo Serviço
          </Button>
        )}
      </div>

      <search aria-label="Filtrar catálogo de serviços">
        <Card className="p-4">
          <form
            onSubmit={(e) => e.preventDefault()}
            className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
          >
            <div className="relative">
              <Label htmlFor="svc-search" className="sr-only">
                Buscar serviço
              </Label>
              <Search
                className="pointer-events-none absolute left-3 top-3.5 h-4 w-4 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                id="svc-search"
                name="q"
                type="search"
                enterKeyHint="search"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Buscar por nome ou local..."
                className="pl-9"
              />
            </div>

            <div>
              <Label htmlFor="svc-cat-filter" className="sr-only">
                Filtrar por categoria do serviço
              </Label>
              <select
                id="svc-cat-filter"
                name="service_category"
                value={categoryFilter}
                onChange={(e) => setCategoryFilter(e.target.value)}
                className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
              >
                <option value="">Todas as categorias</option>
                {SERVICE_CATEGORY_OPTIONS.map((cat) => (
                  <option key={cat.value} value={cat.value}>
                    {cat.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <Label htmlFor="svc-site-filter" className="sr-only">
                Filtrar por local anatômico
              </Label>
              <select
                id="svc-site-filter"
                name="anatomical_site"
                value={siteFilter}
                onChange={(e) => setSiteFilter(e.target.value)}
                className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
              >
                <option value="">Todos os locais anatômicos</option>
                {COMMON_ANATOMICAL_SITES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <Label htmlFor="svc-region-filter" className="sr-only">
                Filtrar por região anatômica
              </Label>
              <select
                id="svc-region-filter"
                name="body_region"
                value={regionFilter}
                onChange={(e) => setRegionFilter(e.target.value)}
                className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
              >
                <option value="">Todas as regiões anatômicas</option>
                {BODY_REGION_OPTIONS.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>
          </form>
        </Card>
      </search>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {servicesQuery.data?.length === 0 && (
          <Card className="col-span-full p-8 text-center text-sm text-muted-foreground">
            Nenhum serviço encontrado para os filtros selecionados.
          </Card>
        )}

        {servicesQuery.data?.map((svc) => {
          const catMeta = getServiceCategoryMeta(svc.service_category);
          const hasDownsize =
            svc.return_days_downsize !== null && svc.return_days_downsize > 0;
          return (
            <Card key={svc.id} className="flex flex-col justify-between p-5">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="font-semibold text-slate-900">{svc.name}</h2>
                    <p className="text-xs text-muted-foreground">
                      Local: <strong>{svc.anatomical_site}</strong>
                    </p>
                  </div>
                  <Badge tone={svc.is_active ? "success" : "neutral"}>
                    {svc.is_active ? "Ativo" : "Inativo"}
                  </Badge>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-700">
                  <Badge tone={catMeta.tone} className="gap-1">
                    <Tag className="h-3 w-3" aria-hidden="true" />
                    {catMeta.label}
                  </Badge>
                  {svc.body_region && (
                    <Badge tone="neutral">
                      Região: {getBodyRegionLabel(svc.body_region)}
                    </Badge>
                  )}
                  <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2.5 py-1 font-medium">
                    <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                    {svc.duration_minutes} min
                  </span>
                  {hasDownsize ? (
                    <span className="inline-flex items-center gap-1 rounded-md bg-sky-50 px-2.5 py-1 font-medium text-sky-900">
                      <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
                      Downsize: {svc.return_days_downsize} dias
                    </span>
                  ) : (
                    <span className="inline-flex items-center rounded-md bg-slate-100 px-2.5 py-1 text-muted-foreground">
                      Sem retorno de downsize
                    </span>
                  )}
                </div>

                {svc.aftercare_instructions && (
                  <p className="line-clamp-2 text-xs text-muted-foreground">
                    {svc.aftercare_instructions}
                  </p>
                )}
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-border pt-3.5">
                <span className="text-lg font-bold text-slate-900">
                  {formatCurrencyBRL(svc.base_price)}
                </span>

                {isOwner && (
                  <div className="inline-flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => openEdit(svc)}
                    >
                      <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                      Editar
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setDeletingSvc(svc)}
                      aria-label={`Arquivar ${svc.name}`}
                    >
                      <Trash2
                        className="h-3.5 w-3.5 text-red-600"
                        aria-hidden="true"
                      />
                    </Button>
                  </div>
                )}
              </div>
            </Card>
          );
        })}
      </div>

      <ModalDialog
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? "Editar Serviço" : "Novo Serviço do Catálogo"}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMutation.mutate();
          }}
          className="space-y-4"
        >
          {formError && (
            <div
              role="alert"
              className="rounded-md bg-red-50 p-3 text-sm text-red-900"
            >
              {formError}
            </div>
          )}

          <div>
            <Label htmlFor="svc-name">Nome do Procedimento / Serviço *</Label>
            <Input
              id="svc-name"
              name="name"
              required
              minLength={2}
              value={name}
              onChange={(e) => {
                setFormError(null);
                setName(e.target.value);
              }}
              placeholder="Ex.: Recolocação de Joia Pós-Exame"
            />
          </div>

          <fieldset className="space-y-2">
            <legend className="text-sm font-medium text-foreground">
              Categoria do Serviço *
            </legend>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {SERVICE_CATEGORY_OPTIONS.map((opt) => (
                <div
                  key={opt.value}
                  className="flex min-h-[48px] items-center gap-2.5 rounded-md border border-border px-3 py-2 text-sm"
                >
                  <input
                    id={`svc-cat-${opt.value}`}
                    type="radio"
                    name="service_category"
                    value={opt.value}
                    checked={serviceCategory === opt.value}
                    onChange={() => handleCategoryChange(opt.value)}
                    className="h-4 w-4 shrink-0"
                  />
                  <label
                    htmlFor={`svc-cat-${opt.value}`}
                    className="w-full cursor-pointer font-medium text-foreground"
                  >
                    {opt.label}
                  </label>
                </div>
              ))}
            </div>
          </fieldset>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <Label htmlFor="svc-region">Região Anatômica (Segmentação)</Label>
              <select
                id="svc-region"
                name="body_region"
                value={bodyRegion}
                onChange={(e) =>
                  setBodyRegion(e.target.value as BodyRegion | "")
                }
                className="flex min-h-[48px] w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
              >
                <option value="">Genérico / Todas</option>
                {BODY_REGION_OPTIONS.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label htmlFor="svc-site">Local Anatômico *</Label>
              <Input
                id="svc-site"
                name="anatomical_site"
                list="anatomical-sites-datalist"
                required
                value={anatomicalSite}
                onChange={(e) => setAnatomicalSite(e.target.value)}
              />
              <datalist id="anatomical-sites-datalist">
                {COMMON_ANATOMICAL_SITES.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
            </div>
            <div>
              <Label htmlFor="svc-price">Preço Base (R$) *</Label>
              <Input
                id="svc-price"
                name="base_price"
                type="text"
                inputMode="decimal"
                required
                value={basePrice}
                onChange={(e) => setBasePrice(e.target.value)}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <Label htmlFor="svc-duration">Tempo Médio (minutos) *</Label>
              <Input
                id="svc-duration"
                name="duration_minutes"
                type="text"
                inputMode="numeric"
                required
                value={durationMinutes}
                onChange={(e) => setDurationMinutes(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <input
                  id="svc-enable-downsize"
                  type="checkbox"
                  name="enable_downsize"
                  checked={enableDownsize}
                  onChange={(e) => {
                    const checked = e.target.checked;
                    setEnableDownsize(checked);
                    if (checked && !returnDays.trim()) {
                      setReturnDays("35");
                    } else if (!checked) {
                      setReturnDays("");
                    }
                  }}
                  className="h-4 w-4"
                />
                <label
                  htmlFor="svc-enable-downsize"
                  className="text-sm font-medium text-foreground"
                >
                  Retorno / Downsize (dias)
                </label>
              </div>
              <Input
                id="svc-downsize"
                name="return_days_downsize"
                type="text"
                inputMode="numeric"
                disabled={!enableDownsize}
                value={returnDays}
                onChange={(e) => setReturnDays(e.target.value)}
                placeholder={
                  enableDownsize
                    ? "Ex.: 35"
                    : "Desativado (troca/recolocação sem lembrete)"
                }
              />
            </div>
          </div>

          <div>
            <Label htmlFor="svc-aftercare">
              Orientações de Cicatrização / Pós
            </Label>
            <textarea
              id="svc-aftercare"
              name="aftercare_instructions"
              rows={3}
              value={aftercare}
              onChange={(e) => setAftercare(e.target.value)}
              className="w-full rounded-md border border-input bg-card px-3.5 py-2.5 text-sm"
            />
          </div>

          <div className="flex items-center gap-2.5">
            <input
              id="svc-is-active"
              name="is_active"
              type="checkbox"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
              className="h-4 w-4"
            />
            <label
              htmlFor="svc-is-active"
              className="text-sm font-medium text-foreground"
            >
              Serviço ativo para agendamento e PDV
            </label>
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" onClick={() => setModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? "Salvando..." : "Salvar serviço"}
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={Boolean(deletingSvc)}
        onClose={() => setDeletingSvc(null)}
        title="Arquivar serviço do catálogo?"
        description={
          deletingSvc
            ? `O serviço "${deletingSvc.name}" será arquivado sem afetar vendas ou procedimentos históricos.`
            : undefined
        }
      >
        <div className="flex justify-end gap-2 pt-2">
          <Button
            variant="outline"
            autoFocus
            onClick={() => setDeletingSvc(null)}
          >
            Cancelar
          </Button>
          <Button
            variant="destructive"
            disabled={deleteMutation.isPending}
            onClick={() => {
              if (deletingSvc) {
                deleteMutation.mutate(deletingSvc.id);
              }
            }}
          >
            {deleteMutation.isPending ? "Arquivando..." : "Confirmar arquivamento"}
          </Button>
        </div>
      </ModalDialog>
    </div>
  );
}
