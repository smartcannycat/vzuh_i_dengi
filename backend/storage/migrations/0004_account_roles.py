from itertools import batched
from typing import ClassVar

from django.db import migrations


def backfill_account_roles(apps, schema_editor) -> None:
    db = schema_editor.connection.alias
    groups = apps.get_model("auth", "Group").objects.using(db)
    groups.get_or_create(name="administrator")
    managers, _ = groups.get_or_create(name="manager")
    branch_managers = apps.get_model("storage", "BranchManager")
    user = branch_managers._meta.get_field("user").remote_field.model
    membership = user._meta.get_field("groups").remote_field.through
    assigned = (
        branch_managers.objects.using(db)
        .order_by()
        .values_list("user_id", flat=True)
        .distinct()
    )
    for user_ids in batched(assigned.iterator(), 1000, strict=False):
        membership.objects.using(db).bulk_create(
            [membership(user_id=user_id, group_id=managers.pk) for user_id in user_ids],
            ignore_conflicts=True,
        )


class Migration(migrations.Migration):
    dependencies: ClassVar = [("storage", "0003_draftcalculation")]
    operations: ClassVar = [
        migrations.RunPython(backfill_account_roles, migrations.RunPython.noop),
    ]
