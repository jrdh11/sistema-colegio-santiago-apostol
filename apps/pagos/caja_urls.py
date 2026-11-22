"""Caja General: consultas privadas, arqueos y cierre autorizado."""

from django.urls import path

from . import caja_views as views


urlpatterns = [
    path("caja/", views.estado, name="caja_estado"),
    path("caja/abrir/", views.abrir, name="caja_abrir"),
    path("caja/fondo-excepcional/", views.fondo_excepcional, name="caja_fondo_excepcional"),
    path("caja/movimientos/", views.movimientos, name="caja_movimientos"),
    path("caja/reportes/", views.reporte_intervalo, name="caja_reporte_intervalo"),
    path("caja/jornada/<int:pk>/arqueo/", views.arqueo, name="caja_arqueo"),
    path("caja/jornada/<int:pk>/corte/", views.corte, name="caja_corte"),
    path("caja/jornada/<int:pk>/corte/<uuid:identificador>/imprimir/", views.imprimir_corte, name="caja_imprimir_corte"),
    path("caja/jornada/<int:pk>/cierre/imprimir/", views.imprimir_cierre, name="caja_imprimir_cierre"),
    path("caja/jornada/<int:pk>/retiro/", views.retiro, name="caja_retiro"),
    path("caja/jornada/<int:pk>/revision/", views.revision, name="caja_revision"),
    path("caja/jornada/<int:pk>/cerrar/", views.cerrar, name="caja_cerrar"),
    path("caja/jornada/<int:pk>/resolver/", views.resolver_cierre, name="caja_resolver_cierre"),
    path("caja/jornada/<int:pk>/cancelar-cierre/", views.cancelar_cierre, name="caja_cancelar_cierre"),
    path("caja/deposito/<uuid:identificador>/evidencia/", views.deposito, name="caja_deposito_evidencia"),
    path("caja/depositos/historial/", views.historial_depositos, name="caja_historial_depositos"),
    path("caja/jornada/<int:pk>/reporte/", views.reporte, name="caja_reporte"),
]
