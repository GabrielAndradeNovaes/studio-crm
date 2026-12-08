"""Phase 7A: WhatsApp Marketing Campaigns, Audience Segmentation, LGPD Opt-in & Body Region Standardization

Revision ID: 20261207_0008
Revises: 20261202_0007
Create Date: 2026-12-07 15:20:00
"""
from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261207_0008"
down_revision: Union[str, None] = "20261202_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type(is_pg: bool) -> sa.types.TypeEngine[object]:
    return postgresql.JSONB(astext_type=sa.Text()) if is_pg else sa.JSON()


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    # 1.1. Padronização de Região Anatômica em piercing_services e piercing_procedures
    op.add_column(
        "piercing_services",
        sa.Column("body_region", sa.String(length=40), nullable=True),
    )
    op.add_column(
        "piercing_procedures",
        sa.Column("body_region", sa.String(length=40), nullable=True),
    )
    op.create_index(
        "ix_piercing_procedures_studio_region",
        "piercing_procedures",
        ["studio_id", "body_region"],
        unique=False,
    )

    # 1.2. Consentimento LGPD de Marketing em clients
    op.add_column(
        "clients",
        sa.Column(
            "marketing_opt_in",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "clients",
        sa.Column("marketing_opt_in_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "clients",
        sa.Column("marketing_opt_out_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_clients_studio_marketing_opt_in",
        "clients",
        ["studio_id", "marketing_opt_in"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL AND marketing_opt_in = true"),
        sqlite_where=sa.text("deleted_at IS NULL AND marketing_opt_in = 1"),
    )

    # 1.3. Novas tabelas do domínio domains/marketing (isolamento estrito por studio_id)
    op.create_table(
        "marketing_templates",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("studio_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "category",
            sa.String(length=40),
            nullable=False,
            server_default="PROMOTION",
        ),
        sa.Column("message_body", sa.Text(), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "length(message_body) <= 2000",
            name=op.f("ck_marketing_templates_marketing_template_body_max_len"),
        ),
        sa.ForeignKeyConstraint(
            ["studio_id"],
            ["studios.id"],
            name=op.f("fk_marketing_templates_studio_id_studios"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_marketing_templates_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_marketing_templates_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_marketing_templates")),
    )
    op.create_index(
        op.f("ix_marketing_templates_studio_id"),
        "marketing_templates",
        ["studio_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_marketing_templates_deleted_at"),
        "marketing_templates",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        "ix_marketing_templates_studio_category",
        "marketing_templates",
        ["studio_id", "category"],
        unique=False,
    )

    op.create_table(
        "marketing_campaigns",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("studio_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("template_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "channel_provider",
            sa.String(length=40),
            nullable=False,
            server_default="ASSISTED_LINK",
        ),
        sa.Column("message_template", sa.Text(), nullable=False),
        sa.Column(
            "audience_filters",
            _json_type(is_pg),
            nullable=False,
            server_default=sa.text("'{}'::jsonb") if is_pg else sa.text("'{}'"),
        ),
        sa.Column(
            "status",
            sa.String(length=30),
            nullable=False,
            server_default="ACTIVE",
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.CheckConstraint(
            "length(message_template) <= 2000",
            name=op.f("ck_marketing_campaigns_marketing_campaign_msg_max_len"),
        ),
        sa.ForeignKeyConstraint(
            ["studio_id"],
            ["studios.id"],
            name=op.f("fk_marketing_campaigns_studio_id_studios"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["marketing_templates.id"],
            name=op.f("fk_marketing_campaigns_template_id_marketing_templates"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_marketing_campaigns_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_marketing_campaigns_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_marketing_campaigns")),
    )
    op.create_index(
        op.f("ix_marketing_campaigns_studio_id"),
        "marketing_campaigns",
        ["studio_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_marketing_campaigns_deleted_at"),
        "marketing_campaigns",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        "ix_marketing_campaigns_studio_status",
        "marketing_campaigns",
        ["studio_id", "status"],
        unique=False,
    )

    op.create_table(
        "marketing_campaign_recipients",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("studio_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("campaign_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("client_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("client_name_snapshot", sa.String(length=150), nullable=False),
        sa.Column("phone_e164", sa.String(length=20), nullable=False),
        sa.Column("rendered_message", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=30),
            nullable=False,
            server_default="PENDING",
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_by_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("provider_message_id", sa.String(length=160), nullable=True),
        sa.Column("error_message", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("updated_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["studio_id"],
            ["studios.id"],
            name=op.f("fk_marketing_campaign_recipients_studio_id_studios"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["campaign_id"],
            ["marketing_campaigns.id"],
            name=op.f(
                "fk_marketing_campaign_recipients_campaign_id_marketing_campaigns"
            ),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["client_id"],
            ["clients.id"],
            name=op.f("fk_marketing_campaign_recipients_client_id_clients"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["sent_by_user_id"],
            ["users.id"],
            name=op.f("fk_marketing_campaign_recipients_sent_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_marketing_campaign_recipients_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_marketing_campaign_recipients_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_marketing_campaign_recipients")),
        sa.UniqueConstraint(
            "studio_id",
            "campaign_id",
            "client_id",
            name="uq_marketing_recipients_studio_campaign_client",
        ),
    )
    op.create_index(
        op.f("ix_marketing_campaign_recipients_studio_id"),
        "marketing_campaign_recipients",
        ["studio_id"],
        unique=False,
    )
    op.create_index(
        "ix_marketing_recipients_studio_campaign",
        "marketing_campaign_recipients",
        ["studio_id", "campaign_id"],
        unique=False,
    )
    op.create_index(
        "ix_marketing_recipients_studio_client",
        "marketing_campaign_recipients",
        ["studio_id", "client_id"],
        unique=False,
    )
    op.create_index(
        "ix_marketing_recipients_studio_status_sent",
        "marketing_campaign_recipients",
        ["studio_id", "status", "sent_at"],
        unique=False,
    )

    # 1.4. Governança Comercial: habilita "whatsapp_marketing" nos estúdios existentes para compatibilidade imediata do piloto
    if not op.get_context().as_sql:
        rows = bind.execute(
            sa.text("SELECT id, enabled_modules FROM studios")
        ).fetchall()
        for studio_id, raw_modules in rows:
            if isinstance(raw_modules, str):
                mods = json.loads(raw_modules)
            elif isinstance(raw_modules, list):
                mods = list(raw_modules)
            else:
                mods = ["piercing"]

            if "whatsapp_marketing" not in mods:
                mods.append("whatsapp_marketing")
                if is_pg:
                    bind.execute(
                        sa.text(
                            "UPDATE studios SET enabled_modules = CAST(:mods AS jsonb) WHERE id = :sid"
                        ),
                        {"mods": json.dumps(mods), "sid": studio_id},
                    )
                else:
                    bind.execute(
                        sa.text(
                            "UPDATE studios SET enabled_modules = :mods WHERE id = :sid"
                        ),
                        {"mods": json.dumps(mods), "sid": str(studio_id)},
                    )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if not op.get_context().as_sql:
        rows = bind.execute(
            sa.text("SELECT id, enabled_modules FROM studios")
        ).fetchall()
        for studio_id, raw_modules in rows:
            if isinstance(raw_modules, str):
                mods = json.loads(raw_modules)
            elif isinstance(raw_modules, list):
                mods = list(raw_modules)
            else:
                continue
            if "whatsapp_marketing" in mods:
                mods = [m for m in mods if m != "whatsapp_marketing"] or ["piercing"]
                if is_pg:
                    bind.execute(
                        sa.text(
                            "UPDATE studios SET enabled_modules = CAST(:mods AS jsonb) WHERE id = :sid"
                        ),
                        {"mods": json.dumps(mods), "sid": studio_id},
                    )
                else:
                    bind.execute(
                        sa.text(
                            "UPDATE studios SET enabled_modules = :mods WHERE id = :sid"
                        ),
                        {"mods": json.dumps(mods), "sid": str(studio_id)},
                    )

    op.drop_index(
        "ix_marketing_recipients_studio_status_sent",
        table_name="marketing_campaign_recipients",
    )
    op.drop_index(
        "ix_marketing_recipients_studio_client",
        table_name="marketing_campaign_recipients",
    )
    op.drop_index(
        "ix_marketing_recipients_studio_campaign",
        table_name="marketing_campaign_recipients",
    )
    op.drop_index(
        op.f("ix_marketing_campaign_recipients_studio_id"),
        table_name="marketing_campaign_recipients",
    )
    op.drop_table("marketing_campaign_recipients")

    op.drop_index(
        "ix_marketing_campaigns_studio_status",
        table_name="marketing_campaigns",
    )
    op.drop_index(
        op.f("ix_marketing_campaigns_deleted_at"),
        table_name="marketing_campaigns",
    )
    op.drop_index(
        op.f("ix_marketing_campaigns_studio_id"),
        table_name="marketing_campaigns",
    )
    op.drop_table("marketing_campaigns")

    op.drop_index(
        "ix_marketing_templates_studio_category",
        table_name="marketing_templates",
    )
    op.drop_index(
        op.f("ix_marketing_templates_deleted_at"),
        table_name="marketing_templates",
    )
    op.drop_index(
        op.f("ix_marketing_templates_studio_id"),
        table_name="marketing_templates",
    )
    op.drop_table("marketing_templates")

    op.drop_index("ix_clients_studio_marketing_opt_in", table_name="clients")
    op.drop_column("clients", "marketing_opt_out_at")
    op.drop_column("clients", "marketing_opt_in_at")
    op.drop_column("clients", "marketing_opt_in")

    op.drop_index(
        "ix_piercing_procedures_studio_region",
        table_name="piercing_procedures",
    )
    op.drop_column("piercing_procedures", "body_region")
    op.drop_column("piercing_services", "body_region")
