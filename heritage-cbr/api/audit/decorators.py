"""FastAPI 端点审计装饰器（适配 heritage-cbr /retrieve /adapt /revise /cold-start）

设计：
  - 装饰器包裹 async 端点，捕获 Request、提取 user / ip / session 信息
  - 在端点执行前后分别调用 AuditLogger 记录参数 / 结果 / 异常
  - 用户/角色识别：优先从 X-User-Id / X-User-Role 头读取，否则取默认 anonymous/guest
  - session_id 优先 X-Session-Id 头，否则自动生成 uuid4
  - 失败路径也会写一条 result=failure 的记录（异常信息入 error_message）

使用：
    @app.post("/retrieve")
    @audit_decorator(event_type=AuditEventType.CBR_RETRIEVE,
                     target_type="case",
                     extract_target_id=lambda req, resp: resp.get("top_k", [{}])[0].get("case_id") if resp.get("top_k") else None)
    async def retrieve(...): ...
"""

from __future__ import annotations

import uuid
import json
import logging
from functools import wraps
from typing import Callable, Optional, Any, Dict

from fastapi import Request

from .audit_logger import AuditLogger, AuditEventType

logger = logging.getLogger(__name__)


def audit_decorator(
    event_type: AuditEventType,
    target_type: str = "case",
    extract_target_id: Optional[Callable[[Any, Any], Optional[str]]] = None,
    extract_action_detail: Optional[Callable[[Any, Any], Dict[str, Any]]] = None,
    enabled: bool = True,
):
    """FastAPI 端点审计装饰器。

    Parameters
    ----------
    event_type : AuditEventType
        本次调用的事件类型
    target_type : str
        目标对象类型（case / weights / config / system）
    extract_target_id : callable, optional
        (request_payload, response_payload) -> target_id 字符串。
        缺省：从 Request 的第一个 path 参数或 None。
    extract_action_detail : callable, optional
        (request_payload, response_payload) -> action_detail 字典
        缺省：直接 str(pydantic_model) 后截断
    enabled : bool
        整体开关（来自 similarity_config.ENABLE_AUDIT 注入）
    """
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            print(f"[AUDIT-DBG] wrapper entered for {func.__name__}, enabled={enabled}", flush=True)
            if not enabled:
                return await func(*args, **kwargs)

            # 1) 提取 Request（FastAPI 第一个参数或 kwargs）
            request: Optional[Request] = kwargs.get("request")
            if request is None:
                for a in args:
                    if isinstance(a, Request):
                        request = a
                        break

            # 2) 请求载荷（Pydantic model 序列化）
            request_payload = _safe_payload(kwargs)
            # 把 pydantic body 单独提取
            body_payload = _extract_body_payload(args, kwargs)

            # 3) 用户 / 角色 / IP / session
            user_id = "anonymous"
            user_role = "guest"
            ip_address = ""
            session_id = ""
            if request is not None:
                user_id = request.headers.get("X-User-Id", "anonymous")
                user_role = request.headers.get("X-User-Role", "guest")
                ip_address = request.client.host if request.client else ""
                session_id = request.headers.get("X-Session-Id", str(uuid.uuid4()))

            # 4) 端点执行
            event_id = None
            result = "success"
            error_message = None
            response_payload: Any = None
            try:
                response_payload = await func(*args, **kwargs)
                return response_payload
            except Exception as e:
                result = "failure"
                error_message = f"{type(e).__name__}: {str(e)[:500]}"
                raise
            finally:
                # 5) 写审计日志（失败也要写）
                try:
                    import asyncpg
                    import os

                    # DB_CONFIG 在 main.py 里，装饰器不依赖 main（避免循环），
                    # 直接从环境变量构造配置
                    db_config = {
                        "host": os.environ.get("DB_HOST", "localhost"),
                        "port": int(os.environ.get("DB_PORT", 5432)),
                        "database": os.environ.get("DB_NAME", "heritage_cbr"),
                        "user": os.environ.get("DB_USER", "cbr"),
                        "password": os.environ.get("DB_PASSWORD", "cbr_dev_2026"),
                    }

                    target_id = None
                    action_detail: Dict[str, Any] = {}
                    try:
                        if extract_target_id and response_payload is not None:
                            target_id = extract_target_id(body_payload, response_payload)
                        if extract_action_detail and response_payload is not None:
                            action_detail = extract_action_detail(body_payload, response_payload)
                        else:
                            action_detail = _default_action_detail(body_payload, response_payload)
                    except Exception as e:
                        logger.warning("audit_decorator extract failed: %s", e)
                        action_detail = {"_extract_error": str(e)[:200]}

                    conn = await asyncpg.connect(**db_config)
                    try:
                        audit = AuditLogger()
                        audit.bind(conn)
                        event_id = await audit.log(
                            event_type=event_type,
                            user_id=user_id,
                            user_role=user_role,
                            ip_address=ip_address,
                            session_id=session_id,
                            target_type=target_type,
                            target_id=target_id,
                            action_detail=action_detail,
                            result=result,
                            error_message=error_message,
                        )
                    finally:
                        await conn.close()
                except Exception as e:
                    # 审计失败不能影响主流程
                    import traceback
                    print(f"[AUDIT FAIL] {type(e).__name__}: {e}", flush=True)
                    traceback.print_exc()

        return wrapper
    return decorator


def _safe_payload(kwargs: dict) -> Any:
    """从 kwargs 中提取 pydantic body，避开 Request / BackgroundTasks。"""
    return {k: v for k, v in kwargs.items()
            if not k.startswith("_") and k not in ("request", "background")}


def _extract_body_payload(args, kwargs) -> Any:
    """在 Pydantic FastAPI 端点中，body 是 pydantic model 形式参数。

    装饰器层面没法直接判断，约定：把 kwargs 中第一个 Pydantic BaseModel 视为 body。
    """
    try:
        from pydantic import BaseModel
        for k, v in kwargs.items():
            if isinstance(v, BaseModel):
                return v.model_dump() if hasattr(v, "model_dump") else v.dict()
        # 也可能在 args 中（FastAPI 把 body 作为位置参数注入）
        for v in args:
            if hasattr(v, "model_dump") and hasattr(v, "__class__") and v.__class__.__bases__ and \
               any("BaseModel" in b.__name__ for b in v.__class__.__mro__):
                return v.model_dump() if hasattr(v, "model_dump") else v.dict()
    except Exception:
        pass
    return None


def _default_action_detail(request_payload, response_payload) -> Dict[str, Any]:
    """默认 action_detail：截断 body 与 response，避免日志撑爆。"""
    detail: Dict[str, Any] = {}
    if request_payload is not None:
        s = _safe_json(request_payload)
        detail["request"] = s[:512] + "…" if len(s) > 512 else s
    if response_payload is not None:
        s = _safe_json(response_payload)
        detail["response_summary"] = s[:512] + "…" if len(s) > 512 else s
    return detail


def _safe_json(obj) -> str:
    try:
        return json.dumps(obj, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(obj)[:512]
