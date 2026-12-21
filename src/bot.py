import asyncio
import logging

import httpx

from src.api.shop_backend.client import ShopApi, error_message
from src.api.vk import VkApi, command
from src.handlers.dialog import allowed, handle, menu
from src.kb import Reply
from src.settings import settings

log = logging.getLogger(__name__)


async def dispatch(uid: int, msg: dict, photo: bytes | None = None) -> Reply:
    if not allowed(uid):
        return Reply('Доступ запрещён', [])
    try:
        action, ref = command(msg)
        return await handle(uid, ShopApi(uid), action, ref, photo)
    except httpx.HTTPStatusError as exc:
        return Reply(error_message(exc), menu())
    except httpx.HTTPError:
        return Reply('Сервис недоступен. Повторите запрос позже', menu())
    except (ValueError, KeyError, IndexError, TypeError, ArithmeticError):
        return Reply('Проверьте данные или откройте меню заново', menu())


async def process(api: VkApi, event: dict) -> None:
    if event.get('type') != 'message_new' or event.get('group_id') != settings.vk_group_id:
        return
    msg = event['object']['message']
    uid = msg['from_id']
    if uid <= 0 or uid != msg['peer_id'] or msg.get('out'):
        return
    reply = await dispatch(uid, msg)
    await api.send(uid, reply)
    for button in reply.buttons:
        if button.action == 'check' and (uid, button.ref) not in pending:
            key = (uid, button.ref)
            pending[key] = asyncio.create_task(watch(api, uid, button.ref))
            pending[key].add_done_callback(lambda _, k=key: pending.pop(k, None))


pending: dict[tuple[int, str], asyncio.Task] = {}


async def watch(api: VkApi, uid: int, oid: str) -> None:
    client = ShopApi(uid)
    for _ in range(40):
        await asyncio.sleep(15)
        try:
            payment = await client.request('GET', f'/orders/{oid}/payments/current')
            if payment['status'] != 'PENDING':
                reply = await handle(uid, client, 'order', oid, None)
                await api.send(uid, reply)
                return
        except (httpx.HTTPError, RuntimeError, ValueError, KeyError):
            log.warning('Не удалось проверить результат оплаты')


async def run():
    if not settings.vk_token.get_secret_value() or settings.vk_group_id <= 0:
        raise RuntimeError('Задайте VK_TOKEN и VK_GROUP_ID')
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        api = VkApi(client)
        server = None
        while True:
            try:
                if not server:
                    server = await api.server()
                for event in await api.updates(server):
                    try:
                        await process(api, event)
                    except (httpx.HTTPError, ValueError, RuntimeError, KeyError, TypeError) as exc:
                        log.warning('VK event: %s', type(exc).__name__)
            except (httpx.HTTPError, ValueError, RuntimeError, KeyError) as exc:
                log.warning('Long Poll: %s', type(exc).__name__)
                await asyncio.sleep(3)
