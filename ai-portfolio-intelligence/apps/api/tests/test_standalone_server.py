"""Access rules of the single-port server, the CLI, the HTML report and the MCP server."""

from __future__ import annotations

import io
import json
import re

import pytest
from starlette.testclient import TestClient

from app.core.config import settings
from app.mcp_server import AMOUNT_FIELDS, Server, hide_amounts_in, run_stdio
from app.services.demo.flex_export import demo_flex_xml
from app.services.reports.html_report import build_report, write_report
from app.standalone import API_PREFIX, StandaloneConfig, create_app

TOKEN = "t" * 48
BASE = "http://127.0.0.1:8321"


@pytest.fixture
def ui(tmp_path):
    folder = tmp_path / "ui"
    (folder / "risk").mkdir(parents=True)
    (folder / "_next" / "static").mkdir(parents=True)
    (folder / "index.html").write_text("<html><head></head><body>home</body></html>")
    (folder / "risk" / "index.html").write_text("<html><head></head><body>risk</body></html>")
    (folder / "404.html").write_text("<html><head></head><body>missing</body></html>")
    (folder / "_next" / "static" / "a.js").write_text("1")
    (tmp_path / "secret.txt").write_text("secret")
    return folder


def _client(ui, *, demo=False, base=BASE, extra=()):
    config = StandaloneConfig(port=8321, token=TOKEN, demo=demo, ui_dir=ui, extra_hosts=extra)
    return TestClient(create_app(config), base_url=base, follow_redirects=False)


def test_nothing_is_readable_without_the_start_link(ui):
    client = _client(ui)
    page = client.get("/")
    assert page.status_code == 401 and "start link" in page.text
    assert client.get(f"{API_PREFIX}/portfolio/summary").status_code == 401
    assert client.get("/start?token=wrong").status_code == 401


def test_the_start_link_signs_the_browser_in(ui, monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    client = _client(ui)
    answer = client.get(f"/start?token={TOKEN}")
    assert answer.status_code == 303 and answer.headers["location"] == "/"
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/").status_code == 200
    assert client.get(f"{API_PREFIX}/portfolio/summary?account_id=all").status_code == 200


def test_page_scripts_never_receive_the_token(ui):
    client = _client(ui)
    client.get(f"/start?token={TOKEN}")
    page = client.get("/")
    assert TOKEN not in page.text
    assert '"apiBaseUrl": "/api"' in page.text


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8321", "127.0.0.1:9999"])
def test_foreign_host_names_are_refused(ui, host):
    client = _client(ui, demo=True)
    assert client.get("/", headers={"host": host}).status_code == 403


def test_other_sites_cannot_use_the_session(ui):
    client = _client(ui)
    client.get(f"/start?token={TOKEN}")
    for origin in ("https://evil.example", "http://127.0.0.1:3000", "null"):
        answer = client.post(f"{API_PREFIX}/broker/flex/import", content="x", headers={"origin": origin})
        assert answer.status_code == 403, origin
    assert client.get("/", headers={"origin": BASE}).status_code == 200


def test_a_configured_development_server_may_send_requests(ui, monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    client = _client(ui, demo=True, extra=("localhost:3000",))
    path = f"{API_PREFIX}/portfolio/rebalance-plan?account_id=all"
    for origin, status in (("http://localhost:3000", 200), ("http://localhost:3001", 403), ("https://evil.example", 403)):
        assert client.post(path, json={"targets": {}}, headers={"origin": origin}).status_code == status, origin


def test_static_files_stay_inside_the_ui_folder(ui):
    client = _client(ui, demo=True)
    assert "risk" in client.get("/risk/").text
    assert client.get("/risk").headers["location"] == "/risk/"
    assert client.get("/risk?account_id=all").headers["location"] == "/risk/?account_id=all"
    assert client.get("/nowhere/").status_code == 404
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/_next/%2e%2e/%2e%2e/secret.txt"):
        assert "secret" not in client.get(path).text


def test_demo_needs_no_token_but_refuses_real_data(ui, monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    client = _client(ui, demo=True)
    assert client.get(f"{API_PREFIX}/portfolio/summary?account_id=all").status_code == 200
    for method, path in (
        ("POST", "/broker/flex/import"),
        ("POST", "/broker/configure-readonly"),
        ("PUT", "/desktop/secrets/flex-token"),
        ("POST", "/ai/configure"),
    ):
        answer = client.request(method, API_PREFIX + path, content="{}")
        assert answer.status_code == 403 and "without --demo" in answer.json()["detail"]


def test_container_can_be_reached_under_its_published_name(ui):
    client = _client(ui, demo=True, extra=("localhost:9000",))
    assert client.get("/", headers={"host": "localhost:9000"}).status_code == 200


# --- report -----------------------------------------------------------------------


def test_report_from_flex_files_is_self_contained(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "ibkr_readonly")
    monkeypatch.setattr("app.core.desktop_bootstrap.bootstrap_desktop_persistence", lambda: {})
    source = tmp_path / "flex.xml"
    source.write_text(demo_flex_xml(), encoding="utf-8")
    path = write_report(flex_files=[source], output=tmp_path / "r.html", hide_amounts=False, overwrite=False)
    page = path.read_text(encoding="utf-8")
    assert "<script" not in page
    assert re.findall(r'(?:src|href)="(?!https://github\.com/RyanYang053/)[^"]*"', page) == []
    assert "Monthly returns" in page and "IBKR" in page
    assert "Fictional demo data" not in page
    with pytest.raises(SystemExit, match="already exists"):
        write_report(flex_files=[], output=path, hide_amounts=False, overwrite=False)


def test_hidden_amounts_are_absent_from_the_file(monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    shown, hidden = build_report(), build_report(hide_amounts=True)
    assert re.search(r"\d,\d{3} USD", shown)
    assert " USD" not in hidden and "Demo US Margin" not in hidden
    assert "Money amounts were left out" in hidden


# --- MCP --------------------------------------------------------------------------


def _ask(server, method, params=None, identity=1):
    return server.handle({"jsonrpc": "2.0", "id": identity, "method": method, "params": params or {}})


def _tool(server, name, **arguments):
    result = _ask(server, "tools/call", {"name": name, "arguments": arguments})["result"]
    text = result["content"][0]["text"]
    return result["isError"], text if result["isError"] else json.loads(text)


@pytest.fixture
def demo_mode(monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")


def test_mcp_handshake_and_tool_list(demo_mode):
    server = Server()
    hello = _ask(server, "initialize", {"protocolVersion": "2025-06-18"})["result"]
    assert hello["protocolVersion"] == "2025-06-18"
    assert _ask(server, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] != "1999-01-01"
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    tools = _ask(server, "tools/list")["result"]["tools"]
    assert len(tools) == 6
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)
    assert not any(word in tool["name"] for tool in tools for word in ("order", "trade", "buy", "sell"))


@pytest.mark.parametrize("name", ["get_portfolio_overview", "get_positions", "get_performance", "get_risk", "get_income"])
def test_mcp_tools_answer_for_all_accounts(demo_mode, name):
    failed, payload = _tool(Server(), name)
    assert not failed, payload
    assert payload


def test_mcp_can_withhold_money_amounts(demo_mode):
    server = Server(hide_amounts=True)
    for name in ("get_portfolio_overview", "get_positions", "get_performance", "get_income", "get_risk"):
        _, payload = _tool(server, name)

        def keys(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    yield key
                    yield from keys(item)
            elif isinstance(value, list):
                for item in value:
                    yield from keys(item)

        assert not set(keys(payload)) & AMOUNT_FIELDS
    assert hide_amounts_in({"cash": 1, "nested": [{"quantity": 2, "symbol": "A"}]}) == {"nested": [{"symbol": "A"}]}


def test_mcp_reports_mistakes_to_the_model(demo_mode):
    server = Server()
    failed, text = _tool(server, "get_tax_lots", account_id="all")
    assert failed and "account" in text
    assert _ask(server, "tools/call", {"name": "place_order"})["error"]["code"] == -32602
    assert _ask(server, "tools/call", {"name": "get_risk", "arguments": {"x": "1"}})["error"]["code"] == -32602
    assert _ask(server, "resources/list")["error"]["code"] == -32601


def test_mcp_stdio_keeps_the_stream_clean(demo_mode, monkeypatch):
    monkeypatch.setattr("app.core.desktop_bootstrap.bootstrap_desktop_persistence", lambda: print("library chatter"))
    import sys

    monkeypatch.setattr(sys, "stdout", sys.stdout)
    sink = io.StringIO()
    lines = '{"jsonrpc":"2.0","id":1,"method":"ping"}\n\nnot json\n[]\n'
    assert run_stdio(source=io.StringIO(lines), sink=sink) == 0
    replies = [json.loads(line) for line in sink.getvalue().splitlines()]
    assert replies[0]["result"] == {}
    assert [reply["error"]["code"] for reply in replies[1:]] == [-32700, -32600]
