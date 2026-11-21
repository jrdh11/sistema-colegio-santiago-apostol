from django.contrib.auth.views import LogoutView
from django.urls import path

from .views import CambioPasswordObligatorioView, CambioPasswordPersonalView, InicioSesionView, actividad_sesion
from .familia_access import cambiar_contexto, detalle_familiar
from .familia_admin import confirmar_nombre, vincular_docente, restablecer_familiar

app_name = "usuarios"

urlpatterns = [
    path("login/", InicioSesionView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("actividad/", actividad_sesion, name="actividad"),
    path("cambiar-contrasena/", CambioPasswordObligatorioView.as_view(), name="cambiar_password"),
    path("mi-contrasena/", CambioPasswordPersonalView.as_view(), name="mi_password"),
    path("contexto/", cambiar_contexto, name="cambiar_contexto"),
    path("mi-expediente/<uuid:expediente>/", detalle_familiar, name="detalle_familiar"),
    path("encargados/<int:encargado_id>/confirmar-nombre/", confirmar_nombre, name="confirmar_nombre"),
    path("encargados/<int:encargado_id>/vincular-docente/", vincular_docente, name="vincular_docente"),
    path("cuentas/<int:usuario_id>/restablecer/", restablecer_familiar, name="restablecer_familiar"),
]
