from __future__ import annotations

from decimal import Decimal, DecimalException, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from emporia_api.models import WorkspaceModelPrice


def snapshot_model_price(session: Session, run: object) -> None:
    """Copy configured workspace rates onto a run before provider execution begins."""
    price = session.scalar(
        select(WorkspaceModelPrice).where(
            WorkspaceModelPrice.workspace_id == run.workspace_id,
            WorkspaceModelPrice.provider == run.provider,
            WorkspaceModelPrice.model == run.model,
        )
    )
    if price is None:
        return
    run.input_price_usd_per_million_tokens = price.input_usd_per_million_tokens
    run.output_price_usd_per_million_tokens = price.output_usd_per_million_tokens


def settle_run_cost(
    run: object,
    prompt_tokens: int | None,
    completion_tokens: int | None,
):
    """Calculate a USD estimate only from complete, finite, non-negative inputs.

    Invalid provider counters or corrupted price snapshots are deliberately treated
    as unpriced rather than producing a misleading financial estimate or failing
    the underlying business execution.
    """
    input_rate = run.input_price_usd_per_million_tokens
    output_rate = run.output_price_usd_per_million_tokens
    if input_rate is None or output_rate is None:
        run.estimated_cost_usd = None
        return None

    counters = (prompt_tokens, completion_tokens)
    if any(
        not isinstance(value, int) or isinstance(value, bool) or value < 0
        for value in counters
    ):
        run.estimated_cost_usd = None
        return None

    try:
        input_rate_decimal = Decimal(str(input_rate))
        output_rate_decimal = Decimal(str(output_rate))
    except (DecimalException, TypeError, ValueError):
        run.estimated_cost_usd = None
        return None

    if (
        not input_rate_decimal.is_finite()
        or not output_rate_decimal.is_finite()
        or input_rate_decimal < 0
        or output_rate_decimal < 0
    ):
        run.estimated_cost_usd = None
        return None

    try:
        amount = (
            Decimal(prompt_tokens) * input_rate_decimal
            + Decimal(completion_tokens) * output_rate_decimal
        ) / Decimal(1_000_000)
    except DecimalException:
        run.estimated_cost_usd = None
        return None

    if not amount.is_finite():
        run.estimated_cost_usd = None
        return None

    run.estimated_cost_usd = amount
    return amount
