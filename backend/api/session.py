"""Same-origin session bootstrap for the manager client."""

from django.contrib.auth import authenticate, login, logout
from django.http import HttpRequest
from django.middleware.csrf import get_token
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import django_auth
from ninja.utils import check_csrf
from pydantic import Field, SecretStr

from backend.access import ADMINISTRATOR, MANAGER, Role, account_role
from backend.catalog.models import Branch
from backend.storage.models import BranchManager

router = Router(tags=["Session"])


class Credentials(Schema):
    username: str
    password: SecretStr


class BranchInfo(Schema):
    branch_id: str
    name: str
    timezone: str


class SessionInfo(Schema):
    username: str | None
    role: Role | None
    branches: list[BranchInfo]
    analytics_branches: list[BranchInfo] = Field(default_factory=list)


@router.get("/session", response=SessionInfo)
def session(request: HttpRequest) -> SessionInfo:
    get_token(request)
    if not request.user.is_authenticated or not request.user.is_active:
        return SessionInfo(username=None, role=None, branches=[])
    role = account_role(request.user)
    branches = Branch.objects.filter(is_active=True)
    if role == MANAGER:
        codes = BranchManager.objects.filter(user=request.user).values("branch_id")
        branches = branches.filter(code__in=codes)
    elif role != ADMINISTRATOR:
        branches = branches.none()
    available = [
        BranchInfo(branch_id=b.code, name=b.name, timezone=b.timezone) for b in branches
    ]
    return SessionInfo(
        username=request.user.get_username(),
        role=role,
        branches=available if role == MANAGER else [],
        analytics_branches=available if role == ADMINISTRATOR else [],
    )


@router.post("/session/login", response=SessionInfo)
def sign_in(request: HttpRequest, body: Credentials) -> SessionInfo:
    # Login also needs CSRF protection before a session exists.
    if check_csrf(request):
        raise HttpError(403, "CSRF check Failed")
    user = authenticate(
        request, username=body.username, password=body.password.get_secret_value()
    )
    if user is None:
        raise HttpError(401, "Invalid credentials")
    login(request, user)
    return session(request)


@router.post("/session/logout", auth=django_auth, response=SessionInfo)
def sign_out(request: HttpRequest) -> SessionInfo:
    logout(request)
    return session(request)
