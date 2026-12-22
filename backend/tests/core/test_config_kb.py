"""KB settings: both or neither, HTTPS only (http://localhost only in development), and the
wiring that builds the client or leaves the KB off."""

import pytest
from pydantic import ValidationError

from app.adapters.kb_client.client import KbClient
from app.core import container
from app.core.config import Settings

KEY = "kb-test-key-not-real"


def _settings(**values) -> Settings:
    return Settings(_env_file=None, **values)


def test_no_kb_settings_means_the_kb_is_off():
    settings = _settings()
    assert settings.kb_url == "" and container.build_knowledge_base(settings) is None


@pytest.mark.parametrize("values", [{"kb_url": "https://kb.test"}, {"kb_api_key": KEY}])
def test_half_set_kb_settings_stop_the_app(values):
    with pytest.raises(ValidationError, match="KB_URL and KB_API_KEY"):
        _settings(**values)


def test_https_is_accepted_in_production():
    settings = _settings(app_env="production", kb_url="https://kb.test", kb_api_key=KEY)
    assert isinstance(container.build_knowledge_base(settings), KbClient)


@pytest.mark.parametrize("url", ["http://kb.internal:8100", "http://localhost:8100"])
def test_plain_http_is_refused_in_production(url):
    with pytest.raises(ValidationError, match="https://"):
        _settings(app_env="production", kb_url=url, kb_api_key=KEY)


def test_plain_http_to_this_machine_is_allowed_in_development():
    settings = _settings(app_env="development", kb_url="http://localhost:8100", kb_api_key=KEY)
    assert settings.kb_url == "http://localhost:8100"


@pytest.mark.parametrize("url", ["http://kb.internal:8100", "ftp://kb.test", "kb.test"])
def test_other_urls_are_refused_in_development(url):
    with pytest.raises(ValidationError, match="https://"):
        _settings(app_env="development", kb_url=url, kb_api_key=KEY)


def test_the_key_never_shows_in_errors_or_repr():
    with pytest.raises(ValidationError) as caught:
        _settings(app_env="production", kb_url="http://kb.internal:8100", kb_api_key=KEY)
    assert KEY not in str(caught.value)
    settings = _settings(app_env="development", kb_url="https://kb.test", kb_api_key=KEY)
    assert KEY not in repr(settings)
