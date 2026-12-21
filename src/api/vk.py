import json
import secrets
from urllib.parse import urlparse

import httpx

from src.kb import Reply
from src.settings import settings


class VkApi:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client

    async def call(self, method: str, **kwargs):
        r = await self.client.post(
            'https://api.vk.com/method/' + method,
            data={**kwargs, 'access_token': settings.vk_token.get_secret_value(), 'v': settings.vk_version},
        )
        r.raise_for_status()
        data = r.json()
        if 'error' in data:
            raise RuntimeError('VK API ' + str(data['error']['error_code']))
        return data['response']

    async def upload(self, peer: int, body: bytes) -> str:
        server = await self.call('photos.getMessagesUploadServer', peer_id=peer)
        png = body.startswith(b'\x89PNG')
        name, mime = ('phone.png', 'image/png') if png else ('phone.jpg', 'image/jpeg')
        r = await self.client.post(server['upload_url'], files={'photo': (name, body, mime)})
        r.raise_for_status()
        payload = r.json()
        saved = await self.call('photos.saveMessagesPhoto', **{k: payload[k] for k in ('server', 'photo', 'hash')})
        photo = saved[0]
        return f'photo{photo["owner_id"]}_{photo["id"]}'

    async def send(self, peer: int, reply: Reply) -> None:
        data = {'peer_id': peer, 'message': reply.text[:4000], 'random_id': secrets.randbelow(2**31 - 1) + 1}
        if reply.buttons:
            data['keyboard'] = reply.keyboard()
        if reply.photo:
            try:
                data['attachment'] = await self.upload(peer, reply.photo)
            except (httpx.HTTPError, RuntimeError, KeyError, ValueError):
                data['message'] += '\nФото временно недоступно'
        await self.call('messages.send', **data)

    async def photo(self, msg: dict) -> bytes | None:
        for obj in msg.get('attachments', []):
            if obj.get('type') != 'photo':
                continue
            sizes = obj['photo']['sizes']
            url = max(sizes, key=lambda x: x['width'])['url']
            u = urlparse(url)
            if u.scheme != 'https' or not (u.hostname or '').endswith(
                ('.userapi.com', '.vk.com', '.vk-cdn.net', '.vkuserphoto.ru', '.vk.ru')
            ):
                raise ValueError
            async with self.client.stream('GET', url) as r:
                r.raise_for_status()
                result = bytearray()
                async for data in r.aiter_bytes():
                    result.extend(data)
                    if len(result) > 5242880:
                        raise ValueError
                return bytes(result)
        return None

    async def server(self):
        return await self.call('groups.getLongPollServer', group_id=settings.vk_group_id)

    async def updates(self, server: dict):
        params = {'act': 'a_check', 'key': server['key'], 'ts': server['ts'], 'wait': 25}
        r = await self.client.get(server['server'], params=params, timeout=35)
        r.raise_for_status()
        batch = r.json()
        failure = batch.get('failed')
        if failure in {2, 3}:
            new_server = await self.server()
            if failure == 2:
                new_server['ts'] = server['ts']
            server.update(new_server)
            return []
        if failure and failure != 1:
            raise RuntimeError('VK Long Poll error')
        server['ts'] = batch['ts']
        return batch.get('updates', [])


def command(msg: dict) -> tuple[str, str]:
    if msg.get('payload'):
        data = msg['payload']
        if isinstance(data, str):
            data = json.loads(data)
        if isinstance(data, dict) and isinstance(data.get('a'), str) and isinstance(data.get('r', ''), str):
            return data['a'], data.get('r', '')
    return 'text', msg.get('text', '').strip()
