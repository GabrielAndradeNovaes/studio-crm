from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from urllib.parse import quote

from app.core.enums import WhatsAppProviderCode
from app.core.exceptions import DomainValidationError

_NON_DIGITS_RE = re.compile(r"\D+")


def normalize_br_phone_e164(raw_phone: str | None) -> str:
    """
    Normaliza números de WhatsApp para dígitos E.164 sem '+'.
    Números brasileiros de 10 ou 11 dígitos recebem automaticamente o DDI '55'.
    """
    digits = _NON_DIGITS_RE.sub("", raw_phone or "")
    if digits.startswith("0") and len(digits) in {11, 12}:
        digits = digits[1:]
    if len(digits) in {10, 11}:
        return f"55{digits}"
    if 12 <= len(digits) <= 15:
        return digits
    raise DomainValidationError(
        detail="Número de WhatsApp inválido para envio (esperado 10 a 15 dígitos).",
        code="INVALID_WHATSAPP_NUMBER",
    )


def try_normalize_br_phone_e164(raw_phone: str | None) -> str | None:
    try:
        return normalize_br_phone_e164(raw_phone)
    except DomainValidationError:
        return None


@dataclass(frozen=True)
class DispatchPayload:
    provider_code: WhatsAppProviderCode
    phone_e164: str
    wa_me_url: str | None


@dataclass(frozen=True)
class ProviderSendResult:
    provider_code: WhatsAppProviderCode
    provider_message_id: str
    sent_at: datetime


class WhatsAppProvider(Protocol):
    provider_code: WhatsAppProviderCode

    def build_dispatch_payload(
        self, phone_e164: str, message: str
    ) -> DispatchPayload: ...

    async def send_automated(
        self,
        phone_e164: str,
        message: str,
        *,
        studio_config: dict[str, Any] | None = None,
    ) -> ProviderSendResult: ...


class AssistedLinkWhatsAppProvider:
    """Provedor ativo da Fase 7A: fila assistida via deep-link oficial `https://wa.me/`."""

    provider_code = WhatsAppProviderCode.ASSISTED_LINK

    def build_dispatch_payload(self, phone_e164: str, message: str) -> DispatchPayload:
        clean_digits = normalize_br_phone_e164(phone_e164)
        encoded_text = quote(message or "", safe="")
        wa_me_url = f"https://wa.me/{clean_digits}?text={encoded_text}"
        return DispatchPayload(
            provider_code=self.provider_code,
            phone_e164=clean_digits,
            wa_me_url=wa_me_url,
        )

    async def send_automated(
        self,
        phone_e164: str,
        message: str,
        *,
        studio_config: dict[str, Any] | None = None,
    ) -> ProviderSendResult:
        raise DomainValidationError(
            detail="O provedor ASSISTED_LINK opera por fila assistida (wa.me) e não suporta disparo automatizado em segundo plano.",
            code="WHATSAPP_PROVIDER_NOT_CONFIGURED",
        )


class MetaCloudWhatsAppProvider:
    """Stub arquitetural para integração futura com WhatsApp Business Cloud API (Fase 7B)."""

    provider_code = WhatsAppProviderCode.META_CLOUD_API

    def build_dispatch_payload(self, phone_e164: str, message: str) -> DispatchPayload:
        clean_digits = normalize_br_phone_e164(phone_e164)
        return DispatchPayload(
            provider_code=self.provider_code,
            phone_e164=clean_digits,
            wa_me_url=None,
        )

    async def send_automated(
        self,
        phone_e164: str,
        message: str,
        *,
        studio_config: dict[str, Any] | None = None,
    ) -> ProviderSendResult:
        raise DomainValidationError(
            detail="O provedor Meta Cloud API ainda não está configurado neste estúdio.",
            code="WHATSAPP_PROVIDER_NOT_CONFIGURED",
        )


class EvolutionWhatsAppProvider:
    """Stub arquitetural para integração futura com Evolution API (Fase 7B)."""

    provider_code = WhatsAppProviderCode.EVOLUTION_API

    def build_dispatch_payload(self, phone_e164: str, message: str) -> DispatchPayload:
        clean_digits = normalize_br_phone_e164(phone_e164)
        return DispatchPayload(
            provider_code=self.provider_code,
            phone_e164=clean_digits,
            wa_me_url=None,
        )

    async def send_automated(
        self,
        phone_e164: str,
        message: str,
        *,
        studio_config: dict[str, Any] | None = None,
    ) -> ProviderSendResult:
        raise DomainValidationError(
            detail="O provedor Evolution API ainda não está configurado neste estúdio.",
            code="WHATSAPP_PROVIDER_NOT_CONFIGURED",
        )


_PROVIDERS: dict[WhatsAppProviderCode, WhatsAppProvider] = {
    WhatsAppProviderCode.ASSISTED_LINK: AssistedLinkWhatsAppProvider(),
    WhatsAppProviderCode.META_CLOUD_API: MetaCloudWhatsAppProvider(),
    WhatsAppProviderCode.EVOLUTION_API: EvolutionWhatsAppProvider(),
}


def get_whatsapp_provider(code: WhatsAppProviderCode) -> WhatsAppProvider:
    provider = _PROVIDERS.get(code)
    if provider is None:
        raise DomainValidationError(
            detail=f"Provedor de WhatsApp '{code}' não suportado.",
            code="WHATSAPP_PROVIDER_NOT_CONFIGURED",
        )
    return provider
