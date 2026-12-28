"""本局 GM 路由 schema 2（user GM = client 端执行）：模块状态、迁移、
runtime 解析、relay 任务通道、稳定错误码、路由权限与创建期 LLM gate 放宽。"""
from __future__ import annotations

import asyncio
import copy
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from src.commands.game_lifecycle import GameLifecycle
from src.commands.round_processor import GmModelNotConfigured, RoundProcessor
from src.engine.game_instance import GameInstance, GameState
from src.engine.modules import gm_routing as gm_routing_state
from src.engine.modules import session_stats
from src.migrations.instance import CURRENT_INSTANCE_SCHEMA_VERSION, migrate_game_state_payload
from src.webui.connection_pool import ConnectionPool
from src.webui.services import turn_failures, turns as turns_service
from src.webui.services.game_lifecycle import GameLifecycleDependencies, _validate_creation_gm_routing
from src.webui.services.gm_relay import (
    GmRelayClient,
    GmRelayError,
    GmRelayHub,
    GmRelayOffline,
    GmRelayTimeout,
)
from src.webui.services.gm_routing import GmRoutingDependencies, GmRoutingRuntime, GmRoutingService

from legacy_save_fixtures import legacy_table_payload
from webapi_harness import web_api  # noqa: F401


# --------------------------------------------------------------------- helpers

def table() -> GameInstance:
    inst = GameInstance(game_key=("web", "routing", "bot"), rule_id="freeform_fantasy")
    inst.state = GameState.ACTIVE_ACTION
    inst.round_number = 1
    inst.gm_uid = "gm1"
    inst.put_player("gm1", {"user_id": "gm1", "character_name": "GM",
                            "character_sheet": {"hp": 10, "max_hp": 10}})
    return inst


def config() -> dict:
    return {
        "ai_providers": [
            {"id": "srv", "name": "Server", "base_url": "http://srv.local/v1",
             "api_format": "openai", "models": ["big"],
             "model_capabilities": {"big": "chat"}},
        ],
        "llm_provider_ref": "srv", "model": "big",
        "check_model_enabled": True, "check_provider_ref": "srv", "check_model": "big",
    }


def no_server_model_config() -> dict:
    state = config()
    state["llm_provider_ref"] = ""
    state["model"] = ""
    state["check_model_enabled"] = False
    return state


NO_SERVER_CLIENTS = (None, None, False)


class FakeServerClient:
    """服务端兜底客户端替身：记录调用，永不联网。"""

    def __init__(self, name="server-main"):
        self.name = name
        self.calls: list[dict] = []

    async def call(self, system_prompt, user_message, *, temperature=0.7,
                   max_tokens=4096, force_provider=None, json_mode=False):
        self.calls.append({"system_prompt": system_prompt, "user_message": user_message,
                           "temperature": temperature, "max_tokens": max_tokens,
                           "json_mode": json_mode})
        return SimpleNamespace(name=self.name, via="server")

    async def close(self):
        return None


def runtime(state=config(), *, presence=None, server=None, online=False,
            relay_hub=None, hub_enabled=True):
    if server is None:
        server = ((FakeServerClient("server-main"), FakeServerClient("server-check"), True)
                  if state.get("llm_provider_ref") else NO_SERVER_CLIENTS)
    if relay_hub is None and hub_enabled:
        relay_hub = GmRelayHub(
            send=_recording_send(), presence=lambda *_: online, task_timeout=5.0,
            poll_interval=0.01, offline_grace=0.05)
    rt = GmRoutingRuntime(
        config_state=lambda: state,
        server_clients=lambda: server,
        presence=presence if presence is not None else (lambda _gk, _uid: online),
        relay_hub=relay_hub,
    )
    return rt


class _RecordingSend:
    """记录下发事件的假 SSE 通道。"""

    def __init__(self):
        self.events: list[tuple[str, dict, str]] = []

    async def __call__(self, game_key, event, *, private_uid=""):
        self.events.append((game_key, event, private_uid))

    def last(self):
        return self.events[-1][1] if self.events else None


def _recording_send():
    # 返回可调用对象（含 .holder 记录器），保持 hub.rebind 语义简单。
    holder = _RecordingSend()

    async def _send(game_key, event, **kwargs):
        await holder(game_key, event, **kwargs)

    _send.holder = holder
    return _send


def user_settings(**overrides) -> dict:
    settings = {
        "mode": "user",
        "user": {"executor_label": "本地 Qwen", "fallback_to_server": True},
    }
    settings.update(overrides)
    return settings


def apply_settings(inst: GameInstance, settings: dict | None = None) -> None:
    gm_routing_state.update_settings(inst, settings or user_settings(), expected_revision=0)


@pytest.fixture(autouse=True)
def _fresh_state():
    yield


# ------------------------------------------------------------ module slot (v2)

def test_module_settings_validation_and_revision():
    inst = table()
    assert gm_routing_state.fresh() == {
        "schema_version": 2, "revision": 0, "mode": "server", "user": None}
    # user 配置只接受 executor_label / fallback_to_server；引用绝不落档。
    settings = gm_routing_state.validate_user_settings(
        {"executor_label": " 家里的 5070Ti ", "fallback_to_server": False})
    assert settings == {"executor_label": "家里的 5070Ti", "fallback_to_server": False}
    assert gm_routing_state.validate_user_settings(None) == {
        "executor_label": "", "fallback_to_server": True}
    for bad in ("x" * 81, 123, ["a"]):
        with pytest.raises(ValueError):
            gm_routing_state.validate_user_settings({"executor_label": bad})
    with pytest.raises(ValueError):
        gm_routing_state.validate_user_settings({"legacy_main": {}})
    # revision 乐观并发 + mode 白名单；user=None 在 user 模式下合法（执行器在浏览器）。
    gm_routing_state.update_settings(inst, user_settings(), expected_revision=0)
    assert inst.modules["gm_routing"]["mode"] == "user"
    with pytest.raises(ValueError):
        gm_routing_state.update_settings(inst, {"mode": "hybrid"}, expected_revision=1)
    with pytest.raises(ValueError):
        gm_routing_state.update_settings(inst, user_settings(), expected_revision=0)
    gm_routing_state.update_settings(
        inst, {"mode": "user", "user": None}, expected_revision=1)
    assert gm_routing_state.effective_settings(inst)["executor_label"] == ""
    dumped = json.dumps(inst.to_dict())
    assert "api_key" not in dumped and "base_url" not in dumped


def test_settings_round_trip_keeps_intent_only():
    inst = table()
    apply_settings(inst)
    restored = GameInstance.from_dict(copy.deepcopy(inst.to_dict()))
    assert gm_routing_state.settings_state(restored)["user"] == {
        "executor_label": "本地 Qwen", "fallback_to_server": True}


# ------------------------------------------------------------------ migration

def test_v47_migration_chain_materializes_then_upgrades_to_client_routing():
    inst, _ = fixture = table(), None
    old = copy.deepcopy(inst.to_dict())
    old["instance_schema_version"] = 46
    old["modules"].pop("gm_routing", None)
    before = copy.deepcopy(old)
    upgraded = migrate_game_state_payload(old)
    # 46→47 reader fence → 48→49 物化空槽 → 49→50 升级到 schema 2（client 执行）。
    assert upgraded["instance_schema_version"] == CURRENT_INSTANCE_SCHEMA_VERSION >= 50
    assert upgraded["modules"]["gm_routing"] == {
        "schema_version": 2, "revision": 0, "mode": "server", "user": None}
    assert old == before
    assert migrate_game_state_payload(upgraded) == upgraded  # 幂等
    with pytest.raises(ValueError, match="unsupported game instance schema"):
        migrate_game_state_payload({"instance_schema_version": 51})


def test_v1_user_slot_migrates_dropping_model_references():
    inst = table()
    payload = copy.deepcopy(inst.to_dict())
    payload["modules"]["gm_routing"] = {
        "schema_version": 1, "revision": 3, "mode": "user",
        "user": {"main": {"provider_ref": "user", "model": "qwen"},
                 "fallback1": {"provider_ref": "user", "model": "phi"},
                 "fallback2": None,
                 "check": {"provider_ref": "srv", "model": "big"},
                 "fallback_to_server": False}}
    payload["instance_schema_version"] = 49
    upgraded = migrate_game_state_payload(payload)
    slot = upgraded["modules"]["gm_routing"]
    assert slot["schema_version"] == 2
    assert slot["mode"] == "user"
    assert slot["revision"] == 3
    assert slot["user"] == {"executor_label": "", "fallback_to_server": False}
    # server 模式与未知/损坏槽原样保留，由运行时按模块契约处理。
    payload2 = copy.deepcopy(inst.to_dict())
    payload2["instance_schema_version"] = 49
    payload2["modules"]["gm_routing"] = {"schema_version": 99}
    assert migrate_game_state_payload(payload2)["modules"]["gm_routing"] == {"schema_version": 99}


# ------------------------------------------------------------------- runtime

def test_server_mode_passes_server_clients_through_without_ownership():
    inst = table()
    server_main, server_check = FakeServerClient(), FakeServerClient()
    generation = runtime(server=(server_main, server_check, True)).begin(inst)
    assert generation.source == "server"
    assert generation.llm_client is server_main
    assert generation.check_llm_client is server_check
    assert generation.owns_clients is False
    asyncio.run(generation.close())  # 透传客户端绝不被路由层关闭
    assert server_main.calls == []


def test_online_user_gm_gets_relay_clients_with_server_fallback():
    inst = table()
    apply_settings(inst)
    server_main = FakeServerClient()
    rt = runtime(server=(server_main, None, False), online=True)
    generation = rt.begin(inst)
    assert generation.source == "user"
    assert isinstance(generation.llm_client, GmRelayClient)
    assert generation.llm_client._kind == "narrative"
    assert generation.llm_client._server_fallback is server_main
    assert generation.owns_clients is True
    # 服务端检定未启用：检定与叙事共用同一 relay 客户端。
    assert generation.check_llm_client is None
    assert generation.check_model_enabled is False
    asyncio.run(generation.close())  # relay 客户端无资源，close 幂等


def test_online_user_gm_with_check_enabled_gets_dedicated_relay_channel():
    inst = table()
    apply_settings(inst)
    server_check = FakeServerClient("server-check")
    rt = runtime(server=(FakeServerClient(), server_check, True), online=True)
    generation = rt.begin(inst)
    assert generation.check_model_enabled is True
    assert isinstance(generation.check_llm_client, GmRelayClient)
    assert generation.check_llm_client._kind == "check"
    assert generation.check_llm_client is not generation.llm_client
    asyncio.run(generation.close())


def test_no_fallback_to_server_disables_server_fallback():
    inst = table()
    apply_settings(inst, user_settings(
        user={"executor_label": "", "fallback_to_server": False}))
    generation = runtime(online=True).begin(inst)
    assert generation.llm_client._server_fallback is None
    assert generation.llm_client._fallback_enabled is False


def test_offline_user_gm_falls_back_to_server_with_reason():
    inst = table()
    apply_settings(inst)
    session_stats.replace_started_at(inst, "")  # 无宽限窗
    rt = runtime(online=False)
    generation = rt.begin(inst)
    assert generation.source == "server"
    assert generation.reason == "gm_offline"
    view = rt.project(inst)
    assert view["effective"]["source"] == "server"
    assert view["effective"]["user_gm_online"] is False
    assert view["mode"] == "user"


def test_creation_grace_window_counts_as_online():
    inst = table()
    apply_settings(inst)
    session_stats.replace_started_at(inst, datetime.now(timezone.utc).isoformat())
    assert runtime(online=False).begin(inst).source == "user"
    session_stats.replace_started_at(
        inst, (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat())
    assert runtime(online=False).begin(inst).source == "server"


def test_presence_probe_uses_game_key_and_gm_uid():
    seen = []

    def probe(game_key, uid):
        seen.append((game_key, uid))
        return True

    inst = table()
    apply_settings(inst)
    session_stats.replace_started_at(inst, "")
    assert runtime(presence=probe, online=False).begin(inst).source == "user"
    assert seen == [("web|routing|bot", "gm1")]


def test_missing_relay_hub_degrades_to_server_or_unavailable():
    inst = table()
    apply_settings(inst)
    # relay 未装配（精简宿主）且有服务端客户端：整体回退服务端，不阻断。
    rt = runtime(online=True, hub_enabled=False,
                 server=(FakeServerClient(), None, False))
    generation = rt.begin(inst)
    assert generation.source == "server"
    assert generation.reason == ""
    # 服务端也不可用：稳定错误码语义（model_unavailable）。
    rt = runtime(no_server_model_config(), online=True, hub_enabled=False)
    generation = rt.begin(inst)
    assert generation.source == "server"
    assert generation.reason == "model_unavailable"


def test_broken_slot_runs_server_routing_without_blocking():
    inst = table()
    inst.modules["gm_routing"] = {"schema_version": 99}
    generation = runtime().begin(inst)
    assert generation.source == "server"
    assert generation.reason == ""


def test_project_exposes_view_without_any_credentials():
    inst = table()
    apply_settings(inst)
    view = runtime(online=True).project(inst)
    assert view["ok"] is True
    assert view["mode"] == "user"
    assert view["user"]["executor_label"] == "本地 Qwen"
    assert view["effective"] == {
        "source": "user", "reason": "", "user_gm_online": True, "executor": "client"}
    assert "SECRET" not in json.dumps(view)
    assert "api_key" not in json.dumps(view)


def test_validate_settings_accepts_user_mode_without_server_models():
    rt = runtime(no_server_model_config())
    rt.validate_settings(user_settings())          # 执行器在浏览器，无需服务端模型
    rt.validate_settings({"mode": "server", "user": None})
    with pytest.raises(ValueError):
        rt.validate_settings({"mode": "hybrid"})
    with pytest.raises(ValueError):
        rt.validate_settings(user_settings(user={"executor_label": "x" * 200}))


def test_runtime_apply_creation_settings_writes_fresh_slot():
    inst = table()
    runtime().apply_creation_settings(inst, user_settings())
    assert inst.modules["gm_routing"]["mode"] == "user"
    assert inst.modules["gm_routing"]["revision"] == 1
    assert gm_routing_state.effective_settings(inst)["executor_label"] == "本地 Qwen"


# ----------------------------------------------------------------- relay hub

def _fast_hub(send, presence, **kwargs):
    return GmRelayHub(send=send, presence=presence, poll_interval=0.01,
                      offline_grace=0.05, task_timeout=kwargs.pop("task_timeout", 2.0))


@pytest.mark.asyncio
async def test_relay_hub_dispatch_and_resolve_round_trip():
    send = _recording_send()
    holder = send.holder
    hub = _fast_hub(send, lambda *_: True)

    async def executor():
        await asyncio.sleep(0.05)
        # 收到的任务事件定向给 GM 本人，带完整参数与期限。
        game_key, event, uid = holder.events[-1]
        assert game_key == "web|routing|bot"
        assert uid == "gm1"
        assert event["type"] == "gm_relay_task"
        assert event["kind"] == "narrative"
        assert event["params"]["system_prompt"] == "SYS"
        assert event["params"]["json_mode"] is False
        assert "deadline_ts" in event
        assert hub.resolve("web|routing|bot", event["task_id"], gm_uid="gm1",
                           payload={"content": "叙事正文", "total_tokens": 42}) == "resolved"

    outcome, _exec = await asyncio.gather(
        hub.dispatch("web|routing|bot", "gm1", kind="narrative",
                     params={"system_prompt": "SYS", "user_message": "U",
                             "temperature": 0.7, "max_tokens": 4096,
                             "json_mode": False}),
        executor(),
    )
    result, tokens = outcome
    assert result == "叙事正文"
    assert tokens == 42
    assert hub.pending_count() == 0  # 任务完成后清理


@pytest.mark.asyncio
async def test_relay_hub_resolve_validates_identity_and_payload():
    send = _recording_send()
    hub = _fast_hub(send, lambda *_: True)

    # --- 任务 A：他人不能替答；有效回传只能消费一次。
    dispatching = asyncio.ensure_future(
        hub.dispatch("g", "gm1", kind="narrative", params={"system_prompt": "S"}))
    await asyncio.sleep(0.05)
    task_id = send.holder.events[-1][1]["task_id"]
    assert hub.resolve("g", task_id, gm_uid="intruder",
                       payload={"content": "假结果"}) == "unknown_task"
    assert hub.resolve("g", task_id, gm_uid="gm1",
                       payload={"content": "正文"}) == "resolved"
    assert hub.resolve("g", task_id, gm_uid="gm1",
                       payload={"content": "again"}) == "already_resolved"
    assert await dispatching == ("正文", 0)

    # --- 任务 B：无效载荷（缺正文）终结任务，等待方收到明确异常。
    dispatching = asyncio.ensure_future(
        hub.dispatch("g", "gm1", kind="narrative", params={}))
    await asyncio.sleep(0.05)
    task_id = send.holder.events[-1][1]["task_id"]
    assert hub.resolve("g", task_id, gm_uid="gm1", payload={}) == "invalid"
    with pytest.raises(GmRelayError, match="empty"):
        await dispatching

    # --- 任务 C：执行器显式报错。
    dispatching = asyncio.ensure_future(
        hub.dispatch("g", "gm1", kind="narrative", params={}))
    await asyncio.sleep(0.05)
    task_id = send.holder.events[-1][1]["task_id"]
    assert hub.resolve("g", task_id, gm_uid="gm1",
                       payload={"ok": False, "error": "本地模型未启动"}) == "executor_error"
    with pytest.raises(GmRelayError, match="本地模型未启动"):
        await dispatching


@pytest.mark.asyncio
async def test_relay_hub_times_out_when_executor_silent():
    hub = _fast_hub(_recording_send(), lambda *_: True, task_timeout=0.1)
    with pytest.raises(GmRelayTimeout):
        await hub.dispatch("g", "gm1", kind="narrative", params={})


@pytest.mark.asyncio
async def test_relay_hub_offline_detection_and_redelivery_on_reconnect():
    online = False
    send = _recording_send()
    holder = send.holder
    hub = GmRelayHub(send=send, presence=lambda *_: online,
                     poll_interval=0.01, offline_grace=0.5, task_timeout=3.0)

    async def reconnect_and_answer():
        nonlocal online
        await asyncio.sleep(0.08)  # 短暂掉线（< 宽限 0.5s）：任务挂起不失败
        online = True
        await asyncio.sleep(0.05)
        # 重连后任务被重发（SSE 重连接不到更早的事件）。
        assert len(holder.events) >= 2
        hub.resolve("g", holder.events[-1][1]["task_id"], gm_uid="gm1",
                    payload={"content": "ok"})

    outcome, _ = await asyncio.gather(
        hub.dispatch("g", "gm1", kind="narrative", params={}),
        reconnect_and_answer(),
    )
    assert outcome == ("ok", 0)


@pytest.mark.asyncio
async def test_relay_hub_offline_beyond_grace_fails():
    hub = _fast_hub(_recording_send(), lambda *_: False)
    with pytest.raises(GmRelayOffline):
        await hub.dispatch("g", "gm1", kind="narrative", params={})


@pytest.mark.asyncio
async def test_relay_hub_tools_round_trip_and_abandon():
    send = _recording_send()
    holder = send.holder
    hub = _fast_hub(send, lambda *_: True)
    dispatching = asyncio.ensure_future(
        hub.dispatch("g", "gm1", kind="check",
                     params={"tools": [{"name": "roll"}], "tool_choice": "required"}))
    await asyncio.sleep(0.05)
    event = holder.events[-1][1]
    assert event["kind"] == "check"
    assert hub.resolve_tools("g", event["task_id"], gm_uid="gm1", payload={
        "tool_calls": [{"name": "roll", "arguments": {"dice": "1d20"}}],
        "total_tokens": 7}) == "resolved"
    calls, tokens = await dispatching
    assert calls == [{"name": "roll", "arguments": {"dice": "1d20"}}]
    assert tokens == 7
    # abandon：等待方收到取消异常。
    dispatching = asyncio.ensure_future(
        hub.dispatch("g", "gm1", kind="narrative", params={}))
    await asyncio.sleep(0.05)
    hub.abandon("g", holder.events[-1][1]["task_id"])
    with pytest.raises(GmRelayError, match="abandoned"):
        await dispatching


@pytest.mark.asyncio
async def test_relay_hub_rebind_swaps_channel():
    hub = GmRelayHub(poll_interval=0.01, offline_grace=0.05, task_timeout=2.0)
    # 未绑定时 presence 恒 False → 快速失败，不会悬挂。
    with pytest.raises(GmRelayOffline):
        await hub.dispatch("g", "gm1", kind="narrative", params={})
    send = _recording_send()
    holder = send.holder
    hub.rebind(presence=lambda *_: True, send=send)
    dispatching = asyncio.ensure_future(
        hub.dispatch("g", "gm1", kind="narrative", params={}))
    await asyncio.sleep(0.05)
    (game_key, task_id), _task = next(iter(hub._tasks.items()))
    assert hub.resolve(game_key, task_id, gm_uid="gm1",
                       payload={"content": "x"}) == "resolved"
    assert await dispatching == ("x", 0)
    assert holder.events and holder.events[0][2] == "gm1"


# -------------------------------------------------------------- relay client

@pytest.mark.asyncio
async def test_relay_client_call_returns_parsed_response():
    send = _recording_send()
    holder = send.holder
    hub = _fast_hub(send, lambda *_: True)

    async def executor():
        await asyncio.sleep(0.03)
        event = holder.events[-1][1]
        assert event["params"]["json_mode"] is False
        hub.resolve("g", event["task_id"], gm_uid="gm1",
                    payload={"content": "叙事\n---\n{\"state_update\": {\"hp\": 1}}",
                             "total_tokens": 9})

    client = GmRelayClient(hub=hub, game_key="g", gm_uid="gm1", kind="narrative")
    response, _ = await asyncio.gather(
        client.call("SYS", "USER", temperature=0.5, max_tokens=128), executor())
    assert response.content == "叙事\n---\n{\"state_update\": {\"hp\": 1}}"
    assert response.narration.strip() == "叙事"
    assert response.state_update == {"hp": 1}
    assert response.provider_used == "user-gm-client"
    assert client.providers == {} and client.default == "user-gm-client"


@pytest.mark.asyncio
async def test_relay_client_falls_back_to_server_on_relay_failure():
    hub = _fast_hub(_recording_send(), lambda *_: True, task_timeout=0.1)
    server = FakeServerClient()
    client = GmRelayClient(hub=hub, game_key="g", gm_uid="gm1",
                           server_fallback=server, fallback_enabled=True)
    response = await client.call("SYS", "USER", temperature=0.3, max_tokens=64)
    assert response.via == "server"  # relay 超时 → 同参转投服务端
    assert server.calls[0]["temperature"] == 0.3
    assert server.calls[0]["max_tokens"] == 64


@pytest.mark.asyncio
async def test_relay_client_without_fallback_raises_stable_error():
    hub = _fast_hub(_recording_send(), lambda *_: True, task_timeout=0.1)
    client = GmRelayClient(hub=hub, game_key="g", gm_uid="gm1",
                           server_fallback=None, fallback_enabled=False)
    with pytest.raises(GmModelNotConfigured) as excinfo:
        await client.call("SYS", "USER")
    assert excinfo.value.error_code == "GM_MODEL_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_relay_client_stream_and_tools_paths():
    send = _recording_send()
    holder = send.holder
    hub = _fast_hub(send, lambda *_: True)

    async def answer(kind_key, content):
        await asyncio.sleep(0.03)
        event = holder.events[-1][1]
        if kind_key == "tool_calls":
            hub.resolve_tools("g", event["task_id"], gm_uid="gm1",
                              payload={"tool_calls": content, "total_tokens": 3})
        else:
            hub.resolve("g", event["task_id"], gm_uid="gm1",
                        payload={"content": content, "total_tokens": 3})

    deltas: list[str] = []
    client = GmRelayClient(hub=hub, game_key="g", gm_uid="gm1")

    async def on_delta(text):
        deltas.append(text)

    response, _ = await asyncio.gather(
        client.call_stream("SYS", "U", on_delta=on_delta),
        answer("content", "流式整段"))
    assert response.content == "流式整段"
    assert deltas == ["流式整段"]  # v1 整段回传后一次性 on_delta

    tools_response, _ = await asyncio.gather(
        client.call_tools("SYS", "U", tools=[{"name": "roll"}],
                          force_tool_choice=True),
        answer("tool_calls", [{"name": "roll", "arguments": {"dice": "1d20"}}]))
    assert tools_response.tool_calls == [{"name": "roll", "arguments": {"dice": "1d20"}}]
    assert tools_response.provider_used == "user-gm-client"


# ------------------------------------------------------------------- service

@pytest.mark.asyncio
async def test_service_update_enforces_revision_and_rolls_back_save_failure():
    inst = table()
    saved = []

    async def save(_inst):
        saved.append(True)

    async def fail_save(_inst):
        raise OSError("disk full")

    service = GmRoutingService(GmRoutingDependencies(lambda _k: inst, save), runtime())
    result = await service.update("g", {"settings": user_settings(), "expected_revision": 0})
    assert result["ok"] is True
    assert inst.modules["gm_routing"]["mode"] == "user"
    assert saved == [True]
    assert (await service.update("g", {"settings": user_settings(), "expected_revision": 0})
            )["error_code"] == "invalid_or_stale_settings"
    assert (await service.update("g", {"settings": user_settings(), "extra": 1})
            )["error_code"] == "invalid_settings"
    failing = GmRoutingService(GmRoutingDependencies(lambda _k: inst, fail_save), runtime())
    before = copy.deepcopy(inst.modules["gm_routing"])
    with pytest.raises(OSError):
        await failing.update("g", {"settings": {"mode": "server", "user": None},
                                   "expected_revision": 1})
    assert inst.modules["gm_routing"] == before
    assert GmRoutingService(GmRoutingDependencies(lambda _k: None, save), runtime()).read(
        "missing")["error_code"] == "game_missing"


# ------------------------------------------------- pipeline failure surface

@pytest.mark.asyncio
async def test_round_processor_raises_stable_error_when_no_model_available():
    inst = table()
    apply_settings(inst)
    session_stats.replace_started_at(inst, "")
    processor = object.__new__(RoundProcessor)
    processor.llm_client = FakeServerClient("server-main")
    processor.set_gm_routing_runtime(runtime(no_server_model_config(), online=False))
    with pytest.raises(GmModelNotConfigured) as excinfo:
        await processor._begin_gm_generation(inst)
    assert excinfo.value.error_code == "GM_MODEL_NOT_CONFIGURED"
    assert excinfo.value.rolled_back is None
    assert "user GM" in str(excinfo.value)


@pytest.mark.asyncio
async def test_background_gm_client_yields_none_instead_of_raising():
    inst = table()
    apply_settings(inst)
    session_stats.replace_started_at(inst, "")
    processor = object.__new__(RoundProcessor)
    server_main = FakeServerClient("server-main")
    processor.llm_client = server_main
    # 后台任务（摘要/分镜）不允许抛配置错误：服务端可用时回退服务端。
    processor.set_gm_routing_runtime(runtime(online=False))
    async with processor._background_gm_client(inst) as client:
        assert client is server_main
    # 服务端也不可用 → yield None（调用方跳过该后台任务），不 raise。
    processor.set_gm_routing_runtime(runtime(no_server_model_config(), online=False))
    async with processor._background_gm_client(inst) as client:
        assert client is None
    # 在线 user GM：后台任务也走 relay 客户端，退出时正常关闭（无资源，幂等）。
    processor.set_gm_routing_runtime(runtime(online=True))
    async with processor._background_gm_client(inst) as client:
        assert isinstance(client, GmRelayClient)
    await asyncio.sleep(0)


def test_lifecycle_begin_passes_creation_assumption():
    inst = table()
    apply_settings(inst)
    # 创建期：presence 判 GM 离线（无 SSE、started_at 未写），但创建请求
    # 由 user GM 本人发起 → assume_user_online 必须直达 user 路由（relay
    # 任务会挂起重发，直到 GM 浏览器进入对局页连上 SSE）。
    session_stats.replace_started_at(inst, "")
    assert runtime(online=False).begin(
        inst, assume_user_online=True).source == "user"
    lifecycle = object.__new__(GameLifecycle)
    lifecycle.llm_client = SimpleNamespace()

    class Spy:
        def __init__(self):
            self.kwargs = None

        def begin(self, _inst, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(source="user", close=lambda: None)

    spy = Spy()
    lifecycle._gm_routing = spy
    lifecycle._begin_gm_generation(inst, assume_user_online=True)
    assert spy.kwargs == {"assume_user_online": True}


def test_turns_result_is_recoverable_409_with_stable_code():
    result = turn_failures.gm_model_result(
        table(), turns_service.GmModelNotConfigured("user GM is not configured")
    )
    assert result["status"] == 409
    payload = result["payload"]
    assert payload["ok"] is False
    assert payload["error_code"] == "GM_MODEL_NOT_CONFIGURED"
    assert payload["advanced"] is False  # 行动保留，user GM 修复后可重试
    assert "user GM" in payload["error"]


# ---------------------------------------------------------------- routes

@pytest.mark.asyncio
async def test_gm_routing_routes_require_gm_and_update_broadcasts(web_api):
    api, _, registry, _, _ = web_api
    inst = table()
    registry.register(inst)
    api._config_state.update(config())

    @web.middleware
    async def identity(request, handler):
        request["user_id"] = request.headers.get("User", "")
        request["owner_authenticated"] = False
        return await handler(request)

    from src.webui.routes.gm_routing import register
    app = web.Application(middlewares=[identity])
    app["api"] = api
    register(app)
    base = "/api/games/web%7Crouting%7Cbot/gm-routing"
    async with TestClient(TestServer(app)) as client:
        assert (await client.get(base, headers={"User": "stranger"})).status == 403
        assert (await client.get(base)).status == 403
        assert (await client.get("/api/games/web%7Cnone%7Cbot/gm-routing",
                                 headers={"User": "gm1"})).status == 404
        response = await client.get(base, headers={"User": "gm1"})
        assert response.status == 200
        view = await response.json()
        assert view["mode"] == "server"
        assert "api_key" not in json.dumps(view)
        response = await client.put(base, headers={"User": "gm1"}, json={
            "expected_revision": 0, "settings": user_settings()})
        assert response.status == 200
        updated = await response.json()
        assert updated["mode"] == "user"
        assert updated["revision"] == 1
        # 过期 revision → 400；非法载荷 → 400。
        assert (await client.put(base, headers={"User": "gm1"}, json={
            "expected_revision": 0, "settings": user_settings()})).status == 400
        assert (await client.put(base, headers={"User": "gm1"}, data="{")).status == 400


@pytest.mark.asyncio
async def test_gm_relay_routes_require_gm_and_resolve_via_hub(web_api):
    api, _, registry, _, _ = web_api
    inst = table()
    registry.register(inst)
    hub = api.gm_relay_hub
    hub.rebind(presence=lambda *_: True, send=_recording_send())

    @web.middleware
    async def identity(request, handler):
        request["user_id"] = request.headers.get("User", "")
        request["owner_authenticated"] = False
        return await handler(request)

    from src.webui.routes.gm_relay import register
    app = web.Application(middlewares=[identity])
    app["api"] = api
    register(app)
    dispatching = asyncio.ensure_future(
        hub.dispatch("web|routing|bot", "gm1", kind="narrative",
                     params={"system_prompt": "S"}))
    await asyncio.sleep(0.05)
    # 从 hub 内部任务表取 task_id（与下发事件一致）。
    (game_key, task_id), _task = next(iter(hub._tasks.items()))
    base = f"/api/games/web%7Crouting%7Cbot/gm-relay/tasks/{task_id}/result"
    async with TestClient(TestServer(app)) as client:
        # 非 GM / 未知任务 / 畸形 JSON。
        assert (await client.post(base, headers={"User": "stranger"},
                                  json={"content": "x"})).status == 403
        assert (await client.post("/api/games/web%7Cnone%7Cbot/gm-relay/tasks/x/result",
                                  headers={"User": "gm1"},
                                  json={"content": "x"})).status == 404
        assert (await client.post(base, headers={"User": "gm1"},
                                  data="{")).status == 400
        response = await client.post(base, headers={"User": "gm1"},
                                     json={"content": "回传正文", "total_tokens": 5})
        assert response.status == 200
        assert (await response.json())["outcome"] == "resolved"
    content, tokens = await dispatching
    assert content == "回传正文"
    assert tokens == 5


# ------------------------------------------------------- presence plumbing

def test_connection_pool_is_online_tracks_per_game_user():
    pool = ConnectionPool()

    class Resp:
        pass

    resp = Resp()
    pool.add("g", "gm1", resp)
    assert pool.is_online("g", "gm1") is True
    assert pool.is_online("g", "gm2") is False
    assert pool.is_online("other", "gm1") is False
    pool.remove("g", "gm1", resp)
    assert pool.is_online("g", "gm1") is False


# ------------------------------------------------------------ creation gate

def lifecycle_dependencies(*, llm_error=None, validator=None):
    def required(name):
        return SimpleNamespace(__name__=name)

    return GameLifecycleDependencies(
        registry=required("registry"),
        handler=required("handler"),
        rulesets=required("rulesets"),
        lorebook=None,
        worlds_dir=None,
        rules_dir=SimpleNamespace(),
        parse_game_key=lambda key: tuple(key.split("|")),
        llm_configuration_error=lambda _lang: llm_error,
        load_rule_by_id=lambda *_a, **_k: None,
        resolve_adventure_binding=lambda *_a, **_k: {},
        resolve_default_scene_image=lambda *_a, **_k: {},
        materialize_scene_image=lambda image: dict(image or {}),
        validate_map_background=lambda bg: dict(bg or {}),
        create_player=None,
        cleanup_orphan_game_templates=lambda _wid: 0,
        refresh_lorebook_index=lambda _wid: None,
        project_rule_id=lambda _inst: "",
        clean_public_narration=lambda text: text,
        validate_gm_routing=validator,
    )


def test_creation_gm_routing_validation_maps_injected_reasons():
    dependencies = lifecycle_dependencies(
        validator=lambda raw: ({"ok": False, "error_code": "INVALID_GM_ROUTING",
                                "error": "执行器备注无效"}
                               if raw and raw.get("mode") == "user"
                               and raw.get("user", {}).get("executor_label") == "gone"
                               else None))
    assert _validate_creation_gm_routing(dependencies, None) is None
    assert _validate_creation_gm_routing(dependencies, user_settings()) is None
    error = _validate_creation_gm_routing(dependencies, user_settings(
        user={"executor_label": "gone", "fallback_to_server": True}))
    assert error["error_code"] == "INVALID_GM_ROUTING"


def test_creation_gm_routing_minimal_shape_rejects_unknown_mode_without_runtime():
    dependencies = lifecycle_dependencies()  # 未注入运行时校验器（旧测试上下文）
    assert _validate_creation_gm_routing(dependencies, None) is None
    assert _validate_creation_gm_routing(dependencies, user_settings()) is None
    # 无运行时注入时仍有不依赖能力模块的字面白名单兜底。
    error = _validate_creation_gm_routing(dependencies, {"mode": "hybrid"})
    assert error["error_code"] == "INVALID_GM_ROUTING"
    error = _validate_creation_gm_routing(dependencies, ["mode"])
    assert error["error_code"] == "INVALID_GM_ROUTING"


@pytest.mark.asyncio
async def test_create_game_gate_bypassed_by_user_mode():
    from src.webui.services.game_lifecycle import create_game

    llm_error = {"ok": False, "error_code": "llm_not_configured",
                 "error": "尚未配置主模型"}
    gate_kept = lifecycle_dependencies(
        llm_error=llm_error, validator=lambda _raw: None)
    result = await create_game(gate_kept, "world", players=[{"name": "p"}])
    assert result["error_code"] == "llm_not_configured"

    # user GM 模式通过校验 → 放宽服务端 gate（执行器在 GM 浏览器，
    # 不要求服务端模型）；随后 world_id 预检失败证明执行流已越过 LLM gate。
    bypassed = lifecycle_dependencies(
        llm_error=llm_error, validator=lambda _raw: None)
    result = await create_game(
        bypassed, "", players=[{"name": "p"}], gm_routing=user_settings())
    assert result.get("error") == "非法 world_id"

    # server 模式 / 无 gm_routing：gate 不放宽。
    server_mode = lifecycle_dependencies(
        llm_error=llm_error, validator=lambda _raw: None)
    result = await create_game(
        server_mode, "world", players=[{"name": "p"}],
        gm_routing={"mode": "server", "user": None})
    assert result["error_code"] == "llm_not_configured"

    # 载荷非法：在任何 gate 之前拒绝。
    invalid = lifecycle_dependencies(
        llm_error=llm_error,
        validator=lambda _raw: {"ok": False, "error_code": "INVALID_GM_ROUTING",
                                "error": "GM 路由配置无效"})
    result = await create_game(invalid, "world", players=[{"name": "p"}],
                               gm_routing={"mode": "hybrid"})
    assert result["error_code"] == "INVALID_GM_ROUTING"


@pytest.mark.asyncio
async def test_web_api_validates_creation_payload_with_routing_runtime(web_api):
    api, _, _, _, _ = web_api
    api._config_state.update(config())
    # v2：user 模式不依赖服务端模型目录，语义错误才拒绝。
    assert api._validate_creation_gm_routing(user_settings()) is None
    assert api._validate_creation_gm_routing(None) is None
    assert api._validate_creation_gm_routing({"mode": "server", "user": None}) is None
    for bad in ({"mode": "hybrid"},
                user_settings(user={"executor_label": "x" * 200}),
                user_settings(user={"legacy": 1})):
        error = api._validate_creation_gm_routing(bad)
        assert error["error_code"] == "INVALID_GM_ROUTING"
