"""Phase 6.5: AppSec & Financial Integrity remediation (session_version, studio_invitations, sale_items exclusive FKs, anamnesis minor snapshot, rate_limit_hits)

Revision ID: 20261202_0007
Revises: 20261201_0006
Create Date: 2026-12-02 09:10:00
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261202_0007"
down_revision: Union[str, None] = "20261201_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


SALE_ITEM_KIND_TARGET_EXCLUSIVE_SQL = (
    "(item_kind = 'PIERCING_SERVICE' AND service_id IS NOT NULL AND product_id IS NULL) "
    "OR (item_kind = 'PIERCING_PRODUCT' AND product_id IS NOT NULL AND service_id IS NULL) "
    "OR (item_kind = 'TATTOO_SESSION' AND service_id IS NULL AND product_id IS NULL)"
)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    # 1. ALTO-02: users.session_version para revogação imediata de sessões e JWTs
    op.add_column(
        "users",
        sa.Column(
            "session_version",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
    )

    # 2. ALTO-03: Exclusividade mútua de FKs em sale_items
    op.execute(
        sa.text(
            "UPDATE sale_items SET product_id = NULL "
            "WHERE item_kind = 'PIERCING_SERVICE' AND product_id IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE sale_items SET service_id = NULL "
            "WHERE item_kind = 'PIERCING_PRODUCT' AND service_id IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            "UPDATE sale_items SET service_id = NULL, product_id = NULL "
            "WHERE item_kind = 'TATTOO_SESSION' AND (service_id IS NOT NULL OR product_id IS NOT NULL)"
        )
    )
    if is_pg:
        op.create_check_constraint(
            op.f("ck_sale_items_kind_target_exclusive"),
            "sale_items",
            SALE_ITEM_KIND_TARGET_EXCLUSIVE_SQL,
        )
    else:
        with op.batch_alter_table("sale_items") as batch_op:
            batch_op.create_check_constraint(
                op.f("ck_sale_items_kind_target_exclusive"),
                SALE_ITEM_KIND_TARGET_EXCLUSIVE_SQL,
            )

    # 3. MÉDIO-06: Snapshot de data de nascimento e menoridade em anamnesis_records
    op.add_column(
        "anamnesis_records",
        sa.Column("client_birth_date_snapshot", sa.Date(), nullable=True),
    )
    op.add_column(
        "anamnesis_records",
        sa.Column(
            "is_minor_snapshot",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.execute(
        sa.text(
            "UPDATE anamnesis_records "
            "SET is_minor_snapshot = true "
            "WHERE guardian_signed_name IS NOT NULL AND guardian_signed_name <> ''"
        )
    )
    if is_pg:
        op.execute(
            sa.text(
                "UPDATE anamnesis_records ar "
                "SET client_birth_date_snapshot = c.birth_date "
                "FROM clients c "
                "WHERE ar.client_id = c.id AND ar.client_birth_date_snapshot IS NULL"
            )
        )

    # 4. ALTO-05: Tabela studio_invitations isolada por studio_id
    op.create_table(
        "studio_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("studio_id", sa.Uuid(), nullable=False),
        sa.Column("invited_name", sa.String(length=150), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column(
            "commission_service_pct",
            sa.Numeric(precision=5, scale=2),
            server_default="0.00",
            nullable=False,
        ),
        sa.Column(
            "commission_product_pct",
            sa.Numeric(precision=5, scale=2),
            server_default="0.00",
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "commission_service_pct >= 0 AND commission_service_pct <= 100",
            name=op.f("ck_studio_invitations_inv_comm_service_pct_range"),
        ),
        sa.CheckConstraint(
            "commission_product_pct >= 0 AND commission_product_pct <= 100",
            name=op.f("ck_studio_invitations_inv_comm_product_pct_range"),
        ),
        sa.ForeignKeyConstraint(
            ["studio_id"],
            ["studios.id"],
            name=op.f("fk_studio_invitations_studio_id_studios"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_studio_invitations_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_studio_invitations")),
    )
    op.create_index(
        op.f("ix_studio_invitations_studio_id"),
        "studio_invitations",
        ["studio_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_studio_invitations_email"),
        "studio_invitations",
        ["email"],
        unique=False,
    )
    op.create_index(
        op.f("ix_studio_invitations_token_hash"),
        "studio_invitations",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_studio_invitations_studio_email",
        "studio_invitations",
        ["studio_id", "email"],
        unique=False,
    )

    # 5. ALTO-06: Tabela efêmera UNLOGGED rate_limit_hits para multi-worker PostgreSQL
    op.create_table(
        "rate_limit_hits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("bucket_key", sa.String(length=180), nullable=False),
        sa.Column("hit_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rate_limit_hits")),
        prefixes=["UNLOGGED"] if is_pg else [],
    )
    op.create_index(
        "ix_rate_limit_hits_bucket_hit_at",
        "rate_limit_hits",
        ["bucket_key", "hit_at"],
        unique=False,
    )
    op.create_index(
        "ix_rate_limit_hits_hit_at",
        "rate_limit_hits",
        ["hit_at"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    op.drop_index("ix_rate_limit_hits_hit_at", table_name="rate_limit_hits")
    op.drop_index("ix_rate_limit_hits_bucket_hit_at", table_name="rate_limit_hits")
    op.drop_table("rate_limit_hits")

    op.drop_index("ix_studio_invitations_studio_email", table_name="studio_invitations")
    op.drop_index(op.f("ix_studio_invitations_token_hash"), table_name="studio_invitations")
    op.drop_index(op.f("ix_studio_invitations_email"), table_name="studio_invitations")
    op.drop_index(op.f("ix_studio_invitations_studio_id"), table_name="studio_invitations")
    op.drop_table("studio_invitations")

    op.drop_column("anamnesis_records", "is_minor_snapshot")
    op.drop_column("anamnesis_records", "client_birth_date_snapshot")

    if is_pg:
        op.drop_constraint(
            op.f("ck_sale_items_kind_target_exclusive"),
            "sale_items",
            type_="check",
        )
    else:
        with op.batch_alter_table("sale_items") as batch_op:
            batch_op.drop_constraint(
                op.f("ck_sale_items_kind_target_exclusive"),
                type_="check",
            )

    op.drop_column("users", "session_version")
