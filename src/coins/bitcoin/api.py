import asyncio
from typing import ClassVar, TypedDict

from common.http import ApiClient


class Block(TypedDict):
    """The fields of mempool.space's block JSON that we use."""
    height: int
    timestamp: int  # unix seconds


class Client(ApiClient):
    # btc.com's chain.api.btc.com was shut down (domain no longer resolves);
    # mempool.space provides a free, keyless public API instead.
    BASE_URL: ClassVar[str] = 'https://mempool.space/api'

    async def get_last_block_height(self) -> int:
        return int(await self._get_text('blocks/tip/height'))

    async def get_block(self, height: int) -> Block:
        block_hash = await self._get_text(f'block-height/{height}')
        return await self._get_json(f'block/{block_hash}')

    async def get_blocks_info(self, heights: list[int]) -> list[Block]:
        return list(await asyncio.gather(*(self.get_block(height) for height in heights)))
