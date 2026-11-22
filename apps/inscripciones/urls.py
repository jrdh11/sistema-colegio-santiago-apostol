from django.urls import path

from apps.academico.calendario import configurar as configurar_calendario
from . import views
from . import reportes_views
from . import traslados
from .documentacion_previa import previa
from . import retiros
from apps.estudiantes import sire
from . import familias
from apps.academico.tarifas import configurar as configurar_tarifas
from apps.academico.horarios import configurar as configurar_horarios
from . import convenios

app_name = "inscripciones"

urlpatterns = [
    path("horarios/2027/", configurar_horarios, name="horarios"),
    path("convenios/<uuid:identificador>/pdf/", convenios.convenio_pdf, name="convenio_pdf"),
    path("<int:pk>/convenio/cui/", convenios.completar_cui, name="convenio_cui"),
    path("<int:pk>/convenio/", convenios.convenio, name="convenio"),
    path("<int:pk>/familia/", familias.asignar_estudiante, name="asignar_familia"),
    path("familias/<uuid:identificador>/encargados/", familias.vincular_encargado, name="vincular_familia"),
    path("sire/importar/", sire.importar, name="importar_sire"),
    path("sire/revisar/<int:registro_id>/", sire.revisar_registro, name="revisar_sire"),
    path("sire/buscar/", sire.buscar_precarga, name="buscar_sire"),
    path("tarifas/2027/", configurar_tarifas, name="tarifas_2027"),
    path("<int:pk>/retirar/", retiros.registrar, name="retirar"),
    path('documentacion/previa/', previa, name='documentacion_previa'),
    path('traslados/verificar/', traslados.verificar, name='verificar_traslado'),
    path("calendario/<int:pk>/", configurar_calendario, name="calendario"),
    path("", views.listado, name="listado"),
    path("reportes/", reportes_views.reporte, name="reportes"),
    path("reportes/excel/", reportes_views.reporte, {"formato": "excel"}, name="reportes_excel"),
    path("reportes/imprimir/", reportes_views.reporte, {"formato": "imprimir"}, name="reportes_imprimir"),
    path("reportes/encargados/", reportes_views.reporte_encargados, name="reportes_encargados"),
    path("reportes/encargados/excel/", reportes_views.reporte_encargados, {"formato": "excel"}, name="reportes_encargados_excel"),
    path("encargados/buscar/", views.buscar_encargados, name="buscar_encargados"),
    path("nueva/", views.nueva, name="nueva"),
    path("expedientes/buscar/", views.buscar_estudiantes, name="buscar_estudiantes"),
    path("<int:pk>/", views.ficha, name="ficha"),
]
