from datetime import UTC, datetime
from typing import ClassVar

from common.http import ApiClient

SOMPI = 1e8  # 1 KAS = 1e8 sompi


class Client(ApiClient):
    BASE_URL: ClassVar[str] = 'https://api.kaspa.org'

    async def get_block_reward(self) -> float:
        """Current reward per block, in KAS."""
        return (await self._get_json('info/blockreward'))['blockreward']

    async def get_supply(self) -> tuple[float, float]:
        """(circulating, max) supply in KAS."""
        info = await self._get_json('info/coinsupply')
        return int(info['circulatingSupply']) / SOMPI, int(info['maxSupply']) / SOMPI

    async def get_next_reduction(self) -> tuple[datetime, float]:
        """(naive UTC date, new reward per block in KAS) of the next monthly reduction."""
        info = await self._get_json('info/halving')
        date = datetime.fromtimestamp(info['nextHalvingTimestamp'], UTC).replace(tzinfo=None)
        return date, info['nextHalvingAmount']
