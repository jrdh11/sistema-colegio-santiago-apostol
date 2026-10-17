"""Los logs de acceso no incluyen búsquedas, expedientes o rutas de fotos privadas."""

import logging
import re


class PrivacidadExpedientesFilter(logging.Filter):
    patron = re.compile(r"/(?:admin/)?(inscripciones|estudiantes|usuarios|cambiar-contrasena|correcciones|pagos|documentacion|configuracion-institucional|core/configuracioninstitucional)(?:[/?][^\s\"']*)?")

    def limpiar(self, valor):
        return self.patron.sub(r"/\1/[privado]", valor) if isinstance(valor, str) else valor

    def filter(self, record):
        record.msg = self.limpiar(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self.limpiar(valor) for valor in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: self.limpiar(valor) for key, valor in record.args.items()}
        return True
