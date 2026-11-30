"""Private runtime settings. Never infer an account from credentials or defaults."""
from dataclasses import dataclass
import os
import re


@dataclass(frozen=True)
class Settings:
    account: str


def load_settings():
    account = os.environ.get('DOBBY_DOCUMENT_ACCOUNT', '')
    domain = account.rpartition('@')[2].lower()
    if (not re.fullmatch(r'[A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+', account)
            or domain.endswith(('.invalid', '.example', '.test', '.localhost'))
            or domain in {'example.com', 'example.org', 'example.net'}):
        raise ValueError('DOBBY_DOCUMENT_ACCOUNT must be a non-placeholder account set privately.')
    return Settings(account=account)
