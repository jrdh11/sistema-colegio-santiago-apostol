"""Actualización de fotografías con expedientes y medios ficticios aislados."""

import json
from pathlib import Path
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.core.role_catalog import DIRECTION
from apps.inscripciones.test_http import RegistroHTTPBase, imagen_ficticia

from .models import Estudiante
from .services import actualizar_fotografia


class ActualizacionFotografiaTests(RegistroHTTPBase):
    def setUp(self):
        super().setUp()
        self.registro = self.registrar(fotografia=imagen_ficticia())
        self.estudiante = self.registro.estudiante
        self.ruta = reverse("estudiantes:actualizar_foto", args=[self.estudiante.numero_expediente])
        self.anterior = self.estudiante.fotografia.name
        self.registrador.groups.add(Group.objects.get(name=DIRECTION))

    def archivos(self):
        return sorted(path.relative_to(self.media.name).as_posix()
                      for path in Path(self.media.name).rglob("*") if path.is_file())

    def test_actualizacion_autorizada_conserva_anterior_y_audita(self):
        self.assertContains(self.client.get(reverse("inscripciones:ficha", args=[self.registro.pk])),
                            "Actualizar fotografía")
        self.assertContains(self.client.get(self.ruta), "Tomar foto")
        respuesta = self.client.post(self.ruta, {"fotografia": imagen_ficticia("nueva.png", "PNG")})
        self.assertRedirects(respuesta, reverse("inscripciones:ficha", args=[self.registro.pk]))
        self.estudiante.refresh_from_db()
        self.assertNotEqual(self.estudiante.fotografia.name, self.anterior)
        self.assertEqual(len(self.archivos()), 2)
        self.assertTrue(self.estudiante.fotografia.storage.exists(self.anterior))
        imagen = self.client.get(reverse("estudiantes:foto", args=[self.estudiante.numero_expediente]))
        self.assertEqual(imagen["Content-Type"], "image/png")
        self.assertIn("no-store", imagen["Cache-Control"])
        imagen.close()
        evento = LogEntry.objects.filter(object_id=str(self.estudiante.pk),
                                          change_message__contains="fotografia_estudiante_actualizada").get()
        self.assertEqual(evento.user_id, self.registrador.pk)
        self.assertEqual(json.loads(evento.change_message)["fotografia_anterior"], self.anterior)
        self.assertEqual(json.loads(evento.change_message)["fotografia_nueva"], self.estudiante.fotografia.name)
        self.assertEqual(self.client.get("/media/" + self.estudiante.fotografia.name).status_code, 404)

    def test_archivo_invalido_y_fallo_de_auditoria_preservan_foto_anterior(self):
        previa = self.archivos()
        invalida = SimpleUploadedFile("invalida.jpg", b"no es una imagen", content_type="image/jpeg")
        respuesta = self.client.post(self.ruta, {"fotografia": invalida})
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("fotografia", respuesta.context["form"].errors)
        self.assertEqual(self.archivos(), previa)
        grande = SimpleUploadedFile("excesiva.jpg", b"x" * (5 * 1024 * 1024 + 1),
                                    content_type="image/jpeg")
        respuesta = self.client.post(self.ruta, {"fotografia": grande})
        self.assertContains(respuesta, "La fotografía no puede superar 5 MB.")
        self.assertEqual(self.archivos(), previa)
        with patch("apps.estudiantes.services.LogEntry.objects.create", side_effect=OSError("fallo ficticio")):
            respuesta = self.client.post(self.ruta, {"fotografia": imagen_ficticia("nueva.png", "PNG")})
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "La anterior se conserva")
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.fotografia.name, self.anterior)
        self.assertEqual(self.archivos(), previa)

    def test_sin_permiso_no_puede_ver_ni_cambiar_por_post(self):
        self.client.force_login(self.lector)
        self.assertEqual(self.client.get(self.ruta).status_code, 403)
        self.assertEqual(self.client.post(self.ruta,
            {"fotografia": imagen_ficticia("nueva.png", "PNG")}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("inscripciones:ficha", args=[self.registro.pk])),
                               "Actualizar fotografía")
        with self.assertRaises(PermissionDenied):
            actualizar_fotografia(actor=self.lector, estudiante_id=self.estudiante.pk,
                                  archivo=imagen_ficticia("nueva.png", "PNG"))
        self.assertEqual(Estudiante.objects.get(pk=self.estudiante.pk).fotografia.name, self.anterior)
        self.assertEqual(len(self.archivos()), 1)
