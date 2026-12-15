from decimal import Decimal
from unittest.mock import MagicMock

from app.utils import (
    DecimalConverter,
    chain_head,
    estimate_value_transfer_gas,
    skip_if_running,
)


class TestChainHead:
    def test_returns_int_from_get_block_number(self):
        w3 = MagicMock()
        w3.eth.get_block_number.return_value = 12345
        assert chain_head(w3) == 12345

    def test_unwraps_tuple_from_batch_quirk(self):
        w3 = MagicMock()
        w3.eth.get_block_number.return_value = (999,)
        assert chain_head(w3) == 999


class TestEstimateValueTransferGas:
    def test_estimates_the_real_value_and_destination(self):
        w3 = MagicMock()
        w3.to_checksum_address.side_effect = lambda addr: addr
        w3.eth.estimate_gas.return_value = 204600

        gas = estimate_value_transfer_gas(w3, "0xFrom", "0xTo", 10**18)

        assert gas == 204600
        w3.eth.estimate_gas.assert_called_once_with(
            {"from": "0xFrom", "to": "0xTo", "value": 10**18}
        )

    def test_retries_with_one_wei_when_full_value_estimate_is_rejected(self):
        w3 = MagicMock()
        w3.to_checksum_address.side_effect = lambda addr: addr
        w3.eth.estimate_gas.side_effect = [ValueError("insufficient funds"), 21000]

        gas = estimate_value_transfer_gas(w3, "0xFrom", "0xTo", 5 * 10**18)

        assert gas == 21000
        assert w3.eth.estimate_gas.call_args_list[1].args[0]["value"] == 1

    def test_retries_provider_insufficient_funds_error(self):
        from web3.exceptions import Web3RPCError

        w3 = MagicMock()
        w3.to_checksum_address.side_effect = lambda addr: addr
        w3.eth.estimate_gas.side_effect = [
            Web3RPCError("insufficient funds for gas * price + value"),
            21000,
        ]

        gas = estimate_value_transfer_gas(w3, "0xFrom", "0xTo", 5 * 10**18)

        assert gas == 21000
        assert w3.eth.estimate_gas.call_count == 2

    def test_does_not_retry_other_estimate_failures(self):
        w3 = MagicMock()
        w3.to_checksum_address.side_effect = lambda addr: addr
        w3.eth.estimate_gas.side_effect = ValueError("execution reverted")

        try:
            estimate_value_transfer_gas(w3, "0xFrom", "0xTo", 5 * 10**18)
        except ValueError as exc:
            assert str(exc) == "execution reverted"
        else:
            raise AssertionError("expected the original estimate error")

        w3.eth.estimate_gas.assert_called_once()

    def test_zero_value_is_estimated_as_one_wei(self):
        w3 = MagicMock()
        w3.to_checksum_address.side_effect = lambda addr: addr
        w3.eth.estimate_gas.return_value = 21000

        estimate_value_transfer_gas(w3, "0xFrom", "0xTo", 0)

        w3.eth.estimate_gas.assert_called_once_with(
            {"from": "0xFrom", "to": "0xTo", "value": 1}
        )


class TestDecimalConverter:
    def test_to_python_converts_string_to_decimal(self):
        converter = DecimalConverter(None)
        assert converter.to_python("1.25") == Decimal("1.25")


class TestSkipIfRunning:
    def test_skips_when_same_task_already_active(self):
        @skip_if_running
        def sample_task(self, arg):
            return "executed"

        self_mock = MagicMock()
        self_mock.request.id = "current-id"
        self_mock.app.control.inspect.return_value.active.return_value = {
            "worker1": [
                {
                    "id": "other-id",
                    "name": f"{sample_task.__module__}.{sample_task.__name__}",
                    "args": ("x",),
                    "kwargs": {},
                }
            ],
        }

        assert sample_task(self_mock, "x") is None

    def test_runs_when_no_duplicate_task(self):
        @skip_if_running
        def sample_task(self, value):
            return value * 2

        self_mock = MagicMock()
        self_mock.request.id = "current-id"
        self_mock.app.control.inspect.return_value.active.return_value = {}

        assert sample_task(self_mock, 3) == 6
