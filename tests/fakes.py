"""A fake Solana JSON-RPC node for tests.

Responses follow the shape of the real JSON-RPC API. No test talks to the internet.
"""

import base64
import json
from typing import Any

import httpx

RPC_HOST = "rpc.test"
RPC_SECRET = "fake-rpc-api-key"  # gitleaks:allow - made-up value used to test redaction
RPC_URL = f"https://{RPC_HOST}/?api-key={RPC_SECRET}"
ZERO_BLOCKHASH = "11111111111111111111111111111111"


def token_account(mint: str, amount: int, decimals: int) -> dict[str, Any]:
    return {
        "pubkey": "irrelevant",
        "account": {
            "data": {
                "parsed": {
                    "info": {
                        "mint": mint,
                        "tokenAmount": {"amount": str(amount), "decimals": decimals},
                    }
                }
            }
        },
    }


class FakeChain:
    def __init__(self) -> None:
        self.balances: dict[str, int] = {}
        self.transactions: dict[str, list[str]] = {}  # signature -> log lines
        self.failed_transactions: set[str] = set()
        self.accounts: dict[str, tuple[str, bytes]] = {}  # address -> (owner, data)
        self.account_lamports: dict[str, int] = {}
        self.token_accounts: dict[str, list[dict[str, Any]]] = {}  # per program ID
        self.signatures: dict[str, list[dict[str, Any]]] = {}  # per address
        self.signature_statuses: dict[str, dict[str, Any] | None] = {}
        self.priority_fees: list[int] = [0, 1000, 5000]
        self.simulation: dict[str, Any] = {
            "err": None,
            "logs": ["Program 11111111111111111111111111111111 success"],
            "unitsConsumed": 150,
        }
        self.fee_for_message: int | None = 5000
        self.block_height = 0
        self.rpc_status_queue: list[int] = []  # HTTP status for the next RPC calls
        self.rpc_exception: Exception | None = None
        self.rpc_error: dict[str, Any] | None = None
        self.rpc_calls: list[tuple[str, list[Any]]] = []
        self.rpc_requests = 0
        self.invalid_json = False

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != RPC_HOST:
            raise AssertionError(f"Unexpected outbound call: {request.url.host}")

        self.rpc_requests += 1
        if self.rpc_exception:
            raise self.rpc_exception
        if self.rpc_status_queue:
            return httpx.Response(self.rpc_status_queue.pop(0), text="disturbed")
        if self.invalid_json:
            return httpx.Response(200, text="<html>not json</html>")

        body = json.loads(request.content)
        method, params = body["method"], body["params"]
        self.rpc_calls.append((method, params))
        if self.rpc_error:
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": body["id"], "error": self.rpc_error}
            )
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": body["id"], "result": self._result(method, params)}
        )

    def _result(self, method: str, params: list[Any]) -> Any:
        context = {"slot": 300_000_000}
        match method:
            case "getSlot":
                return 300_000_000
            case "getBalance":
                return {"context": context, "value": self.balances.get(params[0], 0)}
            case "getSignaturesForAddress":
                return self.signatures.get(params[0], [])[: params[1]["limit"]]
            case "getTransaction":
                logs = self.transactions.get(params[0])
                if logs is None:
                    return None
                err = (
                    {"InstructionError": [0, "Custom"]}
                    if params[0] in self.failed_transactions
                    else None
                )
                return {"slot": 1, "meta": {"err": err, "logMessages": logs}}
            case "getAccountInfo":
                account = self.accounts.get(params[0])
                if account is None:
                    return {"context": context, "value": None}
                owner, data = account
                encoded = [base64.b64encode(data).decode(), "base64"]
                lamports = self.account_lamports.get(params[0], 2_039_280)
                value = {"owner": owner, "data": encoded, "lamports": lamports}
                return {"context": context, "value": value}
            case "getTokenAccountsByOwner":
                accounts = self.token_accounts.get(params[1]["programId"], [])
                return {"context": context, "value": accounts}
            case "getLatestBlockhash":
                value = {"blockhash": ZERO_BLOCKHASH, "lastValidBlockHeight": 1}
                return {"context": context, "value": value}
            case "getFeeForMessage":
                return {"context": context, "value": self.fee_for_message}
            case "getRecentPrioritizationFees":
                return [
                    {"slot": i, "prioritizationFee": f} for i, f in enumerate(self.priority_fees)
                ]
            case "simulateTransaction":
                return {"context": context, "value": self.simulation}
            case "getBlockHeight":
                return self.block_height
            case "getSignatureStatuses":
                return {
                    "context": context,
                    "value": [self.signature_statuses.get(sig) for sig in params[0]],
                }
        raise AssertionError(f"The fake node does not know {method}")
