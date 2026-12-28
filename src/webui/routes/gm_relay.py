"""user GM client 执行器的任务回传路由（GM only）。

任务由 GmRelayHub 经对局 SSE 定向下发给 GM 本人的浏览器；执行器完成生成后
把结果 POST 回这里。校验：请求者是该对局 GM，且任务确实下发给了同一 uid
（杜绝他人或他端替答）。结果原样交给 hub 唤醒等待中的回合生成。
"""
from aiohttp import web

from src.webui.routes._common import _get_api
from src.webui.viewer import viewer_for


def _denied(request: web.Request) -> web.Response | None:
    inst = _get_api(request).get_game_instance(request.match_info["game_key"])
    if inst is None:
        return web.json_response({"ok": False, "error_code": "game_missing"}, status=404)
    if not viewer_for(request, inst).is_gm:
        return web.json_response({"ok": False, "error": "GM only"}, status=403)
    return None


async def _submit(request: web.Request, *, tools: bool) -> web.Response:
    denied = _denied(request)
    if denied is not None:
        return denied
    hub = _get_api(request).gm_relay_hub
    if hub is None:
        return web.json_response({"ok": False, "error_code": "relay_disabled"}, status=503)
    try:
        body = await request.json()
    except (ValueError, TypeError):
        return web.json_response({"ok": False, "error_code": "invalid_result"}, status=400)
    uid = str(request.get("user_id", "") or "")
    outcome = (
        hub.resolve_tools if tools else hub.resolve
    )(
        request.match_info["game_key"],
        request.match_info["task_id"],
        gm_uid=uid, payload=body if isinstance(body, dict) else {},
    )
    if outcome == "unknown_task":
        return web.json_response({"ok": False, "error_code": "unknown_task"}, status=404)
    return web.json_response({"ok": True, "outcome": outcome})


async def submit_result(request: web.Request) -> web.Response:
    return await _submit(request, tools=False)


async def submit_tools_result(request: web.Request) -> web.Response:
    return await _submit(request, tools=True)


def register(app: web.Application) -> None:
    app.router.add_post(
        "/api/games/{game_key}/gm-relay/tasks/{task_id}/result", submit_result)
    app.router.add_post(
        "/api/games/{game_key}/gm-relay/tasks/{task_id}/tools-result", submit_tools_result)
