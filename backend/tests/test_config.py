from app.core.config import Settings

def test_config_defaults():
    s = Settings(_env_file=None)
    assert s.default_currency == "PKR"
    assert s.default_timezone == "Asia/Karachi"
    assert s.api_v1_prefix == "/api/v1"
    assert s.message_provider == "test"

def test_currency_normalised():
    assert Settings(_env_file=None, default_currency="pkr").default_currency == "PKR"

def test_production_requires_secret():
    s = Settings(_env_file=None, app_env="production", secret_key="")
    try:
        _ = s.effective_secret_key
        raise AssertionError("should have raised")
    except RuntimeError:
        pass
