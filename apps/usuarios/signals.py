"""Inicio del plazo de actividad para todas las rutas de autenticación."""

import time

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .middleware import ULTIMA_ACTIVIDAD


@receiver(user_logged_in)
def iniciar_plazo_actividad(sender, request, user, **kwargs):
    request.session[ULTIMA_ACTIVIDAD] = time.time()
