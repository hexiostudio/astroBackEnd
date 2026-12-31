from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / '.env', env_file_encoding='utf-8', extra='ignore')

    app_host: str = '0.0.0.0'
    app_port: int = 8010
    database_url: str = f'sqlite:///{(ROOT / "data" / "astrochat.db").as_posix()}'
    jwt_secret: str = 'dev-only-change-me'
    jwt_access_minutes: int = 60
    jwt_refresh_days: int = 30
    product_id: str = 'astroshuklaji'
    openai_api_key: str = ''
    openai_model: str = 'gpt-4o'
    openai_base_url: str = 'https://api.openai.com/v1'
    navamsha_api_key: str = ''
    navamsha_api_url: str = 'https://api.navamsha.in'
    astrologics_api_key: str = ''
    astrologics_api_url: str = 'https://api.astrologics.in'
    kundali_mode: str = 'local'
    cors_origins: str = '*'
    monthly_message_limit: int = 500
    apple_bundle_id: str = 'com.hexio.astroshuklaji'
    subscription_product_ids: str = 'com.astro.week,com.astro.month'
    google_client_ids: str = ''
    smtp_host: str = ''
    smtp_port: int = 465
    smtp_username: str = ''
    smtp_password: str = ''
    sendmail_path: str = '/usr/sbin/sendmail'
    mail_from: str = 'no-reply@astro.photoaistudios.com'


@lru_cache
def settings() -> Settings:
    return Settings()
