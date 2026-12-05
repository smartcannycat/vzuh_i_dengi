from typing import ClassVar

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies: ClassVar = [("storage", "0003_draftcalculation")]

    operations: ClassVar = [
        migrations.AddField(
            model_name="draftcalculation",
            name="screen_context",
            field=models.JSONField(default=dict),
        ),
        migrations.AddField(
            model_name="draftcalculation",
            name="last_edit",
            field=models.JSONField(null=True),
        ),
    ]
