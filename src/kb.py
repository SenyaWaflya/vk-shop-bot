import json
from dataclasses import dataclass


@dataclass
class Button:
    label: str
    action: str
    ref: str = ''
    color: str = 'secondary'

    def vk(self) -> dict:
        if self.action == 'url':
            return {'action': {'type': 'open_link', 'label': self.label, 'link': self.ref}}
        data = json.dumps({'a': self.action, 'r': self.ref}, ensure_ascii=False, separators=(',', ':'))
        return {'action': {'type': 'text', 'label': self.label[:40], 'payload': data}, 'color': self.color}


@dataclass
class Reply:
    text: str
    buttons: list[Button]
    photo: bytes | None = None

    def keyboard(self) -> str:
        return json.dumps({'inline': True, 'buttons': [[b.vk()] for b in self.buttons]}, ensure_ascii=False)


def pages(values: list, page: int, action: str, ref: str = '', limit: int = 3) -> tuple[list, list[Button]]:
    start = page * limit
    buttons = []
    if page:
        buttons.append(Button('Назад', action, f'{ref}:{page - 1}'))
    if len(values) > start + limit:
        buttons.append(Button('Далее', action, f'{ref}:{page + 1}'))
    return values[start : start + limit], buttons
