"""Redacción conservadora de incidencias en el registro de producción."""

import logging


class PrivacidadProduccionFilter(logging.Filter):
    def filter(self, record):
        status = getattr(record, "status_code", None)
        record.msg = f"Incidente HTTP {status}" if isinstance(status, int) else "Incidente de aplicación"
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True
