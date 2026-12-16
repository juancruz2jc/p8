# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/management/commands/generar_datos_demo_panel.py
# -----------------------------------------------------------------------------
# DATOS DE DEMOSTRACIÓN para revisar el diseño del panel (tablero e inicio):
# conversaciones, mensajes, quejas de todos los tipos, alertas, solicitudes,
# eventos, visitas y consumo de la nube SINTÉTICOS de las últimas 4 semanas,
# con horas, días y orígenes variados.
#   python manage.py generar_datos_demo_panel            # genera
#   python manage.py generar_datos_demo_panel --limpiar  # borra solo lo demo
# Todo lleva la marca PREFIJO ("DEMO-PANEL"): user_agent de la sesión,
# descripción de la solicitud, título de la visita y modelo del consumo de
# la nube; --limpiar borra solo eso (mensajes, alertas y eventos caen con su
# sesión o solicitud).
# CANDADOS (motivo_rechazo): se niega con ajustes de producción, con
# db.sqlite3 (la base real) y con cualquier base cuyo nombre no empiece por
# "db.mejoras". N53 (PostgreSQL): solo p8_desarrollo; nunca p8_produccion,
# p8_produccion_ensayo ni p8_pruebas_usuarios_2026_12 (BASES_PG_PROHIBIDAS).
# Nunca llama al modelo ni a la nube.
# Probar: python manage.py test apps.admin_panel.test_demo_panel
# =============================================================================
import random
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Optional

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

PREFIJO = 'DEMO-PANEL'
MODELO_NUBE = 'demo-panel/modelo'


BASE_PG_DESARROLLO = 'p8_desarrollo'
BASES_PG_PROHIBIDAS = frozenset({'p8_produccion', 'p8_produccion_ensayo', 'p8_pruebas_usuarios_2026_12'})


def motivo_rechazo(nombre_bd, modulo_ajustes: str, motor: str) -> Optional[str]:
    """Texto del rechazo, o None si la base es una copia de trabajo (SQLite
    db.mejoras* o PostgreSQL p8_desarrollo)."""
    if 'production' in (modulo_ajustes or '') or 'produccion' in (modulo_ajustes or ''):
        return 'Los ajustes son de producción: este comando nunca se ejecuta ahí.'
    if 'postgresql' in (motor or ''):
        nombre = str(nombre_bd or '')
        if nombre in BASES_PG_PROHIBIDAS or nombre.startswith('p8_produccion'):
            return f'La base «{nombre}» es de producción o el archivo de las pruebas con usuarios: no se toca.'
        if nombre != BASE_PG_DESARROLLO:
            return f'En PostgreSQL solo se generan datos de demostración en {BASE_PG_DESARROLLO}, no en «{nombre}».'
        return None
    if 'sqlite3' not in (motor or ''):
        return 'Solo funciona con una base SQLite de trabajo (db.mejoras…) o con p8_desarrollo.'
    nombre = Path(str(nombre_bd or '')).name
    if nombre == 'db.sqlite3':
        return 'La base es db.sqlite3 (la base real): no se generan datos de demostración ahí.'
    if not nombre.startswith('db.mejoras'):
        return f'La base «{nombre or "en memoria"}» no empieza por db.mejoras: no se toca.'
    return None


TEXTOS_QUEJA = {
    'no_entiende': ['No me está entendiendo lo que le escribo', 'eso no fue lo que pregunté'],
    'repite': ['ya le dije eso dos veces', 'me vuelve a preguntar lo mismo'],
    'opciones': ['ninguna de esas opciones es lo que necesito', 'no me sirven esos botones'],
    'datos_o_textos': ['para qué me piden tantos datos', 'no me acepta el número que escribo'],
    'lento': ['se está demorando mucho en responder', 'qué lento el chat'],
    'quiere_persona': ['quiero hablar con una persona', 'me pueden llamar mejor'],
    'precio': ['eso está muy caro', 'por qué no me dan un precio exacto'],
    'reclamo_empresa': ['la obra que me hicieron quedó con goteras', 'nadie me volvió a llamar después de la visita'],
    'otro': ['no me gusta este chat', 'esto es muy complicado'],
}
PEDIDOS = ['quiero cotizar un enchape de baño', 'necesito pintar la fachada de mi casa', 'cuánto cuesta un cielo raso en drywall',
           'quiero cambiar el piso de la sala', 'tengo humedad en una pared', 'quiero construir un segundo piso',
           'necesito arreglar el techo', 'cotizar remodelación de cocina']
RESPUESTAS = ['Claro, te ayudo con eso. ¿En qué municipio es la obra?', 'Perfecto, ya lo tengo anotado.',
              'Con gusto. ¿Cuántos metros cuadrados tiene más o menos?', 'Listo, sigamos con tus datos de contacto.']
PASOS_ABANDONO = ['inicio', 'arbol', 'idea', 'idea', 'contacto_nombre', 'contacto_celular', 'contacto_celular',
                  'contacto_correo', 'contacto_municipio', 'resumen']
MOTIVOS = ['json_invalido', 'fuera_de_tema', 'dato_inventado', 'circuito_abierto', 'timeout', 'precio_inventado']
CAMPOS = ['nombre', 'celular', 'correo', 'municipio']


class Command(BaseCommand):
    help = 'Genera (o borra con --limpiar) datos sintéticos para revisar el diseño del panel. Solo en db.mejoras*.'

    def add_arguments(self, parser):
        parser.add_argument('--limpiar', action='store_true', help='Borra solo los datos de demostración.')
        parser.add_argument('--semanas', type=int, default=4)
        parser.add_argument('--semilla', type=int, default=8)

    def handle(self, *args, **opciones):
        motivo = motivo_rechazo(connection.settings_dict.get('NAME'), getattr(settings, 'SETTINGS_MODULE', ''),
                                connection.settings_dict.get('ENGINE', ''))
        if motivo:
            raise CommandError(motivo)
        borrados = self.limpiar()
        if opciones['limpiar']:
            self.stdout.write(self.style.SUCCESS(f'Datos de demostración borrados: {borrados}.'))
            return
        with transaction.atomic():
            resumen = self.generar(max(1, min(12, opciones['semanas'])), random.Random(opciones['semilla']))
        self.stdout.write(self.style.SUCCESS('Datos de demostración creados: ' +
                                             ', '.join(f'{v} {k}' for k, v in resumen.items()) + '.'))

    # ------------------------------------------------------------------
    def limpiar(self) -> dict:
        from apps.agenda.models import Appointment
        from apps.chatbot.models import ChatSession, ConsumoNubeDia
        from apps.portal.models import ProjectInquiry
        with transaction.atomic():
            visitas = Appointment.objects.filter(titulo__startswith=f'[{PREFIJO}]').delete()[0]
            solicitudes = ProjectInquiry.objects.filter(descripcion__startswith=f'[{PREFIJO}]').delete()[0]
            sesiones = ChatSession.objects.filter(user_agent=PREFIJO).delete()[0]
            nube = ConsumoNubeDia.objects.filter(modelo=MODELO_NUBE).delete()[0]
        return {'visitas': visitas, 'solicitudes (con eventos)': solicitudes,
                'sesiones (con mensajes y alertas)': sesiones, 'consumo de nube': nube}

    def generar(self, semanas: int, azar: random.Random) -> dict:
        from apps.agenda.models import Appointment
        from apps.chatbot.engine import quejas as q
        from apps.chatbot.models import AlertaConversacion, ChatMessage, ChatSession, ConsumoNubeDia
        from apps.portal.models import ProjectInquiry
        from apps.requests_mgmt.models import EventoSolicitud

        hoy = timezone.localdate()
        ahora = timezone.now()
        cuenta = {'sesiones': 0, 'mensajes': 0, 'quejas': 0, 'alertas': 0, 'solicitudes': 0, 'visitas': 0}
        tokens_dia: dict = {}
        tipo_alerta = {q.RECLAMO_EMPRESA: AlertaConversacion.Tipo.RECLAMO_EMPRESA,
                       q.QUIERE_PERSONA: AlertaConversacion.Tipo.PIDIO_PERSONA}
        perfiles = [v for v, _ in ProjectInquiry.PerfilCliente.choices]
        prioridades = [v for v, _ in ProjectInquiry.PrioridadEstrategica.choices]
        tipos_queja = list(q.TIPOS)
        numero = 0

        def mensaje(sesion, rol, texto, cuando, **campos):
            m = ChatMessage.objects.create(session=sesion, role=rol, content=texto, **campos)
            ChatMessage.objects.filter(pk=m.pk).update(timestamp=cuando)
            cuenta['mensajes'] += 1
            return m

        for d in range(semanas * 7 - 1, -1, -1):
            dia = hoy - timedelta(days=d)
            base = 7 if dia.weekday() < 5 else 3
            for _ in range(max(1, int(azar.gauss(base, 2)))):
                numero += 1
                hora = min(22, max(6, int(azar.choice([8, 9, 10, 11, 11, 12, 14, 15, 16, 17, 19, 20, 21])
                                          + azar.choice([-1, 0, 0, 1]))))
                inicio = timezone.make_aware(datetime.combine(dia, time(hora, azar.randint(0, 59))))
                if inicio > ahora:
                    inicio = ahora - timedelta(minutes=azar.randint(5, 90))
                destino = azar.choices(['solicitud', 'contacto', 'abandono', 'curso'], [26, 5, 50, 19])[0]
                estado = {}
                paso = ''
                if destino == 'solicitud':
                    estado, paso = {'finalizada': True, 'idea': {'texto': 'demo'}}, 'solicitud_registrada'
                elif destino == 'contacto':
                    estado = {'idea': {'texto': 'demo'}}
                else:
                    paso = azar.choice(PASOS_ABANDONO)
                    estado = {'idea': {'texto': 'demo'}} if paso not in ('inicio', 'arbol') else {}
                    if paso.startswith('contacto'):
                        estado['en_contacto'] = True
                sesion = ChatSession.objects.create(
                    user_agent=PREFIJO, intake_state=estado, ultimo_paso=paso,
                    resultado={'solicitud': 'solicitud', 'contacto': 'contacto'}.get(destino, 'en_curso'),
                    nivel=azar.choice(['Prioritario', 'Calificado', 'Explorador', 'Curioso', '', '']))
                cuenta['sesiones'] += 1
                momento = inicio
                quejo = None
                for turno in range(azar.randint(2, 7)):
                    momento += timedelta(seconds=azar.randint(20, 180))
                    es_queja = turno > 0 and quejo is None and azar.random() < 0.16
                    campos = {}
                    texto = azar.choice(PEDIDOS) if turno == 0 else 'sí, claro'
                    if es_queja:
                        quejo = azar.choice(tipos_queja)
                        nivel = q.NIVEL_BASE.get(quejo) or azar.choice(q.NIVELES)
                        texto = azar.choice(TEXTOS_QUEJA[quejo])
                        campos = {'es_queja': True, 'tipo_queja': quejo, 'nivel_queja': nivel}
                        cuenta['quejas'] += 1
                    elif paso.startswith('contacto') and turno >= 2:
                        campos = {'campo_dato': azar.choice(CAMPOS), 'dato_rechazado': azar.random() < 0.3}
                    mensaje(sesion, 'user', texto, momento, **campos)
                    origen = azar.choices(['reglas', 'validador', 'llm_nube', 'llm_local', 'respaldo'],
                                          [46, 8, 22, 14, 10])[0]
                    duracion = {'reglas': azar.randint(40, 450), 'validador': azar.randint(30, 200),
                                'llm_nube': azar.randint(900, 4800), 'llm_local': azar.randint(2500, 12500),
                                'respaldo': azar.randint(150, 12400)}[origen]
                    extra = {'origen': origen, 'duracion_ms': duracion}
                    if origen == 'llm_nube':
                        entrada, salida = azar.randint(900, 2200), azar.randint(60, 220)
                        cache = azar.randint(0, entrada // 2)
                        extra.update(modelo_nube=MODELO_NUBE, tokens_entrada=entrada, tokens_salida=salida,
                                     tokens_cache=cache, tokens_contados=entrada - cache + salida)
                        clave = timezone.localtime(momento).date()
                        tokens_dia[clave] = [tokens_dia.get(clave, [0, 0])[0] + 1,
                                             tokens_dia.get(clave, [0, 0])[1] + entrada - cache + salida]
                    if origen in ('llm_nube', 'llm_local', 'respaldo') and azar.random() < 0.18:
                        extra['motivo_descarte'] = azar.choice(MOTIVOS)
                    momento += timedelta(milliseconds=duracion)
                    mensaje(sesion, 'assistant', azar.choice(RESPUESTAS), momento, **extra)
                actualizada = ahora if destino == 'curso' and d == 0 else momento
                ChatSession.objects.filter(pk=sesion.pk).update(created_at=inicio, updated_at=actualizada)
                if quejo and (quejo in tipo_alerta or azar.random() < 0.5):
                    alerta = AlertaConversacion.objects.create(
                        sesion=sesion, tipo=tipo_alerta.get(quejo, AlertaConversacion.Tipo.FRUSTRACION),
                        motivo=f'{PREFIJO}: {quejo}', nivel=q.NIVEL_BASE.get(quejo) or 'medio',
                        estado=azar.choice(['nueva', 'nueva', 'en_revision', 'resuelta']))
                    AlertaConversacion.objects.filter(pk=alerta.pk).update(creada=momento)
                    cuenta['alertas'] += 1
                if destino == 'solicitud':
                    self._solicitud(sesion, numero, momento, ahora, hoy, azar, perfiles, prioridades, cuenta,
                                    ProjectInquiry, EventoSolicitud, Appointment)
        for dia, (llamadas, contados) in tokens_dia.items():
            ConsumoNubeDia.objects.update_or_create(fecha=dia, modelo=MODELO_NUBE,
                                                    defaults={'llamadas': llamadas, 'tokens_contados': contados})
        return cuenta

    def _solicitud(self, sesion, numero, momento, ahora, hoy, azar, perfiles, prioridades, cuenta,
                   ProjectInquiry, EventoSolicitud, Appointment):
        T = EventoSolicitud.Tipo
        solicitud = ProjectInquiry.objects.create(
            session=sesion, cliente_nombre=f'Cliente Demo {numero}',
            descripcion=f'[{PREFIJO}] {azar.choice(PEDIDOS)}', ubicacion_municipio='Popayán', departamento='Cauca',
            perfil_cliente=azar.choice(perfiles), prioridad_estrategica=azar.choice(prioridades),
            estado=azar.choices(['pendiente', 'contactado', 'descartado'], [45, 45, 10])[0])
        ProjectInquiry.objects.filter(pk=solicitud.pk).update(fecha_creacion=momento)
        cuenta['solicitudes'] += 1
        EventoSolicitud.objects.create(solicitud=solicitud, tipo=T.SOLICITUD_CREADA, fecha=momento)
        if azar.random() < 0.75 and momento + timedelta(hours=2) < ahora:
            revisada = momento + timedelta(hours=azar.uniform(0.3, 30))
            EventoSolicitud.objects.create(solicitud=solicitud, tipo=T.REVISADA, fecha=min(revisada, ahora))
            if azar.random() < 0.5:
                enviada = revisada + timedelta(hours=azar.uniform(6, 90))
                if enviada < ahora:
                    EventoSolicitud.objects.create(solicitud=solicitud, tipo=T.COTIZACION_ENVIADA, fecha=enviada)
        if azar.random() < 0.45:
            futura = azar.random() < 0.5
            dias = azar.randint(0, 6) if futura else -azar.randint(1, 10)
            cuando = timezone.make_aware(datetime.combine(hoy + timedelta(days=dias), time(azar.choice([8, 9, 10, 14, 15]))))
            Appointment.objects.create(
                proyecto_inquiry=solicitud, titulo=f'[{PREFIJO}] Visita técnica {numero}', fecha_hora=cuando,
                ubicacion='Popayán, Cauca', cliente_nombre=f'Cliente Demo {numero}',
                estado=azar.choice([Appointment.Estado.CONFIRMADA, Appointment.Estado.CONFIRMADA,
                                    Appointment.Estado.PROPUESTA]))
            cuenta['visitas'] += 1
