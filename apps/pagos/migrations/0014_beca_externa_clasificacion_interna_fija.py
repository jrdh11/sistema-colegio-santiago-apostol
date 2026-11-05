from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("pagos", "0013_mensualidad_suspension_retiro"),
    ]

    operations = [
        migrations.AlterField(
            model_name="becaestudiante",
            name="tipo",
            field=models.CharField(choices=[("INTERNA", "Interna: descuento institucional"),
                ("EXTERNA", "Beca externa")], max_length=7),
        ),
        migrations.AlterField(
            model_name="becaestudiante",
            name="estado",
            field=models.CharField(choices=[("REGISTRADA", "Beca externa registrada"),
                ("SOLICITADA", "Solicitada"), ("APROBADA", "Aprobada"),
                ("RECHAZADA", "Rechazada"), ("FINALIZADA", "Finalizada")],
                default="SOLICITADA", max_length=10),
        ),
        migrations.RemoveConstraint(model_name="becaestudiante", name="beca_cobertura_valida"),
        migrations.AddConstraint(
            model_name="becaestudiante",
            constraint=models.CheckConstraint(condition=(
                Q(porcentaje__isnull=False, porcentaje__gt=0, porcentaje__lte=100, monto_fijo__isnull=True)
                | Q(porcentaje__isnull=True, monto_fijo__isnull=False, monto_fijo__gt=0)
                | Q(tipo="EXTERNA", porcentaje__isnull=True, monto_fijo__isnull=True)
            ), name="beca_cobertura_valida"),
        ),
    ]
