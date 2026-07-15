import pytest

from fpga_fix_protocol_parser.fix import order_intent, parse_fix


def test_parse_fix_pipe_delimited_message():
    fields = parse_fix("8=FIX.4.2|35=D|55=NVDA|54=1|38=100|44=125.50|")

    assert fields["35"] == "D"
    assert fields["55"] == "NVDA"


def test_order_intent_normalizes_side_and_values():
    intent = order_intent("35=D|55=MU|54=2|38=50|44=91.25|")

    assert intent.side == "sell"
    assert intent.quantity == 50
    assert intent.price == 91.25


def test_order_intent_rejects_missing_tags():
    with pytest.raises(ValueError, match="missing required tags"):
        order_intent("35=D|55=SPY|54=1|")
