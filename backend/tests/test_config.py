import pytest

from caace.config import get_settings


@pytest.fixture(autouse=True)
def fresh_settings():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.parametrize("value", [None, ""])
@pytest.mark.parametrize("name", ["DATABASE_URL", "GROQ_API_KEY"])
def test_refuses_to_start_without_a_required_setting(monkeypatch, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit) as stopped:
        get_settings()
    assert f"{name}: missing" in str(stopped.value)
    assert ".env.example" in str(stopped.value)


def test_api_key_is_not_printed():
    assert "test-key" not in repr(get_settings())
