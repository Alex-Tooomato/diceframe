"""本局 GM 路由（user GM / 服务端 GM）的运行时解析与持久化服务。

schema 2 语义：user GM 的生成**不由服务端发出**——服务端把拼好的任务经
GmRelayHub 下发给在线 GM 的浏览器执行器（本地推理 / GM 自己的 key / 手动
粘贴），仅结果回传（见 ``gm_relay``）。因此：

- 服务端不再为 user GM 解析模型引用；执行器配置只存在 GM 浏览器本地。
- presence 判定仍是 SSE 连接池 ``is_online`` + 建局宽限窗；user GM 掉线时
  整体回退服务端全局模型（``fallback_to_server``），relay 运行期失败由
  GmRelayClient 按同一开关回退服务端客户端。
- 服务端默认客户端由 composition 管理生命周期，这里只透传引用、绝不关闭。
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from src.engine.modules import gm_routing
from src.engine.modules import session_stats
from src.webui.services._common import _GAME_KEY_SEP
from src.webui.services.gm_relay import GmRelayClient, GmRelayHub

# 建局后的宽限窗：纯 AI 桌建局即自动推进首轮，此时 GM 的 SSE 可能尚未建立。
_CREATION_GRACE_SECONDS = 180


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_activity(raw: Any) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


@dataclass
class GmGeneration:
    """一次 GM 生成（叙事 / 检定规划 / 改写）使用的有效客户端集合。"""

    llm_client: Any
    check_llm_client: Any | None
    check_model_enabled: bool
    source: str  # "user" | "server"
    reason: str  # "" 或回退原因码（gm_offline / model_unavailable ...）
    owns_clients: bool = False

    async def close(self) -> None:
        if self.owns_clients:
            for client in (self.llm_client, self.check_llm_client):
                closer = getattr(client, "close", None)
                if closer is not None:
                    await closer()


class GmRoutingRuntime:
    """Live resolver for per-game GM routing, injected at composition."""

    def __init__(
        self,
        *,
        config_state: Callable[[], dict],
        server_clients: Callable[[], tuple[Any, Any | None, bool]],
        presence: Callable[[str, str], bool] | None = None,
        relay_hub: GmRelayHub | None = None,
    ):
        self._config_state = config_state
        self._server_clients = server_clients
        self._presence = presence
        self._relay_hub = relay_hub

    # ------------------------------------------------------------------ helpers

    def set_presence_probe(self, probe: Callable[[str, str], bool] | None) -> None:
        """应用层注入 SSE presence 探针；配置热重载换 WebAPI 后重绑。"""
        self._presence = probe

    def set_relay_hub(self, hub: GmRelayHub | None) -> None:
        self._relay_hub = hub

    def _config(self) -> dict:
        return self._config_state() or {}

    def user_gm_online(self, instance: Any) -> bool:
        gm_uid = str(getattr(instance, "gm_uid", "") or "")
        if not gm_uid:
            return False
        game_key = _GAME_KEY_SEP.join(str(part) for part in instance.game_key)
        if self._presence is not None and self._presence(game_key, gm_uid):
            return True
        started = _parse_activity(session_stats.started_at(instance))
        return bool(started and _now() - started <= timedelta(seconds=_CREATION_GRACE_SECONDS))

    # ------------------------------------------------------------------ resolve

    def _resolve_view(
        self, instance: Any, *, assume_user_online: bool = False
    ) -> dict[str, Any]:
        """解析本局当前生效的 GM 路由视图；不构建客户端，供 project/begin 共用。

        ``assume_user_online``：创建期由生命周期层显式声明"创建请求正由 user GM
        本人发起"，跳过 presence 判定（此时 GM 席位与 SSE 连接都尚未建立）。
        """
        view: dict[str, Any] = {
            "source": "server",
            "reason": "",
            "mode": "server",
            "user": None,
            "user_gm_online": False,
        }
        try:
            slot = gm_routing.settings_state(instance)
            view["mode"] = slot["mode"]
            view["user"] = gm_routing.validate_user_settings(slot["user"])
            view["revision"] = slot["revision"]
        except ValueError:
            view["reason"] = "unsupported_settings"
            return view
        if view["mode"] != "user":
            return view

        view["user_gm_online"] = (
            True if assume_user_online else self.user_gm_online(instance)
        )
        if not view["user_gm_online"]:
            view["reason"] = "gm_offline"
            return view
        if self._relay_hub is None:
            # relay 通道未装配（精简宿主/测试）：有服务端客户端即可补位，否则不可用。
            view["reason"] = "model_unavailable" if self._server_clients()[0] is None else ""
            return view
        view["source"] = "user"
        return view

    def begin(self, instance: Any, *, assume_user_online: bool = False) -> GmGeneration:
        """解析本局这一刻应使用的 GM 客户端；临时客户端由调用方负责 close。"""
        view = self._resolve_view(instance, assume_user_online=assume_user_online)
        server_llm, server_check, server_check_enabled = self._server_clients()

        if view["source"] != "user":
            reason = view["reason"]
            if server_llm is None:
                # 服务端没有可用主模型客户端（composition 未构建）才是不可恢复。
                reason = "model_unavailable"
            elif reason == "unsupported_settings":
                reason = ""  # 旧/损坏槽位按服务端默认路由执行，不阻断对局
            return GmGeneration(server_llm, server_check, server_check_enabled,
                                "server", reason)

        user = view["user"] or {}
        fallback_to_server = user.get("fallback_to_server", True)
        gm_uid = str(getattr(instance, "gm_uid", "") or "")
        game_key = _GAME_KEY_SEP.join(str(part) for part in instance.game_key)
        # relay 失败时的服务端兜底：真实客户端在位才启用（配置热重载间隙仍可用）。
        server_fallback = server_llm if (fallback_to_server and server_llm is not None) else None
        llm_client = GmRelayClient(
            hub=self._relay_hub, game_key=game_key, gm_uid=gm_uid,
            kind="narrative",
            server_fallback=server_fallback, fallback_enabled=server_fallback is not None,
        )
        # 检定：跟随服务端全局检定开关。开启时给独立 relay 通道（kind=check，
        # 前端执行器可配不同模型，例如用本地小模型跑判定）；未开启时检定与
        # 叙事共用同一 client（RoundProcessor 既有降级路径）。
        check_client: Any | None = None
        check_enabled = False
        if server_check_enabled:
            check_fallback = server_check if fallback_to_server else None
            check_client = GmRelayClient(
                hub=self._relay_hub, game_key=game_key, gm_uid=gm_uid,
                kind="check",
                server_fallback=check_fallback, fallback_enabled=check_fallback is not None,
            )
            check_enabled = True
        return GmGeneration(llm_client, check_client, check_enabled,
                            "user", "", owns_clients=True)

    # ------------------------------------------------------------------ project

    def project(self, instance: Any) -> dict[str, Any]:
        try:
            slot = gm_routing.settings_state(instance)
            revision = slot["revision"]
            mode = slot["mode"]
            user = gm_routing.validate_user_settings(slot["user"])
        except ValueError:
            revision, mode, user = 0, "server", gm_routing.validate_user_settings(None)
        view = self._resolve_view(instance)
        config = self._config()
        return {
            "ok": True,
            "revision": revision,
            "mode": mode,
            "user": deepcopy(user),
            "effective": {
                "source": view["source"],
                "reason": view["reason"],
                "user_gm_online": view["user_gm_online"],
                "executor": "client",
            },
            "application": {
                "provider_ref": str(config.get("llm_provider_ref") or ""),
                "model": str(config.get("model") or ""),
                "check_model_enabled": bool(config.get("check_model_enabled")),
                "check_provider_ref": str(config.get("check_provider_ref") or ""),
                "check_model": str(config.get("check_model") or ""),
            },
        }

    def validate_settings(self, raw: Any) -> None:
        """保存/创建前的完整校验。

        schema 2 起 user GM 的执行器在 GM 浏览器本地配置，服务端只校验槽位
        语义（mode / executor_label / fallback_to_server），不再要求服务端
        目录里有可解析模型。
        """
        mode = raw.get("mode") if isinstance(raw, dict) else None
        if mode not in gm_routing.MODES:
            raise ValueError("invalid_mode")
        gm_routing.validate_user_settings(raw.get("user") if isinstance(raw, dict) else None)

    def validate_selection(self, instance: Any, raw: Any) -> None:
        """保存前的完整解析校验（见 :meth:`validate_settings`）。"""
        del instance  # 路由解析只读 live 配置，与具体对局无关
        self.validate_settings(raw)

    def apply_creation_settings(self, instance: Any, settings: dict[str, Any]) -> None:
        """创建事务内把开局选择写入路由槽位（revision 从 fresh 的 0 起步）。

        由 GameLifecycleDependencies.apply_gm_routing 注入调用——核心创建流程
        通过钩子使用本能力，不直接 import 能力模块（shrink-only 基线）。
        """
        self.validate_settings(settings)
        gm_routing.update_settings(instance, settings, expected_revision=0)


@dataclass(frozen=True)
class GmRoutingDependencies:
    get_instance: Callable[[str], Any | None]
    save_instance: Callable[[Any], Awaitable[None]]


class GmRoutingService:
    """GM-only 路由读写服务：authority gate + 乐观并发 + 保存失败回滚。"""

    def __init__(self, dependencies: GmRoutingDependencies, runtime: GmRoutingRuntime):
        self._dependencies = dependencies
        self.runtime = runtime

    def read(self, game_key: str) -> dict:
        inst = self._dependencies.get_instance(game_key)
        return self.runtime.project(inst) if inst else {"ok": False, "error_code": "game_missing"}

    async def update(self, game_key: str, body: Any) -> dict:
        inst = self._dependencies.get_instance(game_key)
        if inst is None:
            return {"ok": False, "error_code": "game_missing"}
        if not isinstance(body, dict) or body.keys() - {"settings", "expected_revision"}:
            return {"ok": False, "error_code": "invalid_settings"}
        settings = body.get("settings")
        try:
            async with inst.authoritative_write() as entered:
                if not entered:
                    return {"ok": False, "error_code": "game_busy"}
                self.runtime.validate_selection(inst, settings)
                before = deepcopy(gm_routing.settings_state(inst))
                gm_routing.update_settings(
                    inst, settings, expected_revision=body.get("expected_revision"))
                try:
                    await self._dependencies.save_instance(inst)
                except BaseException:
                    gm_routing.restore_settings(inst, before)
                    raise
        except ValueError:
            return {"ok": False, "error_code": "invalid_or_stale_settings"}
        return self.runtime.project(inst)
