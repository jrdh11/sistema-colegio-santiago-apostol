"""Controles de acceso, manipulación de formularios y fotografías privadas."""

from datetime import timedelta
from io import BytesIO, StringIO
import logging
import uuid
from unittest.mock import patch

from PIL import Image

from django.contrib import admin
from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, RequestFactory, SimpleTestCase
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart
from django.urls import reverse
from django.utils import timezone

from apps.core.modules import DASHBOARD_MODULES
from apps.core.permissions import can_access_module, has_institutional_permission
from apps.estudiantes.models import Encargado, Estudiante, EstudianteEncargado

from .models import Inscripcion
from .test_http import RegistroHTTPBase, imagen_ficticia


class SeguridadPreinscripcionHTTPTests(RegistroHTTPBase):
    def rutas_consulta(self, registro):
        return (
            reverse("inscripciones:listado"),
            reverse("inscripciones:ficha", args=[registro.pk]),
            reverse("estudiantes:foto", args=[registro.estudiante.numero_expediente]),
        )

    def test_anonimo_no_consulta_ni_registra_ni_busca_expedientes(self):
        registro = self.registrar(fotografia=imagen_ficticia())
        self.client.logout()
        rutas = self.rutas_consulta(registro) + (
            reverse("inscripciones:nueva"), reverse("inscripciones:buscar_estudiantes"),
        )
        for ruta in rutas:
            with self.subTest(ruta=ruta):
                response = self.client.get(ruta)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith("/login/?next="))
        response = self.client.post(reverse("inscripciones:nueva"), self.datos())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Inscripcion.objects.count(), 1)

    def test_usuario_sin_permisos_no_consulta_ni_registra(self):
        registro = self.registrar(fotografia=imagen_ficticia())
        self.client.force_login(self.ordinario)
        for ruta in self.rutas_consulta(registro) + (
            reverse("inscripciones:nueva"), reverse("inscripciones:buscar_estudiantes"),
        ):
            with self.subTest(ruta=ruta):
                self.assertEqual(self.client.get(ruta).status_code, 403)
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), self.datos()).status_code, 403)
        self.assertEqual(Inscripcion.objects.count(), 1)

    def test_permiso_de_consulta_no_otorga_escritura(self):
        registro = self.registrar(fotografia=imagen_ficticia())
        self.client.force_login(self.lector)
        for ruta in self.rutas_consulta(registro):
            with self.subTest(ruta=ruta):
                response = self.client.get(ruta)
                self.assertEqual(response.status_code, 200)
                response.close()
        self.assertEqual(self.client.get(reverse("inscripciones:buscar_estudiantes"), {"q": "Elena"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("inscripciones:nueva")).status_code, 403)
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), self.datos()).status_code, 403)
        self.assertEqual(Inscripcion.objects.count(), 1)

    def test_permiso_de_registro_no_otorga_lectura_de_otros_expedientes(self):
        registro = self.registrar(fotografia=imagen_ficticia())
        self.client.force_login(self.escritor)
        self.assertEqual(self.client.get(reverse("inscripciones:nueva")).status_code, 200)
        for ruta in self.rutas_consulta(registro):
            with self.subTest(ruta=ruta):
                self.assertEqual(self.client.get(ruta).status_code, 403)
        self.assertEqual(self.client.get(reverse("inscripciones:buscar_estudiantes"), {"q": "Elena"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("inscripciones:nueva"), {
            "estudiante": registro.estudiante.numero_expediente,
        }).status_code, 403)

    def test_usuario_solo_registrador_guarda_y_recibe_confirmacion_sin_lectura_implicitamente_concedida(self):
        self.client.force_login(self.escritor)
        datos = self.obtener_datos()
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 0)
        self.assertContains(response, 'no está habilitada')
        self.assertEqual(self.client.get(reverse("inscripciones:listado")).status_code, 403)
        self.assertFalse(has_institutional_permission(self.escritor, "usuarios.consultar_inscripciones"))

    def test_no_basta_con_ser_staff_ni_poseer_permisos_genericos_de_modelo(self):
        self.staff.user_permissions.add(*Permission.objects.filter(
            content_type__app_label__in=("estudiantes", "inscripciones"),
        ))
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("inscripciones:listado")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inscripciones:nueva")).status_code, 403)
        self.assertEqual(self.client.post(reverse("inscripciones:nueva"), self.datos()).status_code, 403)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_docente_no_recibe_acceso_por_pertenecer_a_grupo(self):
        self.ordinario.groups.add(Group.objects.get(name="Docente"))
        self.client.force_login(self.ordinario)
        self.assertEqual(self.client.get(reverse("inscripciones:listado")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inscripciones:nueva")).status_code, 403)
        self.ordinario.refresh_from_db()
        self.assertFalse(self.ordinario.is_staff)
        self.assertFalse(self.ordinario.is_superuser)

    def test_usuario_inactivo_no_accede_ni_crea_inscripciones(self):
        self.registrador.is_active = False
        self.registrador.save(update_fields=["is_active"])
        self.client.force_login(self.registrador)
        for ruta in (reverse("inscripciones:listado"), reverse("inscripciones:nueva")):
            with self.subTest(ruta=ruta):
                self.assertIn(self.client.get(ruta).status_code, (302, 403))
        self.assertIn(self.client.post(reverse("inscripciones:nueva"), self.datos()).status_code, (302, 403))
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_csrf_obligatorio_impide_altas_sin_token_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.registrador)
        datos = self.obtener_datos(client=client)
        response = client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_csrf_valido_permite_registro_institucional(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.registrador)
        datos = self.obtener_datos(client=client)
        datos["csrfmiddlewaretoken"] = client.cookies["csrftoken"].value
        response = client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 0)
        self.assertContains(response, 'no está habilitada')

    def test_post_con_campos_administrativos_o_costos_ajenos_se_rechaza_sin_escribir(self):
        datos = self.obtener_datos(
            estado="INSCRITO", registrado_por=self.tecnico.pk, fecha_registro="2000-01-01T00:00",
            ciclo_escolar="99999", costo_inscripcion="0.01", costo_mensualidad="0.01",
            tarifa="99999", moneda="USD", numero_expediente=str(uuid.uuid4()),
        )
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertEqual(Inscripcion.objects.count(), 0)
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Encargado.objects.count(), 0)

    def test_token_registro_ausente_o_inventado_no_crea_expediente(self):
        for token in ("", str(uuid.uuid4()), "no-es-un-uuid"):
            with self.subTest(token=token):
                datos = self.obtener_datos(token_registro=token)
                datos["token_registro"] = token
                response = self.client.post(reverse("inscripciones:nueva"), datos)
                self.assertIn(response.status_code, (200, 400, 403))
                self.assertEqual(Estudiante.objects.count(), 0)
                self.assertEqual(Inscripcion.objects.count(), 0)

    def test_token_de_otra_sesion_no_puede_reutilizarse(self):
        datos = self.obtener_datos()
        other = Client()
        other.force_login(self.registrador)
        response = other.post(reverse("inscripciones:nueva"), datos)
        self.assertIn(response.status_code, (200, 400, 403))
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_token_de_otro_usuario_no_puede_reutilizarse(self):
        datos = self.obtener_datos()
        other = Client()
        other.force_login(self.tecnico)
        response = other.post(reverse("inscripciones:nueva"), datos)
        self.assertIn(response.status_code, (200, 400, 403))
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_no_se_acepta_oferta_desactivada_entre_get_y_post(self):
        datos = self.obtener_datos()
        self.oferta.disponible = False
        self.oferta.save(update_fields=["disponible"])
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_no_se_acepta_oferta_sin_tarifa_vigente_entre_get_y_post(self):
        datos = self.obtener_datos()
        tarifa = self.oferta.tarifa_vigente
        tarifa.activo = False
        tarifa.save(update_fields=["activo"])
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_selectores_de_otra_oferta_no_permiten_combinacion_invalida(self):
        datos = self.obtener_datos(nivel=self.primaria.nivel_id, grado=self.primaria.grado_id)
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(Inscripcion.objects.count(), 0)

    def test_fecha_nacimiento_futura_se_rechaza_en_servidor(self):
        datos = self.obtener_datos(fecha_nacimiento=(timezone.localdate() + timedelta(days=1)).isoformat())
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertIn("fecha_nacimiento", response.context["form"].errors)
        self.assertEqual(Estudiante.objects.count(), 0)

    def test_ficha_no_admite_edicion_mediante_post_put_o_delete(self):
        registro = self.registrar()
        ruta = reverse("inscripciones:ficha", args=[registro.pk])
        before = Inscripcion.objects.values().get(pk=registro.pk)
        for metodo in ("post", "put", "delete"):
            with self.subTest(metodo=metodo):
                response = getattr(self.client, metodo)(ruta, {"estado": "INSCRITO", "observaciones": "Modificación prohibida"})
                self.assertIn(response.status_code, (403, 405))
                self.assertEqual(Inscripcion.objects.values().get(pk=registro.pk), before)

    def test_datos_personales_en_ficha_se_escapan_como_html(self):
        registro = self.registrar(observaciones="<script>alert('prueba')</script>")
        response = self.client.get(reverse("inscripciones:ficha", args=[registro.pk]))
        self.assertNotContains(response, "<script>alert('prueba')</script>")
        self.assertContains(response, "&lt;script&gt;")

    def test_vistas_privadas_no_se_guardan_en_cache(self):
        registro = self.registrar(fotografia=imagen_ficticia())
        for ruta in self.rutas_consulta(registro) + (
            reverse("inscripciones:nueva"), reverse("inscripciones:buscar_estudiantes"),
        ):
            with self.subTest(ruta=ruta):
                response = self.client.get(ruta)
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response.get("Cache-Control", ""))
                response.close()

    def test_superusuario_tecnico_puede_operar_sin_confundirse_con_direccion(self):
        self.client.force_login(self.tecnico)
        self.assertEqual(self.client.get(reverse("inscripciones:listado")).status_code, 200)
        self.assertEqual(self.client.get(reverse("inscripciones:nueva")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.assertFalse(has_institutional_permission(self.tecnico, "usuarios.aprobar_mensualidad_parcial"))
        self.assertFalse(has_institutional_permission(self.tecnico, "usuarios.autorizar_anulacion_pago"))

    def test_solo_inscripciones_esta_habilitado_y_el_dashboard_exige_permiso(self):
        self.assertEqual([module.key for module in DASHBOARD_MODULES if module.enabled], ["inscripciones"])
        modulo = next(module for module in DASHBOARD_MODULES if module.key == "inscripciones")
        self.assertTrue(can_access_module(self.lector, modulo))
        self.assertFalse(can_access_module(self.ordinario, modulo))
        self.assertFalse(can_access_module(self.escritor, modulo))
        response = self.client.get(reverse("core:dashboard"))
        self.assertContains(response, reverse("inscripciones:listado"))
        for module in DASHBOARD_MODULES[1:]:
            self.assertFalse(can_access_module(self.tecnico, module))

    def test_modelos_sensibles_en_admin_son_consulta_tecnica_sin_alta_edicion_ni_baja(self):
        registro = self.registrar()
        request = RequestFactory().get("/admin/")
        request.user = self.tecnico
        for model in (Estudiante, Encargado, EstudianteEncargado, Inscripcion):
            model_admin = admin.site.get_model_admin(model)
            with self.subTest(model=model.__name__):
                self.assertTrue(model_admin.has_view_permission(request, model.objects.first()))
                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request, model.objects.first()))
                self.assertFalse(model_admin.has_delete_permission(request, model.objects.first()))
        self.client.force_login(self.tecnico)
        response = self.client.post(reverse("admin:inscripciones_inscripcion_change", args=[registro.pk]), {"estado": "INSCRITO"})
        self.assertEqual(response.status_code, 403)
        registro.refresh_from_db()
        self.assertEqual(registro.estado, "PREINSCRITO")

    def test_admin_tecnico_consulta_expediente_con_foto_sin_acceder_a_url_publica(self):
        registro = self.registrar(fotografia=imagen_ficticia())
        self.client.force_login(self.tecnico)
        for model, item in ((Estudiante, registro.estudiante), (Inscripcion, registro)):
            prefix = f"admin:{model._meta.app_label}_{model._meta.model_name}"
            with self.subTest(model=model.__name__):
                response = self.client.get(reverse(f"{prefix}_change", args=[item.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, "/media/")

    def test_registro_no_asigna_grupos_ni_privilegios_o_permisos_desde_post(self):
        user_model = type(self.registrador)
        before_users = list(user_model.objects.order_by("pk").values_list())
        before_groups = list(Group.objects.order_by("pk").values_list())
        before_memberships = list(user_model.groups.through.objects.order_by("pk").values_list())
        before_permissions = list(user_model.user_permissions.through.objects.order_by("pk").values_list())
        datos = self.obtener_datos(is_staff="on", is_superuser="on", groups=Group.objects.get(name="Dirección").pk)
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Inscripcion.objects.count(), 0)
        self.assertEqual(list(user_model.objects.order_by("pk").values_list()), before_users)
        self.assertEqual(list(Group.objects.order_by("pk").values_list()), before_groups)
        self.assertEqual(list(user_model.groups.through.objects.order_by("pk").values_list()), before_memberships)
        self.assertEqual(list(user_model.user_permissions.through.objects.order_by("pk").values_list()), before_permissions)

    def test_staff_no_elude_controles_mediante_admin_aun_con_permisos_de_modelos(self):
        registro = self.registrar()
        self.staff.user_permissions.add(*Permission.objects.filter(content_type__app_label__in=("estudiantes", "inscripciones")))
        self.client.force_login(self.staff)
        for model in (Estudiante, Encargado, EstudianteEncargado, Inscripcion):
            prefix = f"admin:{model._meta.app_label}_{model._meta.model_name}"
            with self.subTest(model=model.__name__):
                self.assertEqual(self.client.get(reverse(f"{prefix}_changelist")).status_code, 403)
                self.assertEqual(self.client.get(reverse(f"{prefix}_add")).status_code, 403)
                self.assertEqual(self.client.post(reverse(f"{prefix}_change", args=[model.objects.first().pk]), {"estado": "INSCRITO"}).status_code, 403)
        registro.refresh_from_db()
        self.assertEqual(registro.estado, "PREINSCRITO")


class FotografiasPrivadasHTTPTests(RegistroHTTPBase):
    def multipart_al_limite(self, longitud_total):
        """Cuerpo HTTP real: foto de 5 MiB y un campo ignorado por el formulario."""
        imagen = imagen_ficticia()
        bytes_imagen = imagen.read()
        foto = SimpleUploadedFile(
            "ficticia-al-limite.jpg", bytes_imagen + b"x" * (5 * 1024 * 1024 - len(bytes_imagen)),
            content_type="image/jpeg",
        )
        datos = self.obtener_datos()
        datos["relleno_pruebas"] = ""
        datos["fotografia"] = foto
        base = encode_multipart(BOUNDARY, datos)
        foto.seek(0)
        datos["relleno_pruebas"] = "x" * (longitud_total - len(base))
        body = encode_multipart(BOUNDARY, datos)
        self.assertEqual(len(body), longitud_total)
        return body

    def test_post_multipart_real_de_siete_mib_con_foto_de_cinco_mib_es_aceptado(self):
        body = self.multipart_al_limite(7 * 1024 * 1024)
        response = self.client.generic(
            "POST", reverse("inscripciones:nueva"), data=body, content_type=MULTIPART_CONTENT,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(response.wsgi_request.META["CONTENT_LENGTH"]), len(body))
        self.assertEqual(Inscripcion.objects.count(), 0)
        self.assertEqual(Estudiante.objects.count(), 0)
        # La carga válida se procesa, pero no crea matrícula sin pago.
        foto = response.context['form'].cleaned_data['fotografia']
        bytes_guardados = foto.read()
        self.assertLess(len(bytes_guardados), 5 * 1024 * 1024)
        Image.open(BytesIO(bytes_guardados)).verify()

    def test_post_multipart_real_mayor_a_siete_mib_se_rechaza_antes_del_servicio(self):
        body = self.multipart_al_limite(7 * 1024 * 1024 + 1)
        with patch("apps.inscripciones.views.registrar_inscripcion_con_pago") as registrar:
            response = self.client.generic(
                "POST", reverse("inscripciones:nueva"), data=body, content_type=MULTIPART_CONTENT,
            )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "La solicitud supera el límite permitido", status_code=400)
        registrar.assert_not_called()
        for model in (Estudiante, Encargado, EstudianteEncargado, Inscripcion):
            self.assertEqual(model.objects.count(), 0)
        self.assertEqual(self.archivos_media(), [])

    def test_dos_fotografias_en_un_post_se_rechazan_sin_crear_expediente(self):
        datos = self.obtener_datos()
        datos["fotografia"] = [imagen_ficticia("primera-ficticia.jpg"), imagen_ficticia("segunda-ficticia.jpg")]
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Selecciona únicamente una fotografía para este registro.")
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(Inscripcion.objects.count(), 0)
        self.assertEqual(self.archivos_media(), [])

    def test_archivo_cargado_en_campo_no_autorizado_no_se_ignora_ni_guarda(self):
        datos = self.obtener_datos()
        datos["documento_no_autorizado"] = imagen_ficticia()
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Selecciona únicamente una fotografía para este registro.")
        for model in (Estudiante, Encargado, EstudianteEncargado, Inscripcion):
            self.assertEqual(model.objects.count(), 0)
        self.assertEqual(self.archivos_media(), [])

    def test_jpeg_y_png_reales_se_guardan_con_nombre_generado_por_servidor(self):
        for formato, extension in (("JPEG", "jpg"), ("PNG", "png")):
            with self.subTest(formato=formato):
                registro = self.registrar(
                    nombres=f"Fotografía ficticia {formato}",
                    fotografia=imagen_ficticia(f"nombre-original-privado.{extension}", formato),
                )
                foto = registro.estudiante.fotografia
                self.assertNotIn("nombre-original-privado", foto.name)
                self.assertNotIn("..", foto.name)
                with foto.open("rb") as handle:
                    image = Image.open(handle)
                    image.verify()
                self.assertEqual(image.format, formato)

    def test_archivo_ejecutable_disfrazado_no_se_acepta_por_mime_o_extension(self):
        archivo = SimpleUploadedFile("fotografia.jpg", b"MZ<?php ejecutar_ficticio(); ?>", content_type="image/jpeg")
        datos = self.obtener_datos(fotografia=archivo)
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertIn("fotografia", response.context["form"].errors)
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(self.archivos_media(), [])

    def test_gif_y_svg_no_se_aceptan_como_fotografias(self):
        gif = BytesIO()
        Image.new("RGB", (20, 20)).save(gif, "GIF")
        for nombre, contenido, mime in (
            ("ficticia.gif", gif.getvalue(), "image/gif"),
            ("ficticia.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>prueba()</script></svg>', "image/svg+xml"),
        ):
            with self.subTest(nombre=nombre):
                response = self.client.post(reverse("inscripciones:nueva"), self.obtener_datos(
                    fotografia=SimpleUploadedFile(nombre, contenido, content_type=mime),
                ))
                self.assertEqual(response.status_code, 200)
                self.assertIn("fotografia", response.context["form"].errors)
                self.assertEqual(Estudiante.objects.count(), 0)
                self.assertEqual(self.archivos_media(), [])

    def test_imagen_mayor_a_cinco_mib_se_rechaza(self):
        imagen = imagen_ficticia()
        contenido = imagen.read() + b"x" * (5 * 1024 * 1024)
        datos = self.obtener_datos()
        datos["fotografia"] = SimpleUploadedFile("excesiva.jpg", contenido, content_type="image/jpeg")
        with patch("apps.inscripciones.forms.preparar_fotografia") as preparar:
            response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "La fotografía no puede superar 5 MB.")
        preparar.assert_not_called()
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(self.archivos_media(), [])

    def test_dimensiones_excesivas_se_rechazan_aunque_archivo_sea_pequeno(self):
        stream = BytesIO()
        Image.new("RGB", (6001, 1), color="white").save(stream, "PNG")
        response = self.client.post(reverse("inscripciones:nueva"), self.obtener_datos(
            fotografia=SimpleUploadedFile("demasiado-ancha.png", stream.getvalue(), content_type="image/png"),
        ))
        self.assertEqual(response.status_code, 200)
        self.assertIn("fotografia", response.context["form"].errors)
        self.assertEqual(self.archivos_media(), [])

    def test_recodificacion_elimina_payload_anadido_al_final_de_imagen(self):
        original = imagen_ficticia()
        marcador = b"<?php payload_ficticio_que_no_debe_persistir(); ?>"
        registro = self.registrar(fotografia=SimpleUploadedFile(
            "ficticia.jpg", original.read() + marcador, content_type="image/jpeg",
        ))
        with registro.estudiante.fotografia.open("rb") as foto:
            contenido = foto.read()
        self.assertNotIn(marcador, contenido)
        Image.open(BytesIO(contenido)).verify()

    def test_fotografia_se_sirve_por_ruta_privada_y_no_por_media_publico(self):
        registro = self.registrar(fotografia=imagen_ficticia())
        ruta = reverse("estudiantes:foto", args=[registro.estudiante.numero_expediente])
        response = self.client.get(ruta)
        self.assertEqual(response.status_code, 200)
        self.assertIn(response["Content-Type"], ("image/jpeg", "image/png"))
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", response["Cache-Control"])
        response.close()
        ficha = self.client.get(reverse("inscripciones:ficha", args=[registro.pk]))
        self.assertContains(ficha, ruta)
        self.assertNotContains(ficha, "/media/")
        self.assertEqual(self.client.get("/media/" + registro.estudiante.fotografia.name).status_code, 404)

    def test_foto_inexistente_y_expediente_sin_foto_devuelven_404(self):
        registro = self.registrar()
        for numero in (registro.estudiante.numero_expediente, uuid.uuid4()):
            with self.subTest(numero=numero):
                self.assertEqual(self.client.get(reverse("estudiantes:foto", args=[numero])).status_code, 404)

    def test_formulario_invalido_con_fotografia_no_deja_archivo_huerfano(self):
        datos = self.obtener_datos(fotografia=imagen_ficticia(), encargado_telefono="123")
        response = self.client.post(reverse("inscripciones:nueva"), datos)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Estudiante.objects.count(), 0)
        self.assertEqual(self.archivos_media(), [])

class PrivacidadLogsTests(SimpleTestCase):
    def test_loggers_configurados_reales_ocultan_busquedas_y_identificadores(self):
        linea = "GET /inscripciones/?q=NombreFicticio&codigo=CODIGO-PRIVADO-PRUEBA HTTP/1.1"
        server = logging.getLogger("django.server")
        self.assertTrue(server.handlers)
        salida = StringIO()
        with patch.object(server.handlers[0], "stream", salida):
            server.info('"%s" %s %s', linea, 200, 1500)
        self.assertIn("[privado]", salida.getvalue())
        self.assertNotIn("NombreFicticio", salida.getvalue())
        self.assertNotIn("CODIGO-PRIVADO-PRUEBA", salida.getvalue())

        request_logger = logging.getLogger("django.request")
        captura = StringIO()
        handler = logging.StreamHandler(captura)
        request_logger.addHandler(handler)
        try:
            with patch.object(request_logger, "propagate", False):
                request_logger.warning(
                    "Not Found: %s", "/estudiantes/12345678-1234-5678-1234-567812345678/foto/?q=NombreFicticio",
                )
        finally:
            request_logger.removeHandler(handler)
            handler.close()
        self.assertIn("[privado]", captura.getvalue())
        self.assertNotIn("NombreFicticio", captura.getvalue())
        self.assertNotIn("12345678-1234-5678-1234-567812345678", captura.getvalue())

    def test_linea_de_acceso_no_incluye_busqueda_nombre_codigo_o_expediente(self):
        from apps.estudiantes.logging import PrivacidadExpedientesFilter

        for ruta in (
            "/inscripciones/?q=NombreFicticio&codigo=CODIGO-PRIVADO-PRUEBA",
            "/estudiantes/12345678-1234-5678-1234-567812345678/foto/",
            "/admin/estudiantes/estudiante/?q=NombreFicticio",
        ):
            with self.subTest(ruta=ruta):
                record = logging.LogRecord(
                    "django.server", logging.INFO, __file__, 1, '"%s" %s %s',
                    (f"GET {ruta} HTTP/1.1", 200, 1500), None,
                )
                self.assertTrue(PrivacidadExpedientesFilter().filter(record))
                result = record.getMessage()
                self.assertNotIn("NombreFicticio", result)
                self.assertNotIn("CODIGO-PRIVADO-PRUEBA", result)
                self.assertNotIn("12345678-1234-5678-1234-567812345678", result)
                self.assertIn("[privado]", result)

    def test_filtro_protege_mensaje_directo_y_argumentos_con_nombre(self):
        from apps.estudiantes.logging import PrivacidadExpedientesFilter

        direct = logging.LogRecord(
            "django.request", logging.WARNING, __file__, 1,
            "Not Found: /inscripciones/123/?q=NombreFicticio", (), None,
        )
        named = logging.LogRecord(
            "django.request", logging.WARNING, __file__, 1, "Petición %(ruta)s",
            ({"ruta": "/inscripciones/?q=NombreFicticio"},), None,
        )
        for record in (direct, named):
            PrivacidadExpedientesFilter().filter(record)
            self.assertNotIn("NombreFicticio", record.getMessage())
            self.assertIn("[privado]", record.getMessage())

    def test_filtro_conserva_operacion_http_y_logs_sin_datos_del_modulo(self):
        from apps.estudiantes.logging import PrivacidadExpedientesFilter

        record = logging.LogRecord(
            "django.server", logging.INFO, __file__, 1,
            '"%s" %s %s', ("GET /login/ HTTP/1.1", 200, 1500), None,
        )
        PrivacidadExpedientesFilter().filter(record)
        self.assertEqual(record.getMessage(), '"GET /login/ HTTP/1.1" 200 1500')
