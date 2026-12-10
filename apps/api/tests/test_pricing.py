from decimal import Decimal
from types import SimpleNamespace

import pytest

from emporia_api.pricing import settle_run_cost


def make_run(input_rate=Decimal("2"), output_rate=Decimal("8")):
    return SimpleNamespace(
        input_price_usd_per_million_tokens=input_rate,
        output_price_usd_per_million_tokens=output_rate,
        estimated_cost_usd=Decimal("99"),
    )


def test_settle_run_cost_uses_decimal_arithmetic():
    run = make_run()
    result = settle_run_cost(run, 123, 45)

    assert result == Decimal("0.000606")
    assert run.estimated_cost_usd == result


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens"),
    [
        (-1, 5),
        (5, -1),
        (True, 5),
        (5, False),
        (1.5, 5),
        ("12", 5),
        (None, 5),
        (5, None),
    ],
)
def test_settle_run_cost_marks_invalid_usage_unpriced(
    prompt_tokens, completion_tokens
):
    run = make_run()

    assert settle_run_cost(run, prompt_tokens, completion_tokens) is None
    assert run.estimated_cost_usd is None


@pytest.mark.parametrize(
    ("input_rate", "output_rate"),
    [
        (Decimal("-0.01"), Decimal(1)),
        (Decimal("NaN"), Decimal(1)),
        (Decimal("Infinity"), Decimal(1)),
        ("not-a-rate", "1"),
        (None, Decimal(1)),
        (Decimal(1), None),
    ],
)
def test_settle_run_cost_marks_invalid_price_snapshots(
    input_rate, output_rate
):
    run = make_run(input_rate, output_rate)

    assert settle_run_cost(run, 100, 50) is None
    assert run.estimated_cost_usd is None


def test_settle_run_cost_accepts_zero_rates_and_zero_usage():
    run = make_run(Decimal(0), Decimal(0))

    assert settle_run_cost(run, 0, 0) == Decimal(0)
    assert run.estimated_cost_usd == Decimal(0)


def test_settle_run_cost_marks_decimal_overflow_unpriced():
    run = make_run()

    assert settle_run_cost(run, 10**1_000_000, 0) is None
    assert run.estimated_cost_usd is None
