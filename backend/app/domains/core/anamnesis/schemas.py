from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

_BASE64_PNG_RE = re.compile(r"^data:image/png;base64,[A-Za-z0-9+/=\s]{8,}$")
_NOMINAL_SIG_PREFIX = "ASSINATURA NOMINAL: "


def _validate_signature_payload(value: str) -> str:
    cleaned = value.strip()
    if cleaned.startswith("data:image/png;base64,"):
        if not _BASE64_PNG_RE.match(cleaned):
            raise ValueError(
                "Assinatura gráfica inválida: esperado payload PNG em base64 íntegro."
            )
        return cleaned
    if cleaned.startswith(_NOMINAL_SIG_PREFIX):
        signer_name = cleaned[len(_NOMINAL_SIG_PREFIX) :].strip()
        if len(signer_name) < 2:
            raise ValueError(
                "Informe o nome completo válido na assinatura nominal."
            )
        return f"{_NOMINAL_SIG_PREFIX}{signer_name}"
    raise ValueError(
        "Formato de signature_payload inválido. Utilize o quadro de assinatura (PNG base64) "
        "ou o prefixo 'ASSINATURA NOMINAL: <nome>'."
    )


SignaturePayloadStr = Annotated[
    str,
    Field(min_length=10, max_length=250_000),
    AfterValidator(_validate_signature_payload),
]


class AnamnesisFieldDefinition(BaseModel):
    key: str = Field(..., min_length=1, max_length=60)
    label: str = Field(..., min_length=2, max_length=300)
    type: Literal["boolean", "boolean_with_details", "text", "textarea"] = "boolean"
    required: bool = False
    placeholder: str | None = Field(default=None, max_length=200)
    details_placeholder: str | None = Field(default=None, max_length=200)


class AnamnesisTemplateUpsertRequest(BaseModel):
    module: str = Field(default="piercing", max_length=30)
    title: str = Field(..., min_length=3, max_length=180)
    fields_schema: list[AnamnesisFieldDefinition] = Field(
        ..., min_length=1, max_length=100
    )
    consent_text: str = Field(..., min_length=20, max_length=10000)


class AnamnesisTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    studio_id: uuid.UUID
    module: str
    version: int
    title: str
    fields_schema: list[dict[str, Any]]
    consent_text: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AnamnesisRecordCreateRequest(BaseModel):
    client_id: uuid.UUID
    appointment_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    module: str = Field(default="piercing", max_length=30)
    answers: dict[str, Any]
    guardian_signed_name: str | None = Field(default=None, max_length=160)
    consent_accepted: bool = True
    signature_payload: SignaturePayloadStr


class AnamnesisRecordSummaryResponse(BaseModel):
    """Listagem enxuta sem expor respostas clínicas sensíveis em lote."""

    id: uuid.UUID
    studio_id: uuid.UUID
    client_id: uuid.UUID
    client_name: str
    appointment_id: uuid.UUID | None
    template_id: uuid.UUID
    template_version: int
    module: str
    guardian_signed_name: str | None
    client_birth_date_snapshot: date | None = None
    is_minor_snapshot: bool = False
    requires_new_guardian_consent: bool = False
    consent_accepted: bool
    consent_accepted_at: datetime | None
    created_by: uuid.UUID | None
    created_at: datetime


class AnamnesisRecordDetailResponse(AnamnesisRecordSummaryResponse):
    """Detalhe completo auditado via READ_SENSITIVE."""

    template_title: str
    fields_schema: list[dict[str, Any]]
    consent_text: str
    answers: dict[str, Any]
    consent_ip: str | None
    consent_user_agent: str | None
    signature_payload: str | None


class CreatePublicAnamnesisLinkRequest(BaseModel):
    client_id: uuid.UUID
    appointment_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    module: str = Field(default="piercing", max_length=30)
    expires_in_hours: int = Field(default=48, ge=1, le=168)


class PublicAnamnesisLinkCreatedResponse(BaseModel):
    link_id: uuid.UUID
    raw_token: str
    public_path: str
    expires_at: datetime
    client_id: uuid.UUID
    client_name: str
    client_whatsapp: str


class PublicAnamnesisFormView(BaseModel):
    """Dados mínimos seguros exibidos no celular sem autenticação (zero exposição de CPF/histórico)."""

    studio_name: str
    client_first_name: str
    is_minor: bool
    module: str
    template_title: str
    template_version: int
    fields_schema: list[dict[str, Any]]
    consent_text: str
    expires_at: datetime


class PublicAnamnesisSubmitRequest(BaseModel):
    answers: dict[str, Any]
    guardian_signed_name: str | None = Field(default=None, max_length=160)
    consent_accepted: bool
    signature_payload: SignaturePayloadStr
    marketing_opt_in: bool = False


class PublicAnamnesisSubmittedResponse(BaseModel):
    record_id: uuid.UUID
    consent_accepted_at: datetime
    message: str
