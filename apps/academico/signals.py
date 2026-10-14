"""Impide retirar relaciones utilizadas; nunca crea registros de catálogo."""

from django.core.exceptions import ValidationError
from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from .models import NivelEducativo, OfertaAcademica


@receiver(
    m2m_changed, sender=NivelEducativo.jornadas_permitidas.through,
    dispatch_uid="academico.proteger_jornadas_en_uso",
)
def proteger_jornadas_en_uso(sender, instance, action, reverse, pk_set, using, **kwargs):
    """Protege remove/clear/set, incluso desde Jornada.niveles y ofertas de baja."""
    if action not in {"pre_remove", "pre_clear"}:
        return
    if reverse:
        filtros = {"jornada_id": instance.pk}
        if action == "pre_remove":
            filtros["nivel_id__in"] = pk_set
    else:
        filtros = {"nivel_id": instance.pk}
        if action == "pre_remove":
            filtros["jornada_id__in"] = pk_set
    if OfertaAcademica.objects.using(using).filter(**filtros).exists():
        raise ValidationError("No se puede retirar una jornada utilizada por ofertas existentes.")
