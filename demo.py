"""Local-only HTTP transport for the same handlers as VK Long Poll."""

import base64
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from src.bot import dispatch
from src.settings import settings

if os.getenv('LOCAL_UI') != '1' or settings.vk_token.get_secret_value():
    raise RuntimeError('Для изолированного стенда задайте LOCAL_UI=1 и уберите VK_TOKEN')
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class Input(BaseModel):
    text: str = Field('', max_length=4096)
    payload: str | None = None
    photo: str | None = Field(None, max_length=7000000)


@app.get('/', response_class=HTMLResponse)
async def page():
    return Path(__file__).with_name('chat.html').read_text(encoding='utf-8')


@app.post('/chat')
async def chat(data: Input):
    try:
        body = base64.b64decode(data.photo, validate=True) if data.photo else None
    except ValueError as exc:
        raise HTTPException(422, 'Некорректное фото') from exc
    reply = await dispatch(settings.demo_vk_id, data.model_dump(exclude={'photo'}), body)
    image = None
    if reply.photo:
        mime = 'png' if reply.photo.startswith(b'\x89PNG') else 'jpeg'
        image = f'data:image/{mime};base64,' + base64.b64encode(reply.photo).decode()
    return {'text': reply.text, 'buttons': [b.vk() for b in reply.buttons], 'photo': image}
