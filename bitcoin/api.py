import requests

# btc.com's chain.api.btc.com was shut down (domain no longer resolves);
# mempool.space provides a free, keyless public API instead.
BASE_URL = 'https://mempool.space/api'
TIMEOUT = 15


class Client:
    @staticmethod
    def _get(path):
        response = requests.get(f'{BASE_URL}/{path}', timeout=TIMEOUT)
        response.raise_for_status()
        return response

    @classmethod
    def get_last_block_height(cls):
        return int(cls._get('blocks/tip/height').text)

    @classmethod
    def get_block(cls, height):
        block_hash = cls._get(f'block-height/{height}').text.strip()
        return cls._get(f'block/{block_hash}').json()

    @classmethod
    def get_blocks_info(cls, heights):
        return [cls.get_block(height) for height in heights]
