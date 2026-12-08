"""HTTP 层：档位配置读写接口与审批路由判定接口。

认证以 X-Actor-Id 请求头承载身份（生产由网关校验 token 后注入该头）。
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
from .errors import ActorMissing, DomainError, Forbidden
from .iam import IamPort
from .schemas import RouteOut, RouteRequest, TierConfigIn, TierConfigOut
from .service import get_config, require_actor, resolve_route, update_config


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
        description="让利档位判定、审批链路由与档位配置读写（虚构演示数据）。",
    )
    app.state.iam = identity
    app.state.org_id = org_id or settings.org_id
    app.state.engine = engine
    app.state.session_factory = get_session_factory()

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
        x_actor_id: Annotated[str | None, Header(alias="X-Actor-Id")] = None,
    ) -> str:
        if not x_actor_id:
            raise ActorMissing("缺少 X-Actor-Id 请求头")
        return x_actor_id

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
        return update_config(session, identity, app.state.org_id, payload.site_id, values, actor_id)

    @app.post("/api/sales/approval-routes", response_model=RouteOut)
    def create_approval_route(
        payload: RouteRequest,
        actor_id: Annotated[str, Depends(actor_dep)],
        session: Annotated[Session, Depends(session_dep)],
    ) -> RouteOut:
        require_actor(identity, actor_id)
        requester_id = payload.requester_id or actor_id
        if requester_id != actor_id:
            raise Forbidden("X-Actor-Id 与 requester_id 不一致，不能以他人身份提交", code="ACTOR_MISMATCH")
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
