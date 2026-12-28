"""Who may use the API, and how saved passwords are stored. Needs no database."""

import json
import stat
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))
from db_config_manager import DBConfigManager  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app, base_url="http://localhost:8080")


@pytest.mark.parametrize("origin, status", [
    (None, 200),  # curl and scripts
    ("http://localhost:3000", 200),  # the dashboard
    ("http://localhost:8080", 200),  # the API's own docs page
    ("https://evil.example", 403),
    ("http://localhost:9999", 403),
    ("null", 403),
])
def test_only_the_dashboard_may_call_the_api(origin, status):
    """Another site cannot call the API, not even with a simple POST that needs no CORS permission."""
    headers = {"origin": origin} if origin else {}
    assert client.get("/api/connection/status", headers=headers).status_code == status
    # 500: allowed in, but there is no connection to reset
    assert client.post("/api/metrics/reset", headers=headers).status_code == (500 if status == 200 else 403)


def test_preflight_answers_only_the_dashboard():
    ask = {"access-control-request-method": "POST", "access-control-request-headers": "content-type"}
    good = client.options("/api/connection/connect", headers={"origin": "http://localhost:3000", **ask})
    assert good.headers["access-control-allow-origin"] == "http://localhost:3000"
    bad = client.options("/api/connection/connect", headers={"origin": "https://evil.example", **ask})
    assert "access-control-allow-origin" not in bad.headers


def test_unknown_host_name_is_refused():
    """A site that points its own name at 127.0.0.1 has a matching origin and host, but not a known one."""
    headers = {"host": "evil.example:8080", "origin": "http://evil.example:8080"}
    assert client.get("/api/connection/status", headers=headers).status_code == 400


CONNECTION = {"name": "shop", "host": "db", "port": 3306, "user": "u", "password": "s3cret-pass", "database": "d", "is_default": True}


def test_saved_password_is_encrypted(tmp_path):
    DBConfigManager(tmp_path).save_connection(CONNECTION)
    assert "s3cret-pass" not in (tmp_path / "db-config.json").read_text()
    for name in ("db-config.json", ".encryption_key"):
        assert stat.S_IMODE((tmp_path / name).stat().st_mode) == 0o600
    # A new process reads it back.
    assert DBConfigManager(tmp_path).get_connection("shop") == CONNECTION
    assert "password" not in str(DBConfigManager(tmp_path).get_all_connections())


def test_handwritten_and_old_files_are_encrypted_on_first_read(tmp_path):
    (tmp_path / "db-config.json").write_text(json.dumps({"connections": [CONNECTION], "auto_connect": True}))
    manager = DBConfigManager(tmp_path)
    assert len(manager.get_all_connections()) == 1
    assert "s3cret-pass" not in (tmp_path / "db-config.json").read_text()
    assert manager.get_connection("shop")["password"] == "s3cret-pass"
    assert json.loads((tmp_path / "db-config.json").read_text())["auto_connect"] is True


def test_update_and_delete(tmp_path):
    manager = DBConfigManager(tmp_path)
    manager.save_connection(CONNECTION)
    manager.save_connection({**CONNECTION, "name": "other", "password": ""})
    manager.save_connection({**CONNECTION, "password": "new"})
    assert manager.get_connection("shop")["password"] == "new"
    assert manager.get_connection("other")["password"] == ""
    assert {c["name"]: c["is_default"] for c in manager.get_all_connections()} == {"shop": True, "other": False}
    assert manager.delete_connection("shop") and not manager.delete_connection("shop")


def test_lost_key_and_broken_file_are_reported_and_nothing_is_overwritten(tmp_path):
    manager = DBConfigManager(tmp_path)
    manager.save_connection(CONNECTION)
    (tmp_path / ".encryption_key").unlink()
    with pytest.raises(ValueError, match="Save the connection again"):
        manager.get_connection("shop")
    (tmp_path / "db-config.json").write_text('{"connections": [')
    with pytest.raises(ValueError):
        manager.save_connection(CONNECTION)
    assert (tmp_path / "db-config.json").read_text() == '{"connections": ['
