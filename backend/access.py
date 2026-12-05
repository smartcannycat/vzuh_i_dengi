"""Branch authorization for authenticated managers."""

from django.contrib.auth.base_user import AbstractBaseUser

from backend.storage.models import BranchManager


def can_manage_branch(user: AbstractBaseUser, branch_id: str) -> bool:
    return (
        user.is_authenticated
        and BranchManager.objects.filter(user=user, branch_id=branch_id).exists()
    )
