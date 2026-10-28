"""Fixtures documentales exclusivamente para bases de pruebas."""
import uuid
from django.db import connection
from .catalogo_2027 import DOCUMENTOS_INICIALES_2027
from .inicial_2027 import _estructura_academica, _reglas_iniciales
from .services import crear_tipo_documento, configurar_requisito

def sembrar_matriz_inicial(actor):
    from urllib.parse import urlsplit, parse_qs
    name = str(connection.settings_dict["NAME"])
    memory = name == ":memory:" or (name.startswith("file:") and parse_qs(urlsplit(name).query).get("mode") == ["memory"])
    assert connection.vendor == "sqlite" and memory, "Solo SQLite en memoria para esta fixture"
    tipos = {d["codigo"]:crear_tipo_documento(actor=actor,datos=d,token_operacion=uuid.uuid4())[0] for d in DOCUMENTOS_INICIALES_2027}
    ciclo,ofertas,niveles,grados=_estructura_academica()
    for fila in _reglas_iniciales(ciclo,niveles,grados):
        configurar_requisito(actor=actor,datos={**fila["datos"],"tipo_documento":tipos[fila["codigo_tipo"]]},token_operacion=uuid.uuid4())
