"""Administrator-only endpoints for manager accounts and branch assignments."""

from collections.abc import Iterable
from typing import Annotated

from django.contrib.auth.models import AbstractUser
from django.http import HttpRequest
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import SessionAuth
from pydantic import ConfigDict, Field, SecretStr

from backend.access import ADMINISTRATOR, account_role
from backend.api.session import BranchInfo
from backend.catalog.models import Branch
from backend.service.accounts import (
    AccountError,
    ManagerNotFound,
    UsernameTaken,
    assign_manager_branches,
    create_manager,
    manager_accounts,
)


class AdministratorAuth(SessionAuth):
    def authenticate(
        self, request: HttpRequest, key: str | None
    ) -> AbstractUser | None:
        user = super().authenticate(request, key)
        if user is not None and (
            not user.is_active or account_role(user) != ADMINISTRATOR
        ):
            raise HttpError(403, "Administrator role required.")
        return user


router = Router(auth=AdministratorAuth(), tags=["Administration"])


class CreateManagerRequest(Schema):
    model_config = ConfigDict(extra="forbid")
    username: str
    password: SecretStr
    branch_ids: Annotated[list[str], Field(min_length=1)]


class AssignBranchesRequest(Schema):
    model_config = ConfigDict(extra="forbid")
    branch_ids: list[str]


class ManagerAccount(Schema):
    manager_id: int
    username: str
    branch_ids: list[str]


def _present_manager(user: AbstractUser, branch_ids: Iterable[str]) -> ManagerAccount:
    return ManagerAccount(
        manager_id=user.pk,
        username=user.get_username(),
        branch_ids=sorted(set(branch_ids)),
    )


@router.get("/branches", response=list[BranchInfo])
def list_branches(request: HttpRequest) -> list[BranchInfo]:
    return [
        BranchInfo(branch_id=branch.code, name=branch.name, timezone=branch.timezone)
        for branch in Branch.objects.filter(is_active=True)
    ]


@router.get("/managers", response=list[ManagerAccount])
def list_managers(request: HttpRequest) -> list[ManagerAccount]:
    return [
        _present_manager(
            user, (edge.branch_id for edge in user.branchmanager_set.all())
        )
        for user in manager_accounts().prefetch_related("branchmanager_set")
    ]


@router.post("/managers", response={201: ManagerAccount})
def issue_manager(
    request: HttpRequest, body: CreateManagerRequest
) -> tuple[int, ManagerAccount]:
    try:
        user = create_manager(
            body.username, body.password.get_secret_value(), body.branch_ids
        )
    except UsernameTaken as exc:
        raise HttpError(409, str(exc)) from exc
    except AccountError as exc:
        raise HttpError(422, str(exc)) from exc
    return 201, _present_manager(user, body.branch_ids)


@router.put("/managers/{manager_id}/branches", response=ManagerAccount)
def set_manager_branches(
    request: HttpRequest, manager_id: int, body: AssignBranchesRequest
) -> ManagerAccount:
    try:
        manager = assign_manager_branches(manager_id, body.branch_ids)
    except ManagerNotFound as exc:
        raise HttpError(404, str(exc)) from exc
    except AccountError as exc:
        raise HttpError(422, str(exc)) from exc
    return _present_manager(manager, body.branch_ids)
