import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, Printer } from "lucide-react";
import { ModalDialog } from "@/components/ui/ModalDialog";
import { Badge, Button, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthContext";
import { apiFetch } from "@/lib/api";
import {
  buildWhatsAppUrl,
  formatCurrencyBRL,
  formatPlainCalendarDate,
  formatUtcInStudioTimezone,
} from "@/lib/dates";
import type { PaymentMethodCode, SaleReceiptData } from "@/lib/types";

const METHOD_LABELS: Record<PaymentMethodCode, string> = {
  PIX: "PIX",
  CREDIT_CARD: "Cartão de Crédito",
  DEBIT_CARD: "Cartão de Débito",
  CASH: "Dinheiro",
};

interface SaleReceiptModalProps {
  saleId: string | null;
  onClose: () => void;
}

function buildWhatsAppReceiptMessage(receipt: SaleReceiptData): string {
  const lines: string[] = [
    `✨ *Comprovante ${receipt.receipt_code} — ${receipt.studio_name}*`,
  ];
  if (receipt.client_name) {
    lines.push(`Cliente: ${receipt.client_name}`);
  }
  lines.push(`Data: ${formatPlainCalendarDate(receipt.competence_date)}`);
  lines.push("");
  lines.push("*Itens:*");
  for (const item of receipt.items) {
    lines.push(
      `• ${item.quantity}x ${item.description}: ${formatCurrencyBRL(
        item.total_item_amount
      )}`
    );
  }
  lines.push("");
  if (Number(receipt.deposit_deducted_amount) > 0) {
    lines.push(
      `Sinal abatido: ${formatCurrencyBRL(receipt.deposit_deducted_amount)}`
    );
  }
  lines.push(`*Total pago no checkout: ${formatCurrencyBRL(receipt.total_due_amount)}*`);

  if (receipt.aftercare_guides.length > 0) {
    lines.push("");
    lines.push("🩹 *Orientações Pós-Piercing:*");
    for (const guide of receipt.aftercare_guides) {
      lines.push(`*${guide.service_name} (${guide.anatomical_site}):*`);
      if (guide.aftercare_instructions) {
        lines.push(guide.aftercare_instructions);
      }
    }
  }

  if (receipt.downsize_reminder_date) {
    lines.push("");
    lines.push(
      `📅 *Retorno recomendado para Downsize (ajuste de haste):* ${formatPlainCalendarDate(
        receipt.downsize_reminder_date
      )}`
    );
  }

  return lines.join("\n");
}

export function SaleReceiptModal({ saleId, onClose }: SaleReceiptModalProps) {
  const { currentStudio } = useAuth();
  const [customWhatsapp, setCustomWhatsapp] = React.useState("");

  const receiptQuery = useQuery({
    queryKey: [
      "sale-receipt",
      currentStudio?.studio_id,
      currentStudio?.role,
      saleId,
    ],
    queryFn: () =>
      apiFetch<SaleReceiptData>(`/finance/sales/${saleId}/receipt`),
    enabled: Boolean(currentStudio && saleId),
  });

  React.useEffect(() => {
    if (receiptQuery.data?.client_whatsapp) {
      setCustomWhatsapp(receiptQuery.data.client_whatsapp);
    } else {
      setCustomWhatsapp("");
    }
  }, [receiptQuery.data]);

  const receipt = receiptQuery.data;
  const effectivePhone = (
    customWhatsapp ||
    receipt?.client_whatsapp ||
    ""
  ).replace(/\D+/g, "");

  return (
    <ModalDialog
      open={Boolean(saleId)}
      onClose={onClose}
      title={
        receipt
          ? `Comprovante ${receipt.receipt_code}`
          : "Carregando comprovante..."
      }
      description="Imprima, salve em PDF ou envie o resumo com cuidados pós-piercing no WhatsApp."
    >
      {receiptQuery.isLoading && (
        <p className="py-6 text-center text-sm text-muted-foreground">
          Gerando comprovante...
        </p>
      )}

      {receipt && (
        <div className="space-y-4">
          <div className="printable-receipt space-y-4 rounded-lg border border-border bg-white p-4 text-sm text-slate-900">
            <div className="border-b border-border pb-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-base font-bold text-slate-900">
                    {receipt.studio_name}
                  </h3>
                  {receipt.studio_document && (
                    <p className="text-xs text-muted-foreground">
                      Doc.: {receipt.studio_document}
                    </p>
                  )}
                  {receipt.studio_phone && (
                    <p className="text-xs text-muted-foreground">
                      Contato: {receipt.studio_phone}
                    </p>
                  )}
                </div>
                <div className="text-right">
                  <Badge
                    tone={receipt.status === "COMPLETED" ? "success" : "danger"}
                  >
                    {receipt.receipt_code}
                  </Badge>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {
                      formatUtcInStudioTimezone(
                        receipt.issued_at,
                        receipt.timezone
                      ).dateLabel
                    }{" "}
                    •{" "}
                    {
                      formatUtcInStudioTimezone(
                        receipt.issued_at,
                        receipt.timezone
                      ).timeLabel
                    }
                  </p>
                </div>
              </div>

              <div className="mt-2 text-xs text-slate-700">
                Cliente:{" "}
                <strong>{receipt.client_name || "Atendimento Balcão"}</strong>
                {receipt.professional_name
                  ? ` • Profissional: ${receipt.professional_name}`
                  : ""}
              </div>
            </div>

            <div className="space-y-1.5">
              <p className="text-xs font-bold uppercase tracking-wide text-muted-foreground">
                Itens Realizados / Adquiridos
              </p>
              {receipt.items.map((it) => (
                <div
                  key={it.id}
                  className="flex items-baseline justify-between gap-2 text-xs"
                >
                  <span>
                    {it.quantity}x {it.description}
                  </span>
                  <span className="font-semibold">
                    {formatCurrencyBRL(it.total_item_amount)}
                  </span>
                </div>
              ))}
            </div>

            <div className="space-y-1 border-t border-border pt-2.5 text-xs">
              <div className="flex justify-between">
                <span className="text-muted-foreground">Subtotal</span>
                <span>{formatCurrencyBRL(receipt.subtotal_amount)}</span>
              </div>
              {Number(receipt.discount_amount) > 0 && (
                <div className="flex justify-between">
                  <span className="text-muted-foreground">(-) Desconto</span>
                  <span>{formatCurrencyBRL(receipt.discount_amount)}</span>
                </div>
              )}
              {Number(receipt.deposit_deducted_amount) > 0 && (
                <div className="flex justify-between text-emerald-800">
                  <span>(-) Sinal já pago abatido</span>
                  <span>
                    {formatCurrencyBRL(receipt.deposit_deducted_amount)}
                  </span>
                </div>
              )}
              <div className="flex justify-between pt-1 text-sm font-bold text-slate-900">
                <span>Total Pago no Checkout</span>
                <span>{formatCurrencyBRL(receipt.total_due_amount)}</span>
              </div>
            </div>

            {receipt.payments.length > 0 && (
              <div className="border-t border-border pt-2.5 text-xs">
                <p className="font-semibold text-slate-800">
                  Formas de Pagamento:
                </p>
                {receipt.payments.map((p) => (
                  <p key={p.id} className="text-muted-foreground">
                    • {METHOD_LABELS[p.method]}
                    {p.is_deposit ? " (Sinal)" : ""}:{" "}
                    {formatCurrencyBRL(p.amount)}
                  </p>
                ))}
              </div>
            )}

            {receipt.aftercare_guides.length > 0 && (
              <div className="rounded-md border border-sky-200 bg-sky-50/70 p-3 text-xs space-y-2">
                <p className="font-bold uppercase tracking-wide text-sky-950">
                  Orientações de Cuidados Pós-Piercing
                </p>
                {receipt.aftercare_guides.map((g) => (
                  <div key={g.service_id} className="space-y-0.5">
                    <p className="font-semibold text-slate-900">
                      {g.service_name} ({g.anatomical_site})
                    </p>
                    {g.aftercare_instructions && (
                      <p className="whitespace-pre-line text-slate-700">
                        {g.aftercare_instructions}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            )}

            {receipt.downsize_reminder_date && (
              <div className="rounded-md border border-indigo-200 bg-indigo-50/70 p-2.5 text-xs font-medium text-indigo-950">
                Retorno recomendado para Downsize (troca por haste menor):{" "}
                <strong>
                  {formatPlainCalendarDate(receipt.downsize_reminder_date)}
                </strong>
              </div>
            )}
          </div>

          <div className="no-print space-y-3 border-t border-border pt-3">
            {!receipt.client_whatsapp && (
              <div>
                <Label htmlFor="receipt-wa-phone">
                  WhatsApp para envio avulso (DDD + Número)
                </Label>
                <Input
                  id="receipt-wa-phone"
                  type="tel"
                  value={customWhatsapp}
                  onChange={(e) => setCustomWhatsapp(e.target.value)}
                  placeholder="11999990000"
                />
              </div>
            )}

            <div className="flex flex-wrap justify-end gap-2">
              <Button variant="outline" onClick={() => window.print()}>
                <Printer className="h-4 w-4" aria-hidden="true" />
                Imprimir / Salvar PDF
              </Button>

              {effectivePhone.length >= 10 && (
                <a
                  href={buildWhatsAppUrl(
                    effectivePhone,
                    buildWhatsAppReceiptMessage(receipt)
                  )}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800"
                >
                  <ExternalLink className="h-4 w-4" aria-hidden="true" />
                  Enviar Resumo + Cuidados no WhatsApp
                </a>
              )}
            </div>
          </div>
        </div>
      )}
    </ModalDialog>
  );
}
