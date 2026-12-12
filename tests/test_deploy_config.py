"""The server files in deploy/ stay in step with the app (ADR-0067).

Caddy sends some paths to the backend and the rest to the UI. If a new backend route is added
and not listed in deploy/Caddyfile, the hosted app would quietly send it to the UI instead."""

import re
from pathlib import Path

import pytest

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy"
CADDYFILE = (DEPLOY / "Caddyfile").read_text(encoding="utf-8")
ENV_EXAMPLE = (DEPLOY / "aftercare.env.example").read_text(encoding="utf-8")
SECRETS = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "LOGIN_STATE_SECRET", "ANTHROPIC_API_KEY")


def backend_patterns() -> list[str]:
    match = re.search(r"@backend path ([^\n]+)", CADDYFILE)
    assert match, "deploy/Caddyfile has no @backend path list"
    return match.group(1).split()


def goes_to_backend(path: str) -> bool:
    """Caddy's path matcher: "/x/*" matches anything under /x/, otherwise the exact path."""
    for pattern in backend_patterns():
        if pattern.endswith("/*"):
            if path.startswith(pattern[:-1]):
                return True
        elif path == pattern:
            return True
    return False


def backend_paths() -> set[str]:
    schema_paths = set(create_app().openapi()["paths"])
    # Routes hidden from the schema still need routing, so read the decorators too.
    source_paths = set()
    for file in (ROOT / "app").rglob("*.py"):
        text = file.read_text(encoding="utf-8")
        source_paths |= set(
            re.findall(r"@(?:router|app)\.(?:get|post|put|delete|patch)\(\s*\"([^\"]+)\"", text)
        )
    return schema_paths | source_paths


def ui_pages() -> set[str]:
    pages = set()
    for file in (ROOT / "ui").rglob("*.py"):
        pages |= set(re.findall(r"@ui\.page\(\"([^\"]+)\"", file.read_text(encoding="utf-8")))
    return pages


def env_values(**overrides: str) -> dict[str, str]:
    values = {}
    for line in ENV_EXAMPLE.splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            values[key] = value
    values.update(overrides)
    return values


def test_every_backend_route_reaches_the_backend():
    missing = sorted(path for path in backend_paths() if not goes_to_backend(path))
    assert not missing, f"add these to @backend in deploy/Caddyfile: {missing}"


def test_no_ui_page_is_sent_to_the_backend():
    pages = ui_pages()
    assert {"/", "/ask", "/confirm"} <= pages  # the scan found the pages
    assert not [page for page in pages if goes_to_backend(page)]


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/demo-backend"])
def test_api_docs_and_the_demo_marker_are_not_public(path):
    assert not goes_to_backend(path)


def test_the_example_settings_hold_no_secret_and_keep_test_features_off():
    values = env_values()
    assert values["APP_ENV"] == "production"
    assert values["DEV_LOGIN"] == "0"
    assert values["LOG_PATIENT_TEXT"] == "0"
    assert all(values[key] == "" for key in SECRETS)
    assert values["BACKEND_URL"] == values["UI_URL"]  # one address (deploy/Caddyfile)
    # systemd reads this file: a comment after a value would become part of the value.
    assert not [line for line in ENV_EXAMPLE.splitlines() if "=" in line and " #" in line]


def test_the_example_settings_start_the_app_once_the_secrets_are_filled_in(monkeypatch):
    filled = {key: "set-on-the-server" for key in SECRETS}
    values = env_values(**filled, BACKEND_URL="https://x.example", UI_URL="https://x.example")
    for key, value in values.items():
        monkeypatch.setenv(key, value)

    settings = Settings.from_env()

    assert settings.app_env == "production"
    assert settings.dev_login is False
    assert settings.cookies_secure
    assert settings.cleanup_interval_hours == 24


def test_the_example_settings_refuse_to_start_without_the_secrets(monkeypatch):
    for key, value in env_values().items():
        monkeypatch.setenv(key, value)

    with pytest.raises(ValueError, match="Missing required settings in production"):
        Settings.from_env()


@pytest.mark.parametrize("name", ["aftercare-backend.service", "aftercare-ui.service"])
def test_the_programs_listen_on_this_machine_only(name):
    unit = (DEPLOY / "systemd" / name).read_text(encoding="utf-8")
    if name == "aftercare-backend.service":
        assert "--host 127.0.0.1" in unit
    else:
        assert "UI_HOST" not in ENV_EXAMPLE  # the UI keeps its default, 127.0.0.1
    assert "EnvironmentFile=/etc/aftercare/aftercare.env" in unit
    assert "ProtectSystem=strict" in unit


def test_server_files_use_linux_line_endings():
    for file in DEPLOY.rglob("*"):
        if file.is_file():
            assert b"\r\n" not in file.read_bytes(), file


def test_the_readability_checks_word_data_is_installed_where_the_service_can_read_it():
    # Found on the hosted demo: the service may not download NLTK's dictionary at run time, so
    # every answer failed until it was installed ahead of time.
    deploy = DEPLOY
    example = (deploy / "aftercare.env.example").read_text(encoding="utf-8")
    assert "\nNLTK_DATA=/srv/aftercare/cache/nltk_data\n" in example
    for script in ("setup_server.sh", "deploy.sh"):
        text = (deploy / "scripts" / script).read_text(encoding="utf-8")
        assert "nltk.download(p, download_dir='$ROOT/cache/nltk_data'" in text
        assert "'cmudict'" in text
        assert 'as_app() { (cd / && sudo -u aftercare -H "$@"); }' in text
