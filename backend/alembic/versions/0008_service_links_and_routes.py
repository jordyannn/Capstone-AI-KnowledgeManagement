"""service_links (direktori tautan layanan, F-08) + messages.route/links (routing pertanyaan, F-07)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "service_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("keywords", sa.Text(), nullable=False, server_default=""),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("messages", sa.Column("route", sa.String(16), nullable=True))
    op.add_column("messages", sa.Column("links", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "links")
    op.drop_column("messages", "route")
    op.drop_table("service_links")
