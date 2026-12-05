# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_alertas.py
# -----------------------------------------------------------------------------
# PRUEBAS de las alertas de conversación (docs/alertas_conversacion.md):
# - Clasificación de quejas (engine/quejas.py): 8+ variantes por tipo, con
#   errores de tipeo, frases que NO son queja y señales de comportamiento.
# - Salida del modelo: intención "reclamo" y tipo_queja (válido o no).
# - Generación idempotente de alertas, subida de nivel e historial.
# - Reclamo en el chat: flujo 6C (contacto sin cotización), alerta alta y
#   aviso por correo; frustración y pedido de persona por el chat.
# - Abandono sin solicitud calculado al leer, con punto de pérdida.
# - Panel: filtros, orden, contadores, detalle, gestión y permisos.
# - A1 (opción escrita = clic), A2 (abandono al leer), A3 (cierre de ventana).
# Correr: python manage.py test apps.chatbot.test_alertas
# Si cambias a propósito un texto o una frase que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
import json
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.admin_panel.roles import ADMIN_GROUP, ASESOR_GROUP, EXPERTO_GROUP, PERMISOS, ADMIN_Y_ASESOR
from apps.chatbot import alertas
from apps.chatbot.engine import capa_intencion, contacto_persona, quejas
from apps.chatbot.engine import entendimiento_modelo as em
from apps.chatbot.models import AlertaConversacion, ChatMessage, ChatSession, EventoAlerta
from apps.portal.models import ProjectInquiry

URL_MENSAJE = '/chatbot/api/mensaje/'
SIN_NUBE = dict(LLM_PROVEEDOR='ninguno', ENTENDIMIENTO_CON_MODELO=False, INTENCION_CON_MODELO=False,
                NOTIFICACIONES_ADMIN_EMAIL='equipo@p8.test',
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')

# 8+ variantes por tipo, con errores de tipeo, abreviaturas y letras repetidas.
VARIANTES = {
    quejas.NO_ENTIENDE: [
        "no me entiendes nada", "no me entiendee", "uds no me entiden", "no entiendes lo que te digo",
        "no me estas entendiendo", "respondes otra cosa", "eso no tiene sentido", "nada que ver con lo que pregunte",
        "no me contestas lo que te pregunto", "no es lo que pedi", "no lees lo que escribo",
    ],
    quejas.REPITE: [
        "ya te lo dije", "ya te dije q es en popayan", "ya lo dijee", "otra vez lo mismo", "repites y repites",
        "me vuelves a preguntar lo mismo", "cuantas veces te tengo que decir", "pareces disco rayado",
        "ya te habia dicho eso", "siempre lo mismo con este chat",
    ],
    quejas.OPCIONES: [
        "tantas opciones q pereza", "demasiadas opcionees", "ninguna de esas me sirve", "no quiero menus",
        "me hace dar bueltas", "estoy dando vueltas", "otra vez el menu", "puros botones", "no encuentro la opcion",
        "no aparece la opcion que necesito",
    ],
    quejas.DATOS_O_TEXTOS: [
        "para q quieren mis datos", "para que necesitan mis datos", "muchos datos", "texto muy laaargo",
        "no voy a leer todo eso", "mucho texto", "no entiendo que tengo que hacer", "esta muy confuso",
        "por que piden tanto", "no voy a dar mis datos",
    ],
    quejas.LENTO: [
        "muy lentoooo", "se demoraa mucho", "se tarda mucho en contestar", "que lentitud", "se quedo pegado",
        "sigues ahi?", "hay alguien?", "llevo rato esperando", "demasiado lento este chat", "se colgo",
    ],
    quejas.QUIERE_PERSONA: [
        "quiero hablar con alguien de verdad", "no kiero un robot", "no quiero hablar con una maquina",
        "quiero un humano", "pasame con alguien", "una persona real por favor", "que me atienda una persona",
        "eres un robot?", "no con un bot",
    ],
    quejas.PRECIO: [
        "muy caroo", "carisimo eso", "demasiado caro", "que caro", "precios exagerados", "cobran mucho",
        "no me dan precio", "solo quiero saber cuanto", "dime el precio sin tanto rodeo",
    ],
    quejas.RECLAMO_EMPRESA: [
        "quiero poner una queja", "tengo un reclamo", "quiero hacer un reclamoo", "nunca vinieron a la visita",
        "no me han llamado", "nunca me llamaron", "me cobraron de mas", "el maestro que mandaron dejo todo sucio",
        "ustedes me dejaron la obra mal hecha", "incumplieron con la entrega", "la cotizacion nunca llego",
        "quiero hacer valer la garantia",
    ],
    quejas.OTRO: [
        "esto es una porqueria", "que basura de pagina", "son unos ladrones", "perdida de tiempo",
        "estoy harto", "que estafa", "pesimo", "maldito chat",
    ],
}
NO_SON_QUEJA = [
    "tengo una gotera en el techo", "quiero pintar mi casa", "hola", "no se las medidas", "cuanto cuesta pintar",
    "necesito cambiar el piso de la cocina, esta muy feo", "quiero repellar la pared", "la pared se esta cayendo",
    "no se", "ok", "si", "el techo quedo mal hecho y quiero arreglarlo", "3001234567", "Ana Gómez",
    "en popayan barrio centro", "quiero remodelar el baño", "¿la garantía no cubre la pintura?",
]


def _usuario(rol: str) -> User:
    user = User.objects.create_user(f'u_{rol.replace(" ", "_").lower()}', password='pass12345')
    user.groups.add(Group.objects.get(name=rol))
    return user


def _envejecer(sesion: ChatSession, minutos: int) -> None:
    ChatSession.objects.filter(pk=sesion.pk).update(updated_at=timezone.now() - timedelta(minutes=minutos))


def _mensajes(sesion: ChatSession, n: int) -> None:
    for i in range(n):
        ChatMessage.objects.create(session=sesion, role='user', content=f'mensaje {i}')
        ChatMessage.objects.create(session=sesion, role='assistant', content='respuesta')


# ---------------------------------------------------------------------------
# Clasificación
# ---------------------------------------------------------------------------
class ClasificacionTests(TestCase):

    def test_ocho_o_mas_variantes_por_tipo(self):
        for tipo, frases in VARIANTES.items():
            self.assertGreaterEqual(len(frases), 8, tipo)
            for frase in frases:
                with self.subTest(tipo=tipo, frase=frase):
                    q = quejas.clasificar(frase)
                    self.assertIsNotNone(q, frase)
                    self.assertEqual(q.tipo, tipo)

    def test_todos_los_tipos_tienen_variantes(self):
        self.assertEqual(set(VARIANTES), set(quejas.TIPOS))

    def test_frases_que_no_son_queja(self):
        for frase in NO_SON_QUEJA:
            with self.subTest(frase=frase):
                self.assertIsNone(quejas.clasificar(frase))

    def test_niveles(self):
        self.assertEqual(quejas.clasificar("no me entiendes").nivel, quejas.BAJO)
        self.assertEqual(quejas.clasificar("quiero un humano").nivel, quejas.MEDIO)
        self.assertEqual(quejas.clasificar("tengo un reclamo").nivel, quejas.ALTO)
        self.assertEqual(quejas.clasificar("no me entiendes, esto es una porqueria").nivel, quejas.ALTO)
        self.assertEqual(quejas.clasificar("NO ME ENTIENDES NADA").nivel, quejas.ALTO)

    def test_reclamo_de_obra_necesita_referencia_a_p8(self):
        self.assertIsNone(quejas.clasificar("el techo quedo mal hecho"))
        self.assertEqual(quejas.clasificar("el techo que hicieron ustedes quedo mal hecho").tipo,
                         quejas.RECLAMO_EMPRESA)

    def test_senal_mensaje_repetido(self):
        q = quejas.clasificar("en popayan", quejas.Senales(mensaje_repetido=True))
        self.assertEqual((q.tipo, q.fuente), (quejas.NO_ENTIENDE, "senal"))

    def test_senal_respuesta_lenta_y_ping(self):
        q = quejas.clasificar("¿hola?", quejas.Senales(respuesta_lenta=True))
        self.assertEqual((q.tipo, q.nivel), (quejas.LENTO, quejas.MEDIO))
        self.assertIsNone(quejas.clasificar("¿hola?"))

    def test_senal_respaldo_anterior_sube_el_nivel(self):
        sin = quejas.clasificar("no me entiendes")
        con = quejas.clasificar("no me entiendes", quejas.Senales(respaldo_anterior=True))
        self.assertEqual((sin.nivel, con.nivel), (quejas.BAJO, quejas.MEDIO))

    def test_senal_rechazo_legal(self):
        q = quejas.clasificar("", quejas.Senales(rechazo_legal=True))
        self.assertEqual((q.tipo, q.nivel), (quejas.DATOS_O_TEXTOS, quejas.BAJO))

    def test_frustracion_de_la_capa(self):
        q = quejas.clasificar("ufff", quejas.Senales(frustracion_nivel=3, frustracion_motivo="molestia_fuerte"))
        self.assertEqual((q.tipo, q.nivel, q.fuente), (quejas.OTRO, quejas.ALTO, "capa"))

    def test_tipo_del_modelo_tiene_prioridad(self):
        q = quejas.clasificar("no me entiendes", quejas.Senales(tipo_modelo=quejas.REPITE))
        self.assertEqual((q.tipo, q.fuente), (quejas.REPITE, "modelo"))

    def test_mas_grave(self):
        self.assertEqual(quejas.mas_grave(("precio", "bajo"), ("lento", "medio")), ("lento", "medio"))
        self.assertEqual(quejas.mas_grave(("precio", "medio"), ("no_entiende", "medio")), ("no_entiende", "medio"))
        self.assertEqual(quejas.mas_grave(("", ""), ("precio", "bajo")), ("precio", "bajo"))


class SalidaModeloTests(TestCase):

    def _json(self, **extra):
        base = {"intencion": "queja", "trabajo": None, "campo_corregido": None, "campos_desconocidos": [],
                "respuesta": "Tienes razón.", "accion": "responder_y_retomar"}
        return json.dumps({**base, **extra})

    def test_tipo_queja_valido(self):
        self.assertEqual(em.validar_salida(self._json(tipo_queja="repite"))["tipo_queja"], "repite")

    def test_tipo_queja_invalido_o_ausente_queda_none(self):
        self.assertIsNone(em.validar_salida(self._json(tipo_queja="furia"))["tipo_queja"])
        self.assertIsNone(em.validar_salida(self._json(tipo_queja=3))["tipo_queja"])
        self.assertIsNone(em.validar_salida(self._json())["tipo_queja"])

    def test_reclamo_es_reclamo_empresa(self):
        datos = em.validar_salida(self._json(intencion="reclamo", accion="pedir_persona"))
        self.assertEqual(datos["intencion"], "reclamo")
        self.assertEqual(datos["tipo_queja"], quejas.RECLAMO_EMPRESA)

    def test_instrucciones_completa_y_corta(self):
        for version in em.VERSIONES_INSTRUCCIONES:
            texto = em.instrucciones(version)
            with self.subTest(version=version):
                self.assertIn('"tipo_queja"', texto)
                self.assertIn('"reclamo"', texto)
                for tipo in quejas.TIPOS:
                    self.assertIn(tipo, texto)
        self.assertLess(em.estimar_tokens(em.instrucciones("corta")), 600)

    def test_parte_estatica_igual_en_turnos_distintos(self):
        a, _ = em.armar_prompt({"paso": "inicio"}, "hola")
        b, _ = em.armar_prompt({"paso": "nombre", "historial": [{"c": "x", "a": "y"}]}, "tengo un reclamo")
        self.assertEqual(a, b)


# ---------------------------------------------------------------------------
# Generación de alertas
# ---------------------------------------------------------------------------
class GeneracionTests(TestCase):

    def setUp(self):
        self.sesion = ChatSession.objects.create()

    def test_idempotente(self):
        a1, creada1 = alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.FRUSTRACION, 'medio')
        a2, creada2 = alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.FRUSTRACION, 'medio')
        self.assertTrue(creada1)
        self.assertFalse(creada2)
        self.assertEqual(a1.pk, a2.pk)
        self.assertEqual(AlertaConversacion.objects.count(), 1)
        self.assertEqual(a1.eventos.filter(tipo=EventoAlerta.Tipo.CREADA).count(), 1)

    def test_sube_de_nivel_y_lo_registra(self):
        alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.FRUSTRACION, 'medio', subtipo='lento')
        alerta, _ = alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.FRUSTRACION, 'alto',
                                            subtipo='no_entiende')
        alerta.refresh_from_db()
        self.assertEqual((alerta.nivel, alerta.peso_nivel, alerta.subtipo), ('alto', 3, 'no_entiende'))
        self.assertTrue(alerta.eventos.filter(tipo=EventoAlerta.Tipo.NIVEL).exists())
        # Un nivel menor no la baja.
        alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.FRUSTRACION, 'bajo')
        alerta.refresh_from_db()
        self.assertEqual(alerta.nivel, 'alto')

    def test_tipos_distintos_son_alertas_distintas(self):
        alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.FRUSTRACION, 'medio')
        alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.PIDIO_PERSONA, 'medio')
        self.assertEqual(self.sesion.alertas.count(), 2)

    def test_historial_inmutable(self):
        alerta, _ = alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.FRUSTRACION, 'medio')
        evento = alerta.eventos.first()
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            evento.save()
        with self.assertRaises(PermissionDenied):
            evento.delete()
        with self.assertRaises(PermissionDenied):
            EventoAlerta.objects.all().delete()

    def test_cambiar_estado_y_notas(self):
        user = _usuario(ASESOR_GROUP)
        alerta, _ = alertas.asegurar_alerta(self.sesion, AlertaConversacion.Tipo.FRUSTRACION, 'medio')
        self.assertTrue(alertas.cambiar_estado(alerta, 'en_revision', user, 'Lo llamé'))
        alerta.refresh_from_db()
        self.assertEqual((alerta.estado, alerta.atendida_por), ('en_revision', user))
        self.assertIsNotNone(alerta.atendida_en)
        self.assertIn('Lo llamé', alerta.notas)
        self.assertTrue(alertas.agregar_nota(alerta, 'Quedó satisfecho', user))
        tipos = list(alerta.eventos.values_list('tipo', flat=True))
        self.assertEqual(tipos, ['creada', 'estado', 'nota'])
        self.assertFalse(alertas.cambiar_estado(alerta, 'en_revision', user))


# ---------------------------------------------------------------------------
# Cliente simulado por el chat
# ---------------------------------------------------------------------------
@override_settings(**SIN_NUBE)
class _Chat(TestCase):

    def setUp(self):
        self.session_id = None

    def decir(self, texto: str, display: str = '') -> dict:
        cuerpo = {'message': texto}
        if display:
            cuerpo['display'] = display
        if self.session_id:
            cuerpo['session_id'] = self.session_id
        r = self.client.post(URL_MENSAJE, data=json.dumps(cuerpo), content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content[:300])
        datos = r.json()
        self.session_id = datos['session_id']
        return datos

    @property
    def sesion(self) -> ChatSession:
        return ChatSession.objects.get(session_id=self.session_id)


class ReclamoChatTests(_Chat):

    def test_reclamo_abre_contacto_sin_cotizacion(self):
        r = self.decir('hola')
        r = self.decir('quiero poner una queja, el maestro que mandaron dejo todo sucio')
        self.assertIn('reclam', r['reply'].lower())
        valores = [o['value'] for o in r.get('options') or []]
        self.assertEqual(valores, [contacto_persona.SI, contacto_persona.NO])
        alerta = AlertaConversacion.objects.get(sesion=self.sesion, tipo='reclamo_empresa')
        self.assertEqual((alerta.nivel, alerta.subtipo, alerta.estado), ('alto', 'reclamo_empresa', 'nueva'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Reclamo a la empresa', mail.outbox[0].subject)
        self.assertIn('/admin-p8/alertas/', mail.outbox[0].body)
        mensaje = self.sesion.messages.filter(role='user').last()
        self.assertEqual((mensaje.es_queja, mensaje.tipo_queja, mensaje.nivel_queja),
                         (True, 'reclamo_empresa', 'alto'))
        self.assertEqual((self.sesion.queja_tipo, self.sesion.queja_nivel), ('reclamo_empresa', 'alto'))

        respuestas = [self.decir(contacto_persona.SI, contacto_persona.ETIQUETA_SI)['reply']]
        respuestas.append(self.decir(contacto_persona.ACEPTO, contacto_persona.ETIQUETA_ACEPTO)['reply'])
        respuestas.append(self.decir('Ana Gómez')['reply'])
        final = self.decir('3001234567')['reply']
        self.assertIn('3001234567', final)
        for texto in respuestas + [final]:
            for palabra in ('metros', 'medidas', 'qué servicio', 'dirección', 'plazo', 'cotizaci'):
                if palabra == 'cotizaci' and 'No necesitas' in texto:
                    continue
                self.assertNotIn(palabra, texto.lower(), texto)
        sesion = self.sesion
        self.assertEqual(sesion.resultado, ChatSession.Resultado.CONTACTO)
        self.assertEqual(ChatSession.con_resultado_actual().get(pk=sesion.pk).resultado_actual, 'contacto')
        self.assertTrue(alerta.eventos.filter(tipo=EventoAlerta.Tipo.CONTACTO, detalle__contains='3001234567')
                        .exists())
        self.assertEqual(len(mail.outbox), 2)
        self.assertFalse(ProjectInquiry.objects.filter(session=sesion).exists())
        # Una sola alerta de reclamo, aunque vuelva a reclamar.
        self.decir('tengo otro reclamo')
        self.assertEqual(AlertaConversacion.objects.filter(sesion=sesion, tipo='reclamo_empresa').count(), 1)

    def test_no_quiere_contacto(self):
        self.decir('nunca vinieron a la visita')
        r = self.decir(contacto_persona.NO, contacto_persona.ETIQUETA_NO)
        # Escalera de contacto: el WhatsApp es el último recurso, nunca lo primero.
        self.assertIn('quiero que me contacten', r['reply'])
        self.assertNotIn('WhatsApp', r['reply'])
        self.assertNotEqual(self.sesion.resultado, ChatSession.Resultado.CONTACTO)

    def test_no_autoriza_datos(self):
        self.decir('me cobraron de mas')
        self.decir('si')
        r = self.decir(contacto_persona.NO_ACEPTO, contacto_persona.ETIQUETA_NO_ACEPTO)
        self.assertEqual(r['reply'], contacto_persona.E3_TEXTO)
        mensaje = self.sesion.messages.filter(role='user').last()
        self.assertEqual((mensaje.es_queja, mensaje.tipo_queja), (True, quejas.DATOS_O_TEXTOS))

    def test_escribe_otra_cosa_y_sigue_normal(self):
        self.decir('tengo una queja')
        r = self.decir('quiero pintar mi casa')
        self.assertNotIn(contacto_persona.OFRECER, r['reply'])
        self.assertFalse(contacto_persona.activo((self.sesion.intake_state or {}).get('capa') or {}))


class FrustracionChatTests(_Chat):

    def test_queja_fuerte_crea_alerta_de_frustracion(self):
        self.decir('hola')
        self.decir('no me entiendes nada, esto es una porqueria')
        alerta = AlertaConversacion.objects.get(sesion=self.sesion, tipo='frustracion')
        self.assertEqual(alerta.nivel, 'alto')
        self.assertEqual(alerta.subtipo, quejas.NO_ENTIENDE)

    def test_queja_baja_no_crea_alerta(self):
        self.decir('hola')
        self.decir('muy caroo')
        self.assertTrue(self.sesion.messages.filter(es_queja=True, tipo_queja='precio', nivel_queja='bajo').exists())
        self.assertFalse(AlertaConversacion.objects.filter(sesion=self.sesion, tipo='frustracion').exists())

    def test_mensaje_repetido_sube_el_nivel(self):
        self.decir('hola')
        self.decir('no me entiendes')
        primero = self.sesion.messages.filter(role='user').last()
        self.decir('no me entiendes')
        ultimo = self.sesion.messages.filter(role='user').last()
        self.assertEqual((primero.tipo_queja, ultimo.tipo_queja), (quejas.NO_ENTIENDE, quejas.NO_ENTIENDE))
        self.assertGreater(quejas.PESO_NIVEL[ultimo.nivel_queja], quejas.PESO_NIVEL[primero.nivel_queja])
        # Señal "mensaje repetido" en el turno: sube un nivel.
        senales = alertas.senales_del_turno(self.sesion, 'no me entiendes',
                                            alertas.Previas(texto_anterior='no me entiendes'), {})
        self.assertTrue(senales.mensaje_repetido)
        self.assertTrue(AlertaConversacion.objects.filter(sesion=self.sesion, tipo='frustracion').exists())

    def test_pidio_persona(self):
        self.decir('hola')
        self.decir('quiero hablar con una persona')
        alerta = AlertaConversacion.objects.get(sesion=self.sesion, tipo='pidio_persona')
        self.assertEqual(alerta.nivel, 'medio')

    def test_clic_no_es_queja(self):
        r = self.decir('hola')
        opcion = (r.get('options') or [{}])[0]
        if opcion.get('value'):
            self.decir(opcion['value'], opcion['label'])
        self.assertFalse(self.sesion.messages.filter(es_queja=True).exists())


# ---------------------------------------------------------------------------
# Abandono (A2)
# ---------------------------------------------------------------------------
class AbandonoTests(TestCase):

    def _sesion(self, mensajes=3, minutos=40, **kwargs):
        sesion = ChatSession.objects.create(**kwargs)
        _mensajes(sesion, mensajes)
        _envejecer(sesion, minutos)
        return sesion

    def test_crea_alerta_con_punto_de_perdida(self):
        casos = [
            ({}, alertas.PUNTO_SIN_IDEA),
            ({'en_arbol': True, 'arbol_paso': 'autorizacion_datos', 'idea': {'texto': 'pintar'}},
             alertas.PUNTO_AUTORIZACION),
            ({'en_contacto': True, 'idea': {'texto': 'pintar'}}, alertas.PUNTO_DATOS),
            ({'en_contacto': True, 'en_resumen': True}, alertas.PUNTO_RESUMEN),
            ({'en_arbol': True, 'arbol_paso': 'servicio', 'arbol_categoria': 'pintura'}, alertas.PUNTO_CON_IDEA),
        ]
        sesiones = [(self._sesion(intake_state=estado), punto) for estado, punto in casos]
        self.assertEqual(alertas.sincronizar_abandonos(), len(casos))
        for sesion, punto in sesiones:
            with self.subTest(punto=punto):
                alerta = sesion.alertas.get(tipo='abandono_sin_solicitud')
                self.assertIn(punto, alerta.motivo)
        # Idempotente.
        self.assertEqual(alertas.sincronizar_abandonos(), 0)
        self.assertEqual(AlertaConversacion.objects.count(), len(casos))

    def test_no_crea_si_no_aplica(self):
        self._sesion(mensajes=2)  # pocos mensajes
        self._sesion(minutos=5)  # todavía en curso
        self._sesion(resultado=ChatSession.Resultado.CONTACTO)  # terminó en contacto
        con_solicitud = self._sesion()
        ProjectInquiry.objects.create(session=con_solicitud, cliente_nombre='Ana')
        _envejecer(con_solicitud, 40)
        self.assertEqual(alertas.sincronizar_abandonos(), 0)

    def test_a2_inactiva_se_lee_abandonada(self):
        sesion = self._sesion(resultado=ChatSession.Resultado.EN_CURSO)
        leida = ChatSession.con_resultado_actual().get(pk=sesion.pk)
        self.assertEqual(leida.resultado_actual, ChatSession.Resultado.ABANDONADA)
        sesion.refresh_from_db()
        self.assertEqual(sesion.resultado_actual_calculado, ChatSession.Resultado.ABANDONADA)
        # Nunca queda "en curso" para siempre: el valor guardado no cambia,
        # pero lo que se lee sí.
        self.assertEqual(sesion.resultado, ChatSession.Resultado.EN_CURSO)
        reciente = self._sesion(minutos=10)
        self.assertEqual(ChatSession.con_resultado_actual().get(pk=reciente.pk).resultado_actual,
                         ChatSession.Resultado.EN_CURSO)

    def test_el_panel_las_crea_al_abrir(self):
        self._sesion()
        self.client.force_login(_usuario(ADMIN_GROUP))
        r = self.client.get(reverse('admin_panel:alertas'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(AlertaConversacion.objects.filter(tipo='abandono_sin_solicitud').count(), 1)


# ---------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------
class PanelTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = _usuario(ADMIN_GROUP)
        cls.asesor = _usuario(ASESOR_GROUP)
        cls.experto = _usuario(EXPERTO_GROUP)
        s1, s2, s3 = (ChatSession.objects.create() for _ in range(3))
        ChatMessage.objects.create(session=s1, role='user', content='quiero poner una queja', es_queja=True,
                                   tipo_queja='reclamo_empresa', nivel_queja='alto')
        ChatMessage.objects.create(session=s1, role='assistant', content='Lamento mucho lo que pasó.')
        cls.reclamo, _ = alertas.asegurar_alerta(s1, 'reclamo_empresa', 'alto', subtipo='reclamo_empresa',
                                                 motivo='Reclamo a la empresa')
        cls.lento, _ = alertas.asegurar_alerta(s2, 'frustracion', 'medio', subtipo='lento', motivo='Lento')
        cls.persona, _ = alertas.asegurar_alerta(s3, 'pidio_persona', 'medio', subtipo='quiere_persona')
        AlertaConversacion.objects.filter(pk=cls.persona.pk).update(estado='resuelta')
        AlertaConversacion.objects.filter(pk=cls.lento.pk).update(creada=timezone.now() - timedelta(days=10))

    def listar(self, **filtros):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:alertas'), filtros)
        self.assertEqual(r.status_code, 200)
        return r, [a.pk for a in r.context['alertas']]

    def test_orden_por_nivel_y_fecha(self):
        _, ids = self.listar()
        self.assertEqual(ids[0], self.reclamo.pk)
        self.assertEqual(ids, [self.reclamo.pk, self.persona.pk, self.lento.pk])

    def test_filtros(self):
        self.assertEqual(self.listar(tipo='frustracion')[1], [self.lento.pk])
        self.assertEqual(self.listar(subtipo='quiere_persona')[1], [self.persona.pk])
        self.assertEqual(self.listar(estado='resuelta')[1], [self.persona.pk])
        self.assertEqual(self.listar(nivel='alto')[1], [self.reclamo.pk])
        hoy = timezone.localdate()
        self.assertEqual(sorted(self.listar(desde=hoy.isoformat())[1]), sorted([self.reclamo.pk, self.persona.pk]))
        self.assertEqual(self.listar(hasta=(hoy - timedelta(days=5)).isoformat())[1], [self.lento.pk])
        # Valores inválidos se ignoran.
        self.assertEqual(len(self.listar(tipo='xyz', nivel='urgente')[1]), 3)

    def test_contadores(self):
        r, _ = self.listar()
        c = r.context['contadores']
        self.assertEqual((c['nuevas'], c['en_revision'], c['resueltas']), (2, 0, 1))
        por_tipo = {t: n for t, _, n in c['por_tipo_queja']}
        self.assertEqual(por_tipo, {'reclamo_empresa': 1, 'lento': 1, 'quiere_persona': 1})
        self.assertContains(r, 'data-contador="nuevas">2<')

    def test_detalle_con_transcripcion_y_enlace(self):
        self.client.force_login(self.asesor)
        r = self.client.get(reverse('admin_panel:alerta_detalle', args=[self.reclamo.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'quiero poner una queja')
        self.assertContains(r, 'Lamento mucho lo que pasó.')
        self.assertContains(r, reverse('admin_panel:conversacion_detalle', args=[self.reclamo.sesion_id]))

    def test_gestion_cambia_estado_con_historial(self):
        self.client.force_login(self.asesor)
        url = reverse('admin_panel:alerta_gestion', args=[self.reclamo.pk])
        r = self.client.post(url, {'estado': 'en_revision', 'nota': 'Se llamó al cliente'})
        self.assertEqual(r.status_code, 302)
        self.reclamo.refresh_from_db()
        self.assertEqual((self.reclamo.estado, self.reclamo.atendida_por), ('en_revision', self.asesor))
        self.client.post(url, {'nota': 'Visita reprogramada'})
        self.client.post(url, {'estado': 'resuelta'})
        self.reclamo.refresh_from_db()
        self.assertEqual(self.reclamo.estado, 'resuelta')
        eventos = list(self.reclamo.eventos.values_list('tipo', 'usuario'))
        self.assertEqual([t for t, _ in eventos], ['creada', 'estado', 'nota', 'estado'])
        self.assertTrue(all(u == self.asesor.pk for t, u in eventos if t != 'creada'))
        self.assertIn('Visita reprogramada', self.reclamo.notas)
        r = self.client.post(url, {'estado': 'inventado'})
        self.reclamo.refresh_from_db()
        self.assertEqual(self.reclamo.estado, 'resuelta')

    def test_permisos(self):
        for nombre in ('alertas', 'alerta_detalle', 'alerta_gestion'):
            self.assertEqual(PERMISOS[nombre], ADMIN_Y_ASESOR)
        urls = [('get', reverse('admin_panel:alertas')),
                ('get', reverse('admin_panel:alerta_detalle', args=[self.reclamo.pk])),
                ('post', reverse('admin_panel:alerta_gestion', args=[self.reclamo.pk]))]
        for metodo, url in urls:
            with self.subTest(url=url):
                self.client.force_login(self.experto)
                self.assertEqual(getattr(self.client, metodo)(url, {'estado': 'resuelta'}).status_code, 403)
                self.client.force_login(self.asesor)
                self.assertIn(getattr(self.client, metodo)(url).status_code, (200, 302))
                self.client.logout()
                self.assertEqual(self.client.get(url).status_code, 302)
        self.reclamo.refresh_from_db()
        self.assertEqual(self.reclamo.estado, 'nueva', 'el experto no pudo cambiar el estado')

    def test_menu_con_contador(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:dashboard'))
        item = next(i for i in r.context['nav_items'] if i['key'] == 'alertas')
        self.assertEqual(item['badge_count'], 2)
        self.client.force_login(self.experto)
        r = self.client.get(reverse('admin_panel:dashboard'))
        self.assertNotIn('alertas', [i['key'] for i in r.context['nav_items']])


# ---------------------------------------------------------------------------
# A1: opción escrita = clic
# ---------------------------------------------------------------------------
class OpcionEscritaTests(_Chat):

    def test_unidad(self):
        capa = {'mostradas': [{'label': 'Pintura de paredes', 'value': 'pintura'},
                              {'label': '← Volver', 'value': '__volver__'}]}
        self.assertEqual(capa_intencion.opcion_escrita('pintura de PAREDES.', None, capa), 'pintura')
        self.assertEqual(capa_intencion.opcion_escrita('Volver', None, capa), '__volver__')
        self.assertIsNone(capa_intencion.opcion_escrita('quiero pintura de paredes y techo', None, capa))
        self.assertIsNone(capa_intencion.opcion_escrita('__volver__', None, capa))

    def test_escribir_la_etiqueta_es_igual_al_clic(self):
        r = self.decir('quiero remodelar')
        opciones = [o for o in r.get('options') or [] if not o['value'].startswith('__')] or r.get('options') or []
        self.assertTrue(opciones, 'el turno debería mostrar opciones')
        opcion = opciones[0]
        por_clic = self.decir(opcion['value'], opcion['label'])['reply']
        self.session_id = None
        self.decir('quiero remodelar')
        escrito = self.decir(opcion['label'].upper())['reply']
        self.assertEqual(escrito, por_clic)


# ---------------------------------------------------------------------------
# A3: cierre de la ventana con el turno en curso
# ---------------------------------------------------------------------------
class CierreVentanaTests(_Chat):

    def test_chat_js_cancela_en_silencio_al_cerrar(self):
        js = (Path(settings.BASE_DIR) / 'static' / 'js' / 'chat.js').read_text(encoding='utf-8')
        self.assertIn("window.addEventListener('pagehide', cancelarAlCerrar)", js)
        self.assertIn('peticionEnCurso.porCierre', js)

    def test_turno_completo_aunque_el_cliente_se_vaya(self):
        """El servidor termina el turno y guarda ambos mensajes: la sesión no
        queda colgada y, sin más actividad, se lee como abandonada."""
        self.decir('hola')
        self.decir('quiero pintar mi casa')
        sesion = self.sesion
        roles = list(sesion.messages.values_list('role', flat=True))
        self.assertEqual(roles, ['user', 'assistant'] * 2)
        _envejecer(sesion, 45)
        self.assertEqual(ChatSession.con_resultado_actual().get(pk=sesion.pk).resultado_actual, 'abandonada')
