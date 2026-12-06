from typing import ClassVar

from django.db import migrations


class Migration(migrations.Migration):
    dependencies: ClassVar = [
        ("storage", "0004_account_roles"),
        ("storage", "0005_reconciliation_facts"),
    ]
    operations: ClassVar = []
