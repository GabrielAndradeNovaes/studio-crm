"""Phase 7: service_category on piercing_services, commission_rules table, and commission traceability snapshots

Revision ID: 20261201_0006
Revises: 20261127_0005
Create Date: 2026-12-01 11:40:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261201_0006"
down_revision: Union[str, None] = "20261127_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SINGLE_TARGET_CHECK_SQL = (
    "(target_type = 'SERVICE' AND service_id IS NOT NULL AND service_category IS NULL "
    "AND product_id IS NULL AND product_item_type IS NULL) "
    "OR (target_type = 'SERVICE_CATEGORY' AND service_category IS NOT NULL "
    "AND service_id IS NULL AND product_id IS NULL AND product_item_type IS NULL) "
    "OR (target_type = 'PRODUCT' AND product_id IS NOT NULL AND service_id IS NULL "
    "AND service_category IS NULL AND product_item_type IS NULL) "
    "OR (target_type = 'PRODUCT_TYPE' AND product_item_type IS NOT NULL "
    "AND service_id IS NULL AND service_category IS NULL AND product_id IS NULL)"
)


def upgrade() -> None:
    # 1. Evolução de piercing_services: service_category + check downsize >= 0
    op.add_column(
        "piercing_services",
        sa.Column(
            "service_category",
            sa.String(length=40),
            server_default="PIERCING",
            nullable=False,
        ),
    )
    op.create_index(
        "ix_piercing_services_studio_category",
        "piercing_services",
        ["studio_id", "service_category"],
        unique=False,
    )
    op.create_check_constraint(
        op.f("ck_piercing_services_downsize_days_non_negative"),
        "piercing_services",
        "return_days_downsize IS NULL OR return_days_downsize >= 0",
    )

    # 2. Snapshots de comissão e rastreabilidade em sale_items e commissions
    op.add_column(
        "sale_items",
        sa.Column(
            "commission_pct_snapshot",
            sa.Numeric(precision=5, scale=2),
            server_default="0.00",
            nullable=False,
        ),
    )
    op.add_column(
        "sale_items",
        sa.Column(
            "commission_amount",
            sa.Numeric(precision=12, scale=2),
            server_default="0.00",
            nullable=False,
        ),
    )
    op.add_column(
        "sale_items",
        sa.Column("commission_rule_label", sa.String(length=160), nullable=True),
    )
    op.add_column(
        "commissions",
        sa.Column("commission_rule_label", sa.String(length=160), nullable=True),
    )

    # 3. Nova tabela commission_rules (Multi-Tenant com studio_id e soft delete)
    op.create_table(
        "commission_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("studio_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("professional_id", sa.Uuid(), nullable=True),
        sa.Column("target_type", sa.String(length=30), nullable=False),
        sa.Column("service_id", sa.Uuid(), nullable=True),
        sa.Column("service_category", sa.String(length=40), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("product_item_type", sa.String(length=30), nullable=True),
        sa.Column(
            "commission_pct", sa.Numeric(precision=5, scale=2), nullable=False
        ),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "commission_pct >= 0 AND commission_pct <= 100",
            name=op.f("ck_commission_rules_commission_pct_range"),
        ),
        sa.CheckConstraint(
            SINGLE_TARGET_CHECK_SQL,
            name=op.f("ck_commission_rules_single_target_match"),
        ),
        sa.ForeignKeyConstraint(
            ["studio_id"],
            ["studios.id"],
            name=op.f("fk_commission_rules_studio_id_studios"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["professional_id"],
            ["users.id"],
            name=op.f("fk_commission_rules_professional_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["service_id"],
            ["piercing_services.id"],
            name=op.f("fk_commission_rules_service_id_piercing_services"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["piercing_products.id"],
            name=op.f("fk_commission_rules_product_id_piercing_products"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_commission_rules_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_commission_rules_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_commission_rules")),
    )
    op.create_index(
        op.f("ix_commission_rules_studio_id"),
        "commission_rules",
        ["studio_id"],
        unique=False,
    )
    op.create_index(
        "ix_commission_rules_studio_prof_active",
        "commission_rules",
        ["studio_id", "professional_id", "is_active"],
        unique=False,
    )
    op.create_index(
        "uq_commission_rules_active_target",
        "commission_rules",
        [
            "studio_id",
            "professional_id",
            "target_type",
            "service_id",
            "service_category",
            "product_id",
            "product_item_type",
        ],
        unique=True,
        postgresql_nulls_not_distinct=True,
        postgresql_where=sa.text("is_active = true AND deleted_at IS NULL"),
        sqlite_where=sa.text("is_active = 1 AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_commission_rules_active_target", table_name="commission_rules")
    op.drop_index("ix_commission_rules_studio_prof_active", table_name="commission_rules")
    op.drop_index(op.f("ix_commission_rules_studio_id"), table_name="commission_rules")
    op.drop_table("commission_rules")

    op.drop_column("commissions", "commission_rule_label")
    op.drop_column("sale_items", "commission_rule_label")
    op.drop_column("sale_items", "commission_amount")
    op.drop_column("sale_items", "commission_pct_snapshot")

    op.drop_constraint(
        op.f("ck_piercing_services_downsize_days_non_negative"),
        "piercing_services",
        type_="check",
    )
    op.drop_index(
        "ix_piercing_services_studio_category", table_name="piercing_services"
    )
    op.drop_column("piercing_services", "service_category")
