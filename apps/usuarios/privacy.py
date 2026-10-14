"""La depuración local tampoco expone credenciales en reportes de excepción."""

from django.views.debug import SafeExceptionReporterFilter


class CredencialesExceptionReporterFilter(SafeExceptionReporterFilter):
    def is_active(self, request):
        return True

    def get_traceback_frame_variables(self, request, tb_frame):
        # Un secreto puede estar en contexto de plantilla o formularios nativos.
        return [(nombre, self.cleansed_substitute) for nombre in tb_frame.f_locals]
