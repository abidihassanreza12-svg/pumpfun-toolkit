"""Read-only RPC client against a fake node."""

import logging

import httpx
import pytest

from pumpfun_toolkit.constants import TOKEN_2022_PROGRAM_ID, TOKEN_PROGRAM_ID
from pumpfun_toolkit.errors import MethodNotAllowedError, PumpfunToolkitError, SolanaRpcError
from pumpfun_toolkit.rpc import READ_ONLY_METHODS, SolanaRpcClient, TokenBalance
from tests.fakes import RPC_SECRET, RPC_URL, FakeChain, token_account

OWNER = "D2kZrjgSPLvqZHhsdwzTBsjnmoHYzC7DWQEiFLYNC9Nx"
MINT_A = "So11111111111111111111111111111111111111112"
MINT_B = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


async def test_balance_and_slot(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.balances[OWNER] = 1_234_567_890
    assert await rpc.get_balance(OWNER) == 1_234_567_890
    assert await rpc.get_balance("unknown") == 0
    slot, latency = await rpc.ping()
    assert slot == 300_000_000 and latency >= 0
    assert chain.rpc_calls[0] == ("getBalance", [OWNER, {"commitment": "confirmed"}])


async def test_token_balances_are_merged_across_programs(
    rpc: SolanaRpcClient, chain: FakeChain
) -> None:
    chain.token_accounts[TOKEN_PROGRAM_ID] = [
        token_account(MINT_B, 2_500_000, 6),
        token_account(MINT_B, 500_000, 6),  # second account of the same token
        token_account(MINT_A, 0, 9),  # empty, omitted
        {"account": {"data": "broken"}},  # unexpected layout, skipped
    ]
    chain.token_accounts[TOKEN_2022_PROGRAM_ID] = [token_account(MINT_A, 42, 0)]

    balances = await rpc.get_token_balances(OWNER)

    assert balances == [TokenBalance(MINT_B, 3_000_000, 6), TokenBalance(MINT_A, 42, 0)]
    assert [t.ui_amount for t in balances] == ["3", "42"]
    programs = [params[1]["programId"] for _, params in chain.rpc_calls]
    assert programs == [TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID]


def test_ui_amount_formatting() -> None:
    assert TokenBalance("m", 1_500_000, 6).ui_amount == "1.5"
    assert TokenBalance("m", 1, 9).ui_amount == "0.000000001"
    assert TokenBalance("m", 0, 6).ui_amount == "0"


async def test_account_data_and_lamports(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.accounts["acc"] = (TOKEN_PROGRAM_ID, b"\x01\x02")
    chain.account_lamports["acc"] = 99
    assert await rpc.get_account_data("acc") == (TOKEN_PROGRAM_ID, b"\x01\x02")
    assert await rpc.get_account_lamports("acc") == 99
    assert await rpc.get_account_data("missing") is None
    assert await rpc.get_account_lamports("missing") is None


async def test_transaction_logs(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.transactions["ok"] = ["Program log: hi"]
    chain.transactions["bad"] = ["Program log: boom"]
    chain.failed_transactions.add("bad")
    assert await rpc.get_transaction_logs("ok") == ["Program log: hi"]
    assert await rpc.get_transaction_logs("bad") is None
    assert await rpc.get_transaction_logs("unknown") is None
    _, params = chain.rpc_calls[0]
    assert params[1]["maxSupportedTransactionVersion"] == 1


async def test_signatures_limit_is_clamped(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.signatures[OWNER] = [{"signature": f"s{i}"} for i in range(5)]
    assert len(await rpc.get_signatures_for_address(OWNER, limit=2)) == 2
    await rpc.get_signatures_for_address(OWNER, limit=5000)
    await rpc.get_signatures_for_address(OWNER, limit=0)
    limits = [params[1]["limit"] for _, params in chain.rpc_calls]
    assert limits == [2, 1000, 1]


async def test_signature_status_and_block_height(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.signature_statuses["sig"] = {"confirmationStatus": "finalized", "err": None}
    chain.block_height = 77
    status = await rpc.get_signature_status("sig")
    assert status is not None and status.confirmed and status.error is None
    assert await rpc.get_signature_status("unknown") is None
    assert await rpc.get_block_height() == 77
    assert await rpc.get_blockhash_with_expiry() == ("11111111111111111111111111111111", 1)


async def test_retries_on_rate_limit_then_succeeds(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.rpc_status_queue = [429, 503]
    assert await rpc.get_slot() == 300_000_000
    assert chain.rpc_requests == 3


async def test_gives_up_after_retries(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.rpc_exception = httpx.ConnectTimeout("too slow")
    with pytest.raises(SolanaRpcError, match="timeout") as info:
        await rpc.get_slot()
    assert chain.rpc_requests == 3
    assert info.value.details == {"method": "getSlot", "attempts": 3}


async def test_rpc_error_is_not_retried(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.rpc_error = {"code": -32602, "message": "Invalid param"}
    with pytest.raises(SolanaRpcError, match="Invalid param") as info:
        await rpc.get_balance(OWNER)
    assert chain.rpc_requests == 1
    assert info.value.details["rpc_code"] == -32602


async def test_unexpected_http_status_is_an_error(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.rpc_status_queue = [401]
    with pytest.raises(SolanaRpcError, match="HTTP 401"):
        await rpc.get_slot()
    assert chain.rpc_requests == 1


async def test_invalid_json_is_an_error(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.invalid_json = True
    with pytest.raises(SolanaRpcError, match="valid response"):
        await rpc.get_slot()


async def test_errors_and_logs_never_contain_the_endpoint(
    rpc: SolanaRpcClient, chain: FakeChain, caplog: pytest.LogCaptureFixture
) -> None:
    chain.rpc_exception = httpx.ConnectError(f"connection to {RPC_URL} failed")
    with caplog.at_level(logging.DEBUG), pytest.raises(SolanaRpcError) as info:
        await rpc.get_slot()
    assert RPC_SECRET not in info.value.message
    assert RPC_SECRET not in str(info.value)
    assert RPC_SECRET not in str(info.value.details)
    assert RPC_SECRET not in caplog.text
    assert RPC_SECRET not in repr(rpc)


@pytest.mark.parametrize("method", ["sendTransaction", "requestAirdrop", "sendRawTransaction"])
async def test_state_changing_methods_are_refused(
    rpc: SolanaRpcClient, chain: FakeChain, method: str
) -> None:
    with pytest.raises(MethodNotAllowedError):
        await rpc.call(method, ["AAAA"])
    assert chain.rpc_requests == 0  # nothing left the process


def test_allowlist_contains_no_sending_method() -> None:
    assert not [m for m in READ_ONLY_METHODS if m.startswith(("send", "request"))]


def test_client_has_no_send_api() -> None:
    assert not [name for name in dir(SolanaRpcClient) if "send" in name.lower()]


async def test_simulation_never_verifies_or_sends(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    result = await rpc.simulate_transaction("QUJD")
    assert result.ok and result.units_consumed == 150
    method, params = chain.rpc_calls[0]
    assert method == "simulateTransaction"
    assert params[1]["sigVerify"] is False
    assert params[1]["replaceRecentBlockhash"] is True


async def test_failed_simulation_is_reported(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    chain.simulation = {"err": {"InstructionError": [0, "Custom"]}, "logs": None}
    result = await rpc.simulate_transaction("QUJD")
    assert not result.ok
    assert result.error == {"InstructionError": [0, "Custom"]}
    assert result.logs == [] and result.units_consumed is None


async def test_fee_for_message_and_priority_fees(rpc: SolanaRpcClient, chain: FakeChain) -> None:
    assert await rpc.get_fee_for_message("QUJD") == 5000
    chain.fee_for_message = None
    assert await rpc.get_fee_for_message("QUJD") is None
    assert await rpc.get_recent_prioritization_fees() == [0, 1000, 5000]
    assert await rpc.get_latest_blockhash() == "11111111111111111111111111111111"


async def test_owned_http_client_is_closed(chain: FakeChain) -> None:
    client = SolanaRpcClient(RPC_URL)
    async with client:
        pass
    assert client._http.is_closed

    async with httpx.AsyncClient(transport=chain.transport()) as http:
        async with SolanaRpcClient(RPC_URL, http) as shared:
            assert await shared.get_slot() == 300_000_000
        assert not http.is_closed  # a client passed in by the caller stays open


def test_all_errors_share_a_base_class() -> None:
    assert issubclass(SolanaRpcError, PumpfunToolkitError)
    assert issubclass(MethodNotAllowedError, PumpfunToolkitError)
