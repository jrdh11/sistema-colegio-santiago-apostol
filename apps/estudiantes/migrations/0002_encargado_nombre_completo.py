from django.db import migrations, models
from django.db.models import F, Value
from django.db.models.functions import Concat


def conservar_nombre(apps, schema_editor):
    # Exactamente la representación anterior: no dividir ni normalizar el texto.
    apps.get_model("estudiantes", "Encargado").objects.using(
        schema_editor.connection.alias
    ).update(nombre_completo=Concat(F("nombres"), Value(" "), F("apellidos")))


class Migration(migrations.Migration):
    dependencies = [("estudiantes", "0001_initial")]
    operations = [
        migrations.AddField(
            model_name="encargado", name="nombre_completo",
            field=models.CharField(blank=True, default="", max_length=241),
        ),
        migrations.AlterField(
            model_name="encargado", name="nombres",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AlterField(
            model_name="encargado", name="apellidos",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.RunPython(conservar_nombre),
    ]
