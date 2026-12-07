# import logging
from decimal import Decimal

# import time
# from typing import Literal
# import concurrent
# import requests as rq
from functools import wraps

# from flask import current_app
from werkzeug.routing import BaseConverter

# import requests

# from .config import config, get_contract_address
from .logging import logger


def chain_head(w3) -> int:
    """Return current chain head as int (safe after web3 batch_requests)."""
    value = w3.eth.get_block_number()
    if isinstance(value, tuple):
        value = value[0]
    return int(value)


def _is_insufficient_funds(exc: BaseException) -> bool:
    message = getattr(exc, "message", None)
    text = str(exc) if not message else f"{message} {exc}"
    return "insufficient funds" in text.lower()


def estimate_value_transfer_gas(w3, from_addr, to_addr, value_wei) -> int:
    """Gas for a native transfer of ``value_wei`` from ``from_addr`` to ``to_addr``.

    A zero-value estimate is not used. After Glamsterdam (EIP-2780 / EIP-8037)
    a value-0 call can cost 15,000 gas, while any positive value needs at least
    21,000, and the first transfer into an empty account adds the account-creation
    cost. The node is asked for the real value and destination. If that
    simulation is rejected because value plus gas exceeds the balance, the same
    destination is retried with 1 wei, which still selects the value-transfer
    schedule. Any other failure is raised unchanged.
    """
    value_wei = int(value_wei)

    def _estimate(amount: int) -> int:
        return int(
            w3.eth.estimate_gas(
                {
                    "from": w3.to_checksum_address(from_addr),
                    "to": w3.to_checksum_address(to_addr),
                    "value": amount,
                }
            )
        )

    if value_wei > 1:
        try:
            return _estimate(value_wei)
        except Exception as exc:
            if not _is_insufficient_funds(exc):
                raise
            logger.warning(
                "Gas estimate for %s wei from %s to %s failed (%s); retrying with 1 wei",
                value_wei,
                from_addr,
                to_addr,
                exc,
            )
    return _estimate(1)


def tx_input_hex(transaction) -> str:
    """Return transaction input as lowercase hex string without 0x prefix.

    Handles both web3 v5 (str) and v6+ (HexBytes) input formats.
    """
    if isinstance(transaction, dict):
        tx_input = transaction.get("input")
    else:
        tx_input = getattr(transaction, "input", None)
    if not tx_input:
        return ""
    if isinstance(tx_input, str):
        return tx_input[2:].lower() if tx_input.startswith("0x") else tx_input.lower()
    return tx_input.hex().lower()


class DecimalConverter(BaseConverter):

    def to_python(self, value):
        return Decimal(value)

    def to_url(self, value):
        return BaseConverter.to_url(value)


def skip_if_running(f):
    task_name = f"{f.__module__}.{f.__name__}"

    @wraps(f)
    def wrapped(self, *args, **kwargs):
        workers = self.app.control.inspect().active()

        for worker, tasks in workers.items():
            for task in tasks:
                if (
                    task_name == task["name"]
                    and tuple(args) == tuple(task["args"])
                    and kwargs == task["kwargs"]
                    and self.request.id != task["id"]
                ):
                    logger.debug(
                        f"task {task_name} ({args}, {kwargs}) is running on {worker}, skipping"
                    )

                    return None
        logger.debug(f"task {task_name} ({args}, {kwargs}) is allowed to run")
        return f(self, *args, **kwargs)

    return wrapped
