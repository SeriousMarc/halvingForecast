from typing import ClassVar

from common.substrate import SubstrateClient

TOTAL_ISSUANCE = '0xc2261276cc9d1f8598ea4b6a74b15c2f57c875e4cff74148e4628f264b974c80'  # Balances.TotalIssuance
PLANCK = 1e10  # 1 DOT = 1e10 planck


class Client(SubstrateClient):
    # Balances moved from the relay chain to Asset Hub, so total supply is read there.
    BASE_URL: ClassVar[str] = 'https://polkadot-asset-hub-rpc.polkadot.io'

    async def get_total_issuance(self) -> float:
        """Current total DOT supply."""
        return await self.storage_int(TOTAL_ISSUANCE) / PLANCK
