"""Persisted GM routing. user GM = client-side execution; saves store intent only.

本局 GM 路由（schema 2）：``mode`` 为 ``server``（服务端模型）或 ``user``（user GM）。
user 模式下生成请求**不由服务端发出**：服务端把拼好的任务经对局 SSE 推给在线
GM 的浏览器，由 GM 端执行器（本地推理服务 / GM 自己的 API key / 手动粘贴）完成，
仅将结果回传服务端。因此存档只保存「意图与开关」——``executor_label`` 是纯展示
用的执行器备注；执行器的真实配置（base_url / model / api_key）只存在 GM 的浏览器
本地，绝不落服务端，存档与配置目录均不涉及。user GM 掉线时运行时自动回退服务端
全局模型（``fallback_to_server``）。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from src.engine.module_state import ModuleStateSpec, get_module_state, register_module_state, set_module_state

MODULE_NAME = "gm_routing"
SCHEMA_VERSION = 2
MODES = ("server", "user")
USER_FIELDS = ("executor_label", "fallback_to_server")
_LABEL_MAX = 80


def fresh() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "revision": 0,
        "mode": "server",
        "user": None,
    }


def ensure(raw: Any) -> dict[str, Any]:
    # Unknown or corrupt existing routing is never silently replaced by defaults.
    return raw if isinstance(raw, dict) else fresh()


def validate_user_settings(raw: Any) -> dict[str, Any]:
    """校验 user GM 配置。执行器本体在 GM 浏览器端，这里只有展示备注与回退开关。"""
    if raw is None:
        return {"executor_label": "", "fallback_to_server": True}
    if not isinstance(raw, dict) or raw.keys() - set(USER_FIELDS):
        raise ValueError("unsupported GM routing fields")
    label = raw.get("executor_label")
    if label is None:
        label = ""
    if not isinstance(label, str) or len(label) > _LABEL_MAX:
        raise ValueError("invalid GM routing executor_label")
    return {
        "executor_label": label.strip(),
        "fallback_to_server": raw.get("fallback_to_server") is not False,
    }


def settings_state(instance: Any) -> dict[str, Any]:
    slot = get_module_state(instance, MODULE_NAME)
    if (type(slot.get("revision")) is not int or slot["revision"] < 0
            or slot.get("mode") not in MODES):
        raise ValueError("invalid GM routing state")
    validate_user_settings(slot.get("user"))
    return slot


def effective_settings(instance: Any) -> dict[str, Any]:
    """返回本局生效的 user GM 配置（已校验、深拷贝）。"""
    return deepcopy(validate_user_settings(settings_state(instance)["user"]))


def update_settings(instance: Any, raw: Any, *, expected_revision: int) -> int:
    """在调用方 authority gate 内整体替换 GM 路由配置；revision 乐观并发。"""
    mode = raw.get("mode") if isinstance(raw, dict) else None
    if mode not in MODES:
        raise ValueError("invalid GM routing mode")
    user = validate_user_settings(raw.get("user") if isinstance(raw, dict) else None)
    slot = settings_state(instance)
    if type(expected_revision) is not int or expected_revision != slot["revision"]:
        raise ValueError("GM routing revision changed")
    slot["mode"] = mode
    slot["user"] = user if mode == "user" else None
    slot["revision"] += 1
    return slot["revision"]


def routing_token(instance: Any) -> int | None:
    """生成期快照令牌：路由配置变化即可废弃在飞结果。"""
    try:
        return settings_state(instance)["revision"]
    except ValueError:
        return None


def restore_settings(instance: Any, before: dict[str, Any]) -> None:
    set_module_state(instance, MODULE_NAME, deepcopy(before))


register_module_state(ModuleStateSpec(MODULE_NAME, SCHEMA_VERSION, fresh, ensure))
