from datetime import datetime
from typing import ClassVar

from common.substrate import SubstrateClient

TOTAL_ISSUANCE = '0x658faa385070e074c85bf6b568cf055557c875e4cff74148e4628f264b974c80'  # SubtensorModule.TotalIssuance
RAO = 1e9  # 1 TAO = 1e9 rao


class Client(SubstrateClient):
    # The public entrypoint node is pruned; the archive node keeps historical state,
    # which is needed to find the block where issuance crossed a halving threshold.
    BASE_URL: ClassVar[str] = 'https://archive.chain.opentensor.ai'

    async def get_head_number(self) -> int:
        return await self.head_number()

    async def get_issuance(self, number: int) -> float:
        return await self.storage_int(TOTAL_ISSUANCE, await self.block_hash(number)) / RAO

    async def get_block_time(self, number: int) -> datetime:
        return await self.block_time(await self.block_hash(number))
