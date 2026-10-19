"""Control intermedio y transferencia de la misma Caja General."""

from django.urls import path

from . import custodia_views as views


urlpatterns = [
    path("caja/jornada/<int:pk>/custodia/inicializar/", views.inicializar, name="caja_custodia_inicializar"),
    path("caja/jornada/<int:pk>/control/", views.iniciar, {"tipo": "CONTROL"}, name="caja_control_iniciar"),
    path("caja/jornada/<int:pk>/entrega/", views.iniciar, {"tipo": "ENTREGA"}, name="caja_entrega_iniciar"),
    path("caja/operacion/<uuid:identificador>/", views.detalle, name="caja_operacion"),
    path("caja/operacion/<uuid:identificador>/conteo/", views.contar, name="caja_operacion_contar"),
    path("caja/operacion/<uuid:identificador>/recibir/", views.recibir, name="caja_operacion_recibir"),
    path("caja/operacion/<uuid:identificador>/conciliar/", views.conciliar, name="caja_operacion_conciliar"),
    path("caja/operacion/<uuid:identificador>/cancelar/", views.cancelar, name="caja_operacion_cancelar"),
    path("caja/operacion/<uuid:identificador>/reporte/", views.reporte, name="caja_operacion_reporte"),
]
