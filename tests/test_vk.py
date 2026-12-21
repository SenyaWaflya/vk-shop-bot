import json
import os
from urllib.parse import parse_qs

import httpx
import pytest

os.environ.update(
    SERVICE_KEY='only-local-test', ADMIN_IDS='[10002]', VK_GROUP_ID='44', VK_TOKEN='', LOCAL_UI='1', DEMO_VK_ID='10002'
)

from src.api.shop_backend.client import ShopApi
from src.api.vk import VkApi
from src.bot import dispatch, process


async def test_vk_roundtrip():
    sent = []

    def mock(req):
        if req.url.path.endswith('getLongPollServer'):
            return httpx.Response(
                200, json={'response': {'server': 'https://example.test/events', 'ts': '5', 'key': 'k'}}
            )
        if req.url.path == '/events':
            return httpx.Response(
                200,
                json={
                    'ts': '6',
                    'updates': [
                        {
                            'type': 'message_new',
                            'group_id': 44,
                            'object': {'message': {'peer_id': 10002, 'from_id': 10002, 'text': 'Начать'}},
                        }
                    ],
                },
            )
        assert req.url.path.endswith('messages.send')
        sent.append(parse_qs(req.content.decode()))
        return httpx.Response(200, json={'response': 1})

    async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as http:
        api = VkApi(http)
        server = await api.server()
        event = (await api.updates(server))[0]
        await process(api, event)
        assert server['ts'] == '6'
        await process(api, {**event, 'group_id': 999})
        event['object']['message']['peer_id'] = 200000001
        await process(api, event)
        assert len(sent) == 1 and sent[0]['peer_id'] == ['10002']
        kb = json.loads(sent[0]['keyboard'][0])
        assert kb['inline'] and json.loads(kb['buttons'][0][0]['action']['payload'])['a'] == 'catalog'


@pytest.mark.parametrize('failed', [1, 2, 3])
async def test_longpoll_recovery(failed):
    def mock(request):
        if request.method == 'GET':
            return httpx.Response(200, json={'failed': failed, 'ts': '8'})
        return httpx.Response(200, json={'response': {'server': 'https://example.test/', 'key': 'b', 'ts': '22'}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as http:
        server = {'server': 'https://example.test/', 'ts': '5', 'key': 'a'}
        assert await VkApi(http).updates(server) == []
        assert server['ts'] == {1: '8', 2: '5', 3: '22'}[failed]


async def test_backend_timeout(monkeypatch):
    async def down(*a, **kw):
        raise httpx.ReadTimeout('test')

    monkeypatch.setattr(ShopApi, 'request', down)
    result = await dispatch(10002, {'payload': {'a': 'catalog'}})
    assert 'недоступен' in result.text


async def test_demo():
    from demo import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        assert 'Локальный стенд' in (await client.get('/')).text
        assert (await client.post('/chat', json={'text': 'Начать'})).json()['buttons']


async def test_price_and_id(monkeypatch):
    async def get(self, method, url, **kw):
        assert self.headers['X-VK-ID'] == '10002'
        return [{'brand': 'Марка'}]

    monkeypatch.setattr(ShopApi, 'request', get)
    reply = await dispatch(10002, {'payload': {'a': 'catalog', 'vk_id': 9009}})
    assert 'Марка' in reply.keyboard()


async def test_bad_payload():
    assert 'Проверьте' in (await dispatch(10002, {'payload': {'a': 'product', 'r': '../admin'}})).text
