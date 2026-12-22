"""Persist direct AI chat usage and immutable model cost snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "0012_persisted_chat_usage"
down_revision = "0011_workspace_model_costs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_chat_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=120), nullable=False),
        sa.Column("actor_user_id", sa.String(length=120), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("requested_max_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("budget_charged_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("input_price_usd_per_million_tokens", sa.Numeric(20, 10), nullable=True),
        sa.Column("output_price_usd_per_million_tokens", sa.Numeric(20, 10), nullable=True),
        sa.Column("estimated_cost_usd", sa.Numeric(30, 16), nullable=True),
        sa.Column("provider_request_id", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_chat_runs_workspace_id", "ai_chat_runs", ["workspace_id"])
    op.create_index(
        "ix_ai_chat_runs_workspace_created", "ai_chat_runs", ["workspace_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_ai_chat_runs_workspace_created", table_name="ai_chat_runs")
    op.drop_index("ix_ai_chat_runs_workspace_id", table_name="ai_chat_runs")
    op.drop_table("ai_chat_runs")
