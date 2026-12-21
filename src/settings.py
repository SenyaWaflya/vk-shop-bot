from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    vk_token: SecretStr = SecretStr('')
    vk_group_id: int = 0
    vk_version: str = '5.199'
    shop_backend_api_url: str = 'http://127.0.0.1:18501'
    service_key: str = Field(min_length=12)
    admin_ids: set[int] = set()
    demo_vk_id: int = 10001


settings = Settings()
