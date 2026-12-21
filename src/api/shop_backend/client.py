from httpx import AsyncClient, HTTPStatusError

from src.settings import settings


class ShopApi:
    def __init__(self, vk_id: int):
        self.headers = {'X-Service-Key': settings.service_key, 'X-VK-ID': str(vk_id)}

    async def request(self, method: str, url: str, **kwargs):
        async with AsyncClient(base_url=settings.shop_backend_api_url, headers=self.headers, timeout=18) as client:
            response = await client.request(method, url, **kwargs)
            response.raise_for_status()
            if response.headers.get('content-type', '').startswith('image/'):
                return response.content
            return response.json()


def error_message(exc: HTTPStatusError) -> str:
    try:
        detail = exc.response.json().get('detail')
    except (ValueError, AttributeError):
        detail = None
    return detail if isinstance(detail, str) else 'Проверьте введённые данные'
