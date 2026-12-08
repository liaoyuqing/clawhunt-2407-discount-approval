"""HTTP 层：会话签发、档位配置读写与审批路由判定。

身份来源是服务端签发的会话 token（X-Session-Token），不再是客户端自报的身份头；
X-Actor-Id 仅用于「声称身份与会话身份不一致 -> 403」的对照。
"""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .config import Settings
from .db import configure_engine, get_session_factory
from .demo_iam import build_demo_iam
from .errors import ActorUnknown, DomainError, Forbidden
from .iam import IamPort
from .schemas import RouteOut, RouteRequest, SessionIn, SessionOut, TierConfigIn, TierConfigOut
from .service import get_config, resolve_route, update_config
from .session import SessionStore


def create_app(
    *,
    iam: IamPort | None = None,
    database_url: str | None = None,
    org_id: str | None = None,
) -> FastAPI:
    """装配应用；测试可注入内存 IAM、独立数据库 URL 与 org_id。"""
    settings = Settings.from_env()
    identity: IamPort = iam or build_demo_iam()
    engine = configure_engine(database_url or settings.database_url)

    app = FastAPI(
        title="会员空间平台 · 折扣三档权限判定与审批路由",
        version="1.0.0",
        description="让利档位判定、审批链路由、档位配置读写与会话签发（虚构演示数据）。",
    )
    app.state.iam = identity
    app.state.org_id = org_id or settings.org_id
    app.state.engine = engine
    app.state.session_factory = get_session_factory()
    app.state.sessions = SessionStore()

    async def handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, DomainError)
        return JSONResponse(
            status_code=exc.status,
            content={"code": exc.code, "message": exc.message, "path": request.url.path},
        )

    async def handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, RequestValidationError)
        return JSONResponse(
            status_code=422,
            content={
                "code": "REQUEST_VALIDATION_ERROR",
                "message": "请求参数校验失败",
                "errors": jsonable_encoder(exc.errors()),
                "path": request.url.path,
            },
        )

    app.add_exception_handler(DomainError, handle_domain_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)

    def session_dep() -> Iterator[Session]:
        with app.state.session_factory() as session:
            yield session

    def actor_dep(
        x_session_token: Annotated[str | None, Header(alias="X-Session-Token")] = None,
        x_actor_id: Annotated[str | None, Header(alias="X-Actor-Id")] = None,
    ) -> str:
        """把 token 换成 user_id；token 由服务端签发，客户端无法伪造他人身份。"""
        user_id = app.state.sessions.resolve(x_session_token)
        if x_actor_id is not None and x_actor_id != user_id:
            raise Forbidden(
                "X-Actor-Id 与已认证会话身份不一致，不能以他人身份操作",
                code="ACTOR_MISMATCH",
            )
        return user_id

    @app.post("/api/session", response_model=SessionOut)
    def create_session(payload: SessionIn) -> SessionOut:
        """演示用登录入口：校验用户存在后签发随机不透明 token。"""
        if identity.get_user(payload.user_id) is None:
            raise ActorUnknown(f"用户 {payload.user_id} 在身份模块中不存在")
        token = app.state.sessions.issue(payload.user_id)
        return SessionOut(user_id=payload.user_id, token=token)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/sales/discount-tiers", response_model=TierConfigOut)
    def read_tier_config(
        site_id: Annotated[str, Query(min_length=1, max_length=64)],
        actor_id: Annotated[str, Depends(actor_dep)],
        session: Annotated[Session, Depends(session_dep)],
    ) -> TierConfigOut:
        return get_config(session, identity, app.state.org_id, site_id, actor_id)

    @app.put("/api/sales/discount-tiers", response_model=TierConfigOut)
    def write_tier_config(
        payload: TierConfigIn,
        actor_id: Annotated[str, Depends(actor_dep)],
        session: Annotated[Session, Depends(session_dep)],
    ) -> TierConfigOut:
        values = {
            "rep_max_bps": payload.rep_max_bps,
            "supervisor_max_bps": payload.supervisor_max_bps,
            "site_manager_max_bps": payload.site_manager_max_bps,
        }
        return update_config(
            session,
            identity,
            app.state.org_id,
            payload.site_id,
            values,
            actor_id,
            expected_version=payload.expected_version,
        )

    @app.post("/api/sales/approval-routes", response_model=RouteOut)
    def create_approval_route(
        payload: RouteRequest,
        actor_id: Annotated[str, Depends(actor_dep)],
        session: Annotated[Session, Depends(session_dep)],
    ) -> RouteOut:
        requester_id = payload.requester_id or actor_id
        if requester_id != actor_id:
            raise Forbidden("请求体 requester_id 与会话身份不一致，不能以他人身份提交", code="ACTOR_MISMATCH")
        return resolve_route(
            session,
            identity,
            app.state.org_id,
            site_id=payload.site_id,
            lead_owner_id=payload.lead_owner_id,
            requester_id=requester_id,
            concession_bps=payload.concession_bps,
            below_floor=payload.below_floor,
        )

    return app
