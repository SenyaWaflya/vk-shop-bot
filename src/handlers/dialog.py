from decimal import Decimal
from uuid import UUID, uuid4

import httpx

from src.api.shop_backend.client import ShopApi
from src.kb import Button, Reply, pages

STATUS = {'CREATED': 'Создан', 'PENDING_PAYMENT': 'Ожидает оплаты', 'PAID': 'Оплачен', 'CANCELED': 'Отменён'}


def allowed(uid: int) -> bool:
    return uid > 0


def money(value) -> str:
    return f'{Decimal(value):,.2f} ₽'.replace(',', ' ').replace('.', ',')


def menu():
    return [Button('Каталог', 'catalog', color='primary'), Button('Корзина', 'cart'), Button('Мои заказы', 'orders')]


home = Button('Главное меню', 'home')


def page_ref(ref: str):
    key, _, num = ref.rpartition(':')
    page = int(num or 0)
    if not 0 <= page <= 100000:
        raise ValueError
    return key, page


def summary(data: dict) -> str:
    lines = [
        f'{item["title"]}  × {item["quantity"]}  —  {money(Decimal(item["price"]) * item["quantity"])}'
        for item in data['items']
    ]
    return '\n'.join(lines)[:3100] + f'\n\nИтого  {money(data["total_amount"])}'


async def cart(api: ShopApi, confirm: bool = False) -> Reply:
    data = await api.request('GET', '/carts')
    if not data['items']:
        return Reply('Корзина пуста', menu())
    if confirm:
        return Reply(
            'Подтвердите состав заказа\n\n' + summary(data),
            [Button('Подтвердить заказ', 'checkout', data['revision'], 'positive'), Button('Назад', 'cart'), home],
        )
    return Reply(
        'Корзина\n\n' + summary(data),
        [Button('Оформить заказ', 'confirm', color='positive'), Button('Изменить состав', 'modify'), home],
    )


def order_card(data: dict) -> Reply:
    oid = data['id']
    buttons = []
    if data['status'] == 'CREATED':
        buttons = [
            Button('Перейти к оплате', 'pay', oid + ':' + str(uuid4()), 'positive'),
            Button('Отменить заказ', 'cancel', oid, 'negative'),
        ]
    if data['status'] == 'PENDING_PAYMENT':
        buttons = [Button('Проверить оплату', 'check', oid, 'primary')]
    return Reply(
        f'Заказ № {oid[:8]}\n{STATUS[data["status"]]}\n\n' + summary(data),
        [*buttons, Button('Мои заказы', 'orders'), home],
    )


async def handle(uid: int, api: ShopApi, action: str, ref: str, photo: bytes | None = None) -> Reply:
    if action == 'text':
        action = {'каталог': 'catalog', 'корзина': 'cart', 'мои заказы': 'orders'}.get(ref.casefold(), 'home')
        ref = ''
    if action in ('catalog', 'brand'):
        brand, page = page_ref(ref)
        products = await api.request('GET', '/products', params={'brand': brand} if brand else {})
        if not products:
            return Reply('В каталоге пока нет товаров', menu())
        if action == 'catalog':
            rows, nav = pages(sorted({p['brand'] for p in products}), page, 'catalog')
            return Reply('Выберите бренд', [*[Button(b, 'brand', b + ':0') for b in rows], *nav, home])
        rows, nav = pages(products, page, 'brand', brand)
        return Reply(
            brand + ' · Выберите модель', [*[Button(p['title'], 'product', p['id']) for p in rows], *nav, home]
        )
    if action in ('product', 'quantity'):
        pid, _, qty = ref.partition(':')
        pid = str(UUID(pid))
        p = await api.request('GET', '/products/' + pid)
        count = min(max(int(qty or 1), 1), p['quantity'])
        buttons = []
        if count:
            buttons = [
                Button(
                    'Добавить в корзину' if action == 'product' else 'Сохранить количество',
                    'set',
                    f'{pid}:{count}',
                    'positive',
                )
            ]
            if count > 1:
                buttons.append(Button('− 1', 'quantity', f'{pid}:{count - 1}'))
            if count < p['quantity']:
                buttons.append(Button('+ 1', 'quantity', f'{pid}:{count + 1}'))
        body = None
        if p['image_path']:
            try:
                body = await api.request('GET', f'/products/{pid}/image')
            except httpx.HTTPError:
                body = None
        return Reply(
            f'{p["brand"]} {p["title"]}\nЦена  {money(p["price"])}\nВ наличии  {p["quantity"]} шт.\nВыбрано  {count} шт.',
            [*buttons, Button('Каталог', 'catalog'), Button('Корзина', 'cart')],
            body,
        )
    if action == 'modify':
        data = await api.request('GET', '/carts')
        rows, nav = pages(data['items'], page_ref(ref)[1], 'modify')
        return Reply(
            'Выберите позицию',
            [
                *[Button(i['title'], 'line', i['product_id'] + ':' + str(i['quantity'])) for i in rows],
                *nav,
                Button('Назад', 'cart'),
            ],
        )
    if action == 'line':
        return Reply(
            'Действия с позицией',
            [
                Button('Изменить количество', 'quantity', ref),
                Button('Удалить', 'remove', ref.split(':')[0], 'negative'),
                Button('Назад', 'cart'),
            ],
        )
    if action == 'set':
        pid, qty = ref.split(':')
        await api.request('POST', '/carts/items', json={'product_id': str(UUID(pid)), 'quantity': int(qty)})
        return await cart(api)
    if action == 'remove':
        await api.request('DELETE', '/carts/items/' + str(UUID(ref)))
        return await cart(api)
    if action in ('cart', 'confirm'):
        return await cart(api, action == 'confirm')
    if action == 'checkout':
        return order_card(await api.request('POST', '/orders', json={'revision': ref}))
    if action == 'orders':
        data = await api.request('GET', '/orders')
        rows, nav = pages(data, page_ref(ref)[1], 'orders')
        buttons = [Button(f'{o["id"][:8]} · {STATUS[o["status"]]}', 'order', o['id']) for o in rows]
        return Reply('Мои заказы' if rows else 'Заказов пока нет', buttons + nav + [home])
    if action == 'order':
        return order_card(await api.request('GET', '/orders/' + str(UUID(ref))))
    if action == 'cancel':
        return order_card(await api.request('POST', f'/orders/{UUID(ref)}/cancel'))
    if action in ('pay', 'check'):
        oid, _, key = ref.partition(':')
        oid = str(UUID(oid))
        url = f'/orders/{oid}/payments'
        if action == 'pay':
            p = await api.request('POST', url, headers={'Idempotency-Key': str(UUID(key))})
        else:
            p = await api.request('GET', url + '/current')
        if p['status'] == 'PENDING':
            buttons = [Button('Проверить оплату', 'check', oid, 'primary'), home]
            if p['confirmation_url']:
                buttons.insert(0, Button('Оплатить', 'url', p['confirmation_url']))
            return Reply(f'Заказ № {oid[:8]}\nК оплате  {money(p["amount"])}\nПосле оплаты проверьте статус.', buttons)
        return order_card(await api.request('GET', '/orders/' + oid))
    return Reply('Магазин смартфонов\nВыберите раздел', menu())
