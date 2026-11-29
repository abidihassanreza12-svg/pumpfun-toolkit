from collections.abc import AsyncIterator

import httpx
import pytest

from pumpfun_toolkit.rpc import SolanaRpcClient
from tests.fakes import RPC_URL, FakeChain


@pytest.fixture
def chain() -> FakeChain:
    return FakeChain()


@pytest.fixture
async def rpc(chain: FakeChain) -> AsyncIterator[SolanaRpcClient]:
    async with httpx.AsyncClient(transport=chain.transport()) as http:
        yield SolanaRpcClient(RPC_URL, http, max_retries=2, backoff_seconds=0)
