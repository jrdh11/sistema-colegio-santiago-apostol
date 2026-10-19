"""Búsqueda común por nombre, código personal y expediente, sin escrituras."""

from django.db.models import Q


def filtrar_estudiantes(queryset, query, prefix=""):
    if not query:
        return queryset
    nombres = Q()
    for palabra in query.split():
        nombres &= Q(**{f"{prefix}nombres__icontains": palabra}) | Q(**{f"{prefix}apellidos__icontains": palabra})
    condition = nombres | Q(**{f"{prefix}codigo_personal__icontains": query})
    expediente = query.removeprefix("CSA-").removeprefix("csa-").replace("-", "")
    if expediente and len(expediente) <= 32 and all(char.lower() in "0123456789abcdef" for char in expediente):
        condition |= Q(**{f"{prefix}numero_expediente__icontains": expediente})
    return queryset.filter(condition)
