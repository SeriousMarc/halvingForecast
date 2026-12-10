"""Minimal async JSON-RPC client for Substrate chains (Polkadot, Bittensor)."""
from datetime import UTC, datetime
from typing import ClassVar

from common.http import ApiClient

# Storage keys are twox128(pallet) + twox128(item); precomputed with xxhash.
TIMESTAMP_NOW = '0xf0c365c3cf59d671eb72da0e7a4113c49f1f0515f462cdcf84e0f1d6045dfcbb'


def le_int(hex_value: str | None) -> int:
    """Decode a SCALE little-endian unsigned integer from a hex storage value."""
    return int.from_bytes(bytes.fromhex(hex_value[2:]), 'little') if hex_value else 0


class SubstrateClient(ApiClient):
    """Base for a chain's `Client`; subclasses set `BASE_URL` to the node's RPC URL."""
    TIMEOUT: ClassVar[float] = 20

    async def head_number(self) -> int:
        return int((await self._rpc('chain_getHeader'))['number'], 16)

    async def block_hash(self, number: int) -> str:
        return await self._rpc('chain_getBlockHash', number)

    async def storage_int(self, key: str, block_hash: str | None = None) -> int:
        params = [key, block_hash] if block_hash else [key]
        return le_int(await self._rpc('state_getStorage', *params))

    async def block_time(self, block_hash: str) -> datetime:
        """Block timestamp as naive UTC datetime."""
        millis = await self.storage_int(TIMESTAMP_NOW, block_hash)
        return datetime.fromtimestamp(millis / 1000, UTC).replace(tzinfo=None)
