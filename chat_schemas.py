from __future__ import annotations

from fastapi import APIRouter, Depends

from src.application.dto.auth_dto import CreateUserRequestDTO, LoginRequestDTO, RefreshRequestDTO
from src.application.use_cases.auth.login_use_case import LoginUseCase
from src.application.use_cases.auth.token_and_user_use_cases import (
    CreateUserUseCase,
    RefreshTokenUseCase,
)
from src.domain.entities import User
from src.presentation.api.schemas import (
    CreateUserRequestSchema,
    LoginRequestSchema,
    LoginResponseSchema,
    RefreshRequestSchema,
    UserResponseSchema,
)
from src.presentation.api.v1.dependencies.container import (
    get_cache,
    get_password_hasher,
    get_token_service,
)
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.jwt_auth import get_current_user

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/login", response_model=LoginResponseSchema, summary="Log in and receive a JWT pair")
async def login(payload: LoginRequestSchema, repos=Depends(get_repositories)) -> LoginResponseSchema:
    use_case = LoginUseCase(
        user_repo=repos.user_repo,
        tenant_repo=repos.tenant_repo,
        audit_repo=repos.audit_repo,
        password_hasher=get_password_hasher(),
        token_service=get_token_service(),
        cache=get_cache(),
    )
    result = await use_case.execute(LoginRequestDTO(
        email=payload.email, password=payload.password, tenant_slug=payload.tenant_slug,
    ))
    return LoginResponseSchema(**result.__dict__)


@router.post("/refresh", response_model=LoginResponseSchema, summary="Exchange a refresh token for a new access token")
async def refresh(payload: RefreshRequestSchema, repos=Depends(get_repositories)) -> LoginResponseSchema:
    use_case = RefreshTokenUseCase(user_repo=repos.user_repo, token_service=get_token_service())
    result = await use_case.execute(RefreshRequestDTO(refresh_token=payload.refresh_token))
    return LoginResponseSchema(**result.__dict__)


@router.post(
    "/users", response_model=UserResponseSchema, status_code=201,
    summary="Create a new team-member user within the acting user's tenant",
)
async def create_user(
    payload: CreateUserRequestSchema,
    current_user: User = Depends(get_current_user),
    repos=Depends(get_repositories),
) -> UserResponseSchema:
    """
    Creates a user scoped to the acting user's own tenant - RBAC
    (tenant.manage_users), seat-quota enforcement, and cross-tenant
    blocking are all enforced inside CreateUserUseCase itself (see
    tests/unit/application/test_auth_use_cases.py), not re-implemented
    here. Super admins creating platform-level users would need a
    separate admin-only route (see admin_router.py) since this route
    always scopes to current_user.tenant_id.
    """
    use_case = CreateUserUseCase(
        user_repo=repos.user_repo, tenant_repo=repos.tenant_repo,
        audit_repo=repos.audit_repo, password_hasher=get_password_hasher(),
    )
    new_user = await use_case.execute(
        CreateUserRequestDTO(
            acting_user_id=current_user.id.value,
            tenant_id=current_user.tenant_id.value if current_user.tenant_id else None,
            email=payload.email, full_name=payload.full_name,
            password=payload.password, role=payload.role,
        ),
        acting_user=current_user,
    )
    return UserResponseSchema(
        id=new_user.id.value, email=str(new_user.email), full_name=new_user.full_name,
        role=new_user.role, tenant_id=new_user.tenant_id.value if new_user.tenant_id else None,
        is_active=new_user.is_active,
    )


@router.get("/me", response_model=UserResponseSchema, summary="Get the current authenticated user")
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponseSchema:
    return UserResponseSchema(
        id=current_user.id.value, email=str(current_user.email), full_name=current_user.full_name,
        role=current_user.role, tenant_id=current_user.tenant_id.value if current_user.tenant_id else None,
        is_active=current_user.is_active,
    )
