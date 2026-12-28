"""user GM 的 client 端执行通道：LLM 调用经对局 SSE 下发给 GM 浏览器执行。

职责边界：服务端仍负责拼 prompt（WorldPrompt / ContextBuilder）与解析结果
（parser / tool_calls 校验）；「文本进出模型」这一步交给在线 GM 的浏览器内
执行器（本地推理服务 / GM 自己的 API key / 手动粘贴），仅结果回传服务端。
执行器的真实配置（base_url / model / api_key）只存在 GM 浏览器本地，服务端
与存档零接触；回传接口只认 GM 本人的在线会话（SSE presence 归属）。

失败语义：relay 失败（超时 / GM 掉线 / 执行器报错）时按本局 fallback_to_server
设置回退服务端全局模型；无服务端兜底则抛 GmModelNotConfigured，行动保留可重试
（与 CHECK_MODEL_NOT_CONFIGURED 同构的稳定错误码契约）。
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import uuid4

from src.commands.round_processor import GmModelNotConfigured
from src.llm.client import LLMClient, LLMResponse, LLMToolResponse

logger = logging.getLogger("trpg")

#: GM 浏览器执行器在 SSE 事件里看到的任务类型（前端按 kind 选模型/展示文案）。
TASK_KINDS = ("narrative", "check", "opening", "swipe", "kp", "recap", "other")

_DEFAULT_TASK_TIMEOUT = 300.0   # 手动粘贴也算一种执行器，给足时间
_POLL_INTERVAL = 2.0
_OFFLINE_GRACE = 12.0           # SSE 短暂抖动不算掉线；持续断开才判 relay 失败


class GmRelayError(RuntimeError):
    """relay 通道失败（执行器报错 / 结果无效）。"""


class GmRelayTimeout(GmRelayError):
    """任务超时：GM 未在期限内回传结果。"""


class GmRelayOffline(GmRelayError):
    """GM 浏览器持续离线：任务无人执行。"""


@dataclass
class _RelayTask:
    game_key: str
    task_id: str
    gm_uid: str
    kind: str
    future: "asyncio.Future[tuple[Any, int]]"
    created_at: float = field(default_factory=time.monotonic)
    delivered_at: float = 0.0


class GmRelayHub:
    """对局 → GM 的 pending 任务表；下发走 SSE 定向推送，回传走 REST。

    send / presence 由应用层注入（ConnectionPool.broadcast 与 is_online 的
    包装），hub 自身不持有连接资源，可随 composition 重建。
    """

    def __init__(
        self,
        *,
        send: Callable[..., Any] | None = None,
        presence: Callable[[str, str], bool] | None = None,
        task_timeout: float = _DEFAULT_TASK_TIMEOUT,
        poll_interval: float = _POLL_INTERVAL,
        offline_grace: float = _OFFLINE_GRACE,
    ) -> None:
        self._send: Callable[..., Any] = send or self._noop_send
        self._presence: Callable[[str, str], bool] = presence or (lambda *_: False)
        self._task_timeout = task_timeout
        self._poll_interval = poll_interval
        self._offline_grace = offline_grace
        self._tasks: dict[tuple[str, str], _RelayTask] = {}

    @staticmethod
    async def _noop_send(*_args: Any, **_kwargs: Any) -> None:
        return None

    def rebind(
        self,
        *,
        send: Callable[..., Any] | None = None,
        presence: Callable[[str, str], bool] | None = None,
    ) -> None:
        """应用层（bootstrap / 配置热重载）重绑 SSE 通道；传 None 保持不变。"""
        if send is not None:
            self._send = send
        if presence is not None:
            self._presence = presence

    # ---------------------------------------------------------------- dispatch

    async def dispatch(self, game_key: str, gm_uid: str, *, kind: str, params: dict) -> tuple[str, int]:
        """下发一个生成任务并等待 GM 端回传；返回 (content, total_tokens)。

        GM 掉线期间任务挂起；重新上线（SSE 重连）会自动重发，避免重连竞态
        丢任务。持续离线超过宽限或总超时则抛 GmRelayOffline / GmRelayTimeout。
        """
        if kind not in TASK_KINDS:
            kind = "other"
        task_id = uuid4().hex[:12]
        loop = asyncio.get_running_loop()
        task = _RelayTask(
            game_key=game_key, task_id=task_id, gm_uid=gm_uid, kind=kind,
            future=loop.create_future(),
        )
        self._tasks[(game_key, task_id)] = task
        deadline = task.created_at + self._task_timeout
        offline_since: float | None = None
        try:
            while True:
                online = bool(self._presence(game_key, gm_uid))
                now = time.monotonic()
                if online:
                    offline_since = None
                    if not task.delivered_at or now - task.delivered_at > self._poll_interval:
                        # 首次下发 + 重连后重发（SSE 重连收不到更早的事件）
                        task.delivered_at = now
                        await self._send(game_key, {
                            "type": "gm_relay_task",
                            "task_id": task_id,
                            "kind": task.kind,
                            "deadline_ts": time.time() + max(0.0, deadline - now),
                            "params": params,
                        }, private_uid=gm_uid)
                elif offline_since is None:
                    offline_since = now
                if task.future.done():
                    return await task.future
                if now >= deadline:
                    raise GmRelayTimeout(
                        f"user GM 执行器 {self._task_timeout:.0f}s 未回传 (task={task_id})")
                if offline_since is not None and now - offline_since > self._offline_grace:
                    raise GmRelayOffline(
                        f"user GM 浏览器离线 (task={task_id}, offline>{self._offline_grace:.0f}s)")
                try:
                    await asyncio.wait_for(
                        asyncio.shield(task.future), timeout=self._poll_interval)
                except asyncio.TimeoutError:
                    pass
        finally:
            self._tasks.pop((game_key, task_id), None)

    # ---------------------------------------------------------------- resolve

    def resolve(self, game_key: str, task_id: str, *, gm_uid: str, payload: dict) -> str:
        """GM 端回传；只接受该任务下发对象本人的结果。返回处理结果描述。"""
        task = self._tasks.get((game_key, str(task_id or "")))
        if task is None or task.gm_uid != gm_uid:
            return "unknown_task"
        if task.future.done():
            return "already_resolved"
        if not isinstance(payload, dict):
            task.future.set_exception(GmRelayError("relay result must be an object"))
            return "invalid"
        if payload.get("ok") is False:
            message = str(payload.get("error") or "user GM 执行器失败")[:500]
            task.future.set_exception(GmRelayError(message))
            return "executor_error"
        content = payload.get("content")
        if not isinstance(content, str) or not content.strip():
            task.future.set_exception(GmRelayError("relay result content is empty"))
            return "invalid"
        tokens = payload.get("total_tokens")
        if not isinstance(tokens, int) or tokens < 0:
            tokens = 0
        task.future.set_result((content, tokens))
        return "resolved"

    def resolve_tools(self, game_key: str, task_id: str, *, gm_uid: str, payload: dict) -> str:
        """call_tools 任务的回传；tool_calls 数组经 events 通道回传给等待方。"""
        task = self._tasks.get((game_key, str(task_id or "")))
        if task is None or task.gm_uid != gm_uid:
            return "unknown_task"
        if task.future.done():
            return "already_resolved"
        if not isinstance(payload, dict):
            task.future.set_exception(GmRelayError("relay tool result must be an object"))
            return "invalid"
        if payload.get("ok") is False:
            message = str(payload.get("error") or "user GM 执行器失败")[:500]
            task.future.set_exception(GmRelayError(message))
            return "executor_error"
        calls = payload.get("tool_calls")
        if not isinstance(calls, list) or not calls:
            task.future.set_exception(GmRelayError("relay tool_calls is empty"))
            return "invalid"
        tokens = payload.get("total_tokens")
        if not isinstance(tokens, int) or tokens < 0:
            tokens = 0
        task.future.set_result((calls, tokens))
        return "resolved"

    def pending_count(self, game_key: str = "") -> int:
        if not game_key:
            return len(self._tasks)
        return sum(1 for key in self._tasks if key[0] == game_key)

    def abandon(self, game_key: str, task_id: str) -> None:
        """服务端主动放弃任务（如对局进入终态），等待方收到取消异常。"""
        task = self._tasks.pop((game_key, str(task_id or "")), None)
        if task is not None and not task.future.done():
            task.future.set_exception(GmRelayError("relay task abandoned by server"))


class GmRelayClient:
    """LLMClient 同接口的 relay 实现：把推理转成 GM 浏览器任务。

    - call / call_stream：回传 content，服务端用与直连一致的解析产出 LLMResponse
      （call_stream v1 为整段回传，成功后一次性 on_delta，行为同构）。
    - call_tools：回传规整后的 tool_calls 数组（[{name, arguments: dict}]）。
    - relay 失败时按构造参数回退服务端客户端；无兜底则抛 GmModelNotConfigured。
    """

    provider_name = "user-gm-client"

    def __init__(
        self,
        *,
        hub: GmRelayHub,
        game_key: str,
        gm_uid: str,
        kind: str = "narrative",
        server_fallback: Any = None,
        fallback_enabled: bool = True,
    ) -> None:
        self._hub = hub
        self._game_key = game_key
        self._gm_uid = gm_uid
        self._kind = kind
        self._server_fallback = server_fallback
        self._fallback_enabled = fallback_enabled
        # 兼容调用方对 LLMClient 的展示性属性访问（如预算估算、日志）。
        self.providers: dict[str, Any] = {}
        self.default = self.provider_name

    # ---------------------------------------------------------------- helpers

    async def _relay(self, params: dict):
        return await self._hub.dispatch(self._game_key, self._gm_uid,
                                        kind=self._kind, params=params)

    async def _with_fallback(self, params: dict):
        """relay 一次；失败时按配置返回 None（由调用分支转投服务端客户端），
        无服务端兜底则抛 GmModelNotConfigured（行动保留可重试）。"""
        try:
            return await self._relay(params)
        except GmRelayError as exc:
            if self._fallback_enabled and self._server_fallback is not None:
                logger.warning("user GM relay 失败，回退服务端模型 (%s): %s",
                               self._game_key, exc)
                return None
            raise GmModelNotConfigured(f"user GM 执行器不可用: {exc}") from exc

    # ---------------------------------------------------------------- API

    async def call(
        self,
        system_prompt: str,
        user_message: str,
        *,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        force_provider: str | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        params = {
            "system_prompt": system_prompt, "user_message": user_message,
            "temperature": temperature, "max_tokens": max_tokens,
            "json_mode": json_mode,
        }
        outcome = await self._with_fallback(params)
        if outcome is None:
            return await self._server_fallback.call(
                system_prompt, user_message,
                temperature=temperature, max_tokens=max_tokens,
                force_provider=force_provider, json_mode=json_mode)
        content, tokens = outcome
        return LLMClient._to_response(content, tokens, self.provider_name)

    async def call_stream(
        self,
        system_prompt: str,
        user_message: str,
        *,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        force_provider: str | None = None,
        json_mode: bool = False,
        on_delta=None,
    ) -> LLMResponse:
        params = {
            "system_prompt": system_prompt, "user_message": user_message,
            "temperature": temperature, "max_tokens": max_tokens,
            "json_mode": json_mode, "stream_hint": True,
        }
        outcome = await self._with_fallback(params)
        if outcome is None:
            return await self._server_fallback.call_stream(
                system_prompt, user_message,
                temperature=temperature, max_tokens=max_tokens,
                force_provider=force_provider, json_mode=json_mode, on_delta=on_delta)
        content, tokens = outcome
        if on_delta is not None:
            await on_delta(content)
        return LLMClient._to_response(content, tokens, self.provider_name)

    async def call_tools(
        self,
        system_prompt: str,
        user_message: str,
        *,
        tools: list[dict[str, Any]],
        max_tokens: int = 4096,
        temperature: float = 0.1,
        force_tool_choice: bool = True,
    ) -> LLMToolResponse:
        params = {
            "system_prompt": system_prompt, "user_message": user_message,
            "temperature": temperature, "max_tokens": max_tokens,
            "tools": tools, "tool_choice": "required" if force_tool_choice else "auto",
        }
        try:
            calls_tokens = await self._relay(params)
        except GmRelayError as exc:
            if self._fallback_enabled and self._server_fallback is not None:
                logger.warning("user GM relay(tools) 失败，回退服务端模型 (%s): %s",
                               self._game_key, exc)
                return await self._server_fallback.call_tools(
                    system_prompt, user_message, tools=tools,
                    max_tokens=max_tokens, temperature=temperature,
                    force_tool_choice=force_tool_choice)
            raise GmModelNotConfigured(f"user GM 执行器不可用: {exc}") from exc
        calls, tokens = calls_tokens
        return LLMToolResponse(
            tool_calls=calls, total_tokens=tokens,
            provider_used=self.provider_name, native_tools=True)
