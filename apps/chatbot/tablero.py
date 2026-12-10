# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/tablero.py
# -----------------------------------------------------------------------------
# MÉTRICAS DEL TABLERO DE GESTIÓN (/admin-p8/tablero/). Nombre, fórmula y
# fuente de cada una: docs/tablero_gestion.md. Todo se calcula al leer, sobre
# un Rango (semana lunes a domingo o rango libre, fechas locales de Bogotá).
# - calcular(rango): todas las métricas en un dict (lo usan la pantalla, el
#   informe imprimible, las sugerencias y el resumen con IA).
# - Las QUEJAS se cuentan sobre los MENSAJES del cliente (es_queja,
#   tipo_queja, nivel_queja), no sobre las alertas: las de nivel bajo no
#   crean alerta pero sí cuentan aquí. Las alertas solo aportan estado,
#   notas y enlace.
# - enmascarar(): extractos sin nombres, teléfonos ni correos.
# - dato_del_turno(): lo llama la vista del chat para marcar el campo que
#   respondía el cliente y si el validador lo rechazó (métrica S6).
# - Para los GRÁFICOS (dic-2026, solo agregaciones nuevas de las mismas
#   fuentes; las fórmulas de arriba no cambian): serie_diaria(),
#   matriz_dia_hora(), kpis() (variación frente al periodo anterior) y
#   consumo_nube(). Se usan en apps/chatbot/tablero_graficos.py.
# Probar: python manage.py test apps.chatbot.test_tablero
# =============================================================================
"""Métricas del tablero de gestión del chat."""

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from statistics import median
from typing import Iterable, Optional

from django.db.models import Count, Q, Sum
from django.utils import timezone

from .conversaciones import etiqueta_ultimo_paso
from .engine import quejas as q
from .models import AlertaConversacion, ChatMessage, ChatSession, ConsumoNubeDia

ORIGENES_MODELO = (ChatMessage.Origen.LLM_LOCAL, ChatMessage.Origen.LLM_NUBE)
ORIGENES_REGLAS = (ChatMessage.Origen.REGLAS, ChatMessage.Origen.VALIDADOR)
MOTIVO_EXCEPCION = 'excepcion'
LARGO_EXTRACTO = 140


# ---------------------------------------------------------------------------
# Rango de fechas
# ---------------------------------------------------------------------------
def lunes_de(dia: date) -> date:
    return dia - timedelta(days=dia.weekday())


@dataclass(frozen=True)
class Rango:
    desde: date
    hasta: date  # inclusive

    @classmethod
    def semana(cls, dia: date) -> 'Rango':
        inicio = lunes_de(dia)
        return cls(inicio, inicio + timedelta(days=6))

    @property
    def es_semana(self) -> bool:
        return self.desde.weekday() == 0 and (self.hasta - self.desde).days == 6

    @property
    def dias(self) -> int:
        return (self.hasta - self.desde).days + 1

    @property
    def inicio(self) -> datetime:
        return timezone.make_aware(datetime.combine(self.desde, time.min))

    @property
    def fin(self) -> datetime:
        """Exclusivo: el primer instante después del rango."""
        return timezone.make_aware(datetime.combine(self.hasta + timedelta(days=1), time.min))

    def anterior(self) -> 'Rango':
        return Rango(self.desde - timedelta(days=self.dias), self.desde - timedelta(days=1))

    def siguiente(self) -> 'Rango':
        return Rango(self.hasta + timedelta(days=1), self.hasta + timedelta(days=self.dias))

    def filtro(self, campo: str) -> Q:
        return Q(**{f'{campo}__gte': self.inicio, f'{campo}__lt': self.fin})

    @property
    def etiqueta(self) -> str:
        return f"{self.desde:%d/%m/%Y} al {self.hasta:%d/%m/%Y}"


def _fecha(valor: str) -> Optional[date]:
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


def rango_de(params, defecto: Optional[date] = None) -> Rango:
    """Rango pedido en la URL: ?semana=AAAA-MM-DD (cualquier día; se toma su
    lunes) o ?desde=...&hasta=... (rango libre). Sin nada: la semana de
    `defecto` (hoy)."""
    desde, hasta = _fecha(params.get('desde', '')), _fecha(params.get('hasta', ''))
    if desde and hasta and not params.get('semana'):
        if hasta < desde:
            desde, hasta = hasta, desde
        return Rango(desde, min(hasta, desde + timedelta(days=366)))
    dia = _fecha(params.get('semana', '')) or defecto or timezone.localdate()
    return Rango.semana(dia)


def semana_anterior_completa(hoy: Optional[date] = None) -> Rango:
    return Rango.semana(lunes_de(hoy or timezone.localdate()) - timedelta(days=7))


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def percentil(valores: Iterable, p: float) -> Optional[int]:
    """Percentil por rango más cercano (p entre 0 y 100); None si no hay datos."""
    datos = sorted(v for v in valores if v is not None)
    if not datos:
        return None
    k = max(1, -(-len(datos) * p // 100))  # techo de n*p/100
    return int(datos[int(k) - 1])


def tasa(parte: float, total: float, por: int = 100) -> Optional[float]:
    return round(parte * por / total, 1) if total else None


def variacion(actual: float, anterior: float) -> Optional[float]:
    """Variación porcentual frente al periodo anterior (None si antes era 0)."""
    return round((actual - anterior) * 100 / anterior, 1) if anterior else None


_CORREO = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_TELEFONO = re.compile(r"(\+?\d[\d\s().-]{5,}\d)")
_PRESENTACION = re.compile(r"\b(me llamo|mi nombre es|soy|habla|le habla|te habla)\s+"
                           r"((?:[A-ZÁÉÍÓÚÑ][\wáéíóúñ]+\s*){1,3})", re.IGNORECASE)


def enmascarar(texto: str, nombres: Iterable[str] = (), largo: int = LARGO_EXTRACTO) -> str:
    """Extracto sin correos, teléfonos (7+ dígitos) ni nombres: los nombres
    conocidos de la sesión y los que siguen a "me llamo", "soy"..."""
    limpio = " ".join((texto or "").split())
    limpio = _CORREO.sub("[CORREO]", limpio)
    from .engine.contacto_persona import es_numero_empresa  # N51 (B1): el de la empresa no es dato personal
    limpio = _TELEFONO.sub(lambda m: "[TELEFONO]" if len(re.sub(r"\D", "", m.group(0))) >= 7
                           and not es_numero_empresa(m.group(0)) else m.group(0), limpio)
    for nombre in nombres:
        for parte in sorted({p for p in (nombre or "").split() if len(p) >= 3}, key=len, reverse=True):
            limpio = re.sub(rf"\b{re.escape(parte)}\b", "[NOMBRE]", limpio, flags=re.IGNORECASE)
    limpio = _PRESENTACION.sub(lambda m: f"{m.group(1)} [NOMBRE] ", limpio).strip()
    limpio = re.sub(r"(\[NOMBRE\]\s*)+", "[NOMBRE] ", limpio).strip()
    return limpio if len(limpio) <= largo else limpio[:largo - 1].rstrip() + "…"


def nombres_de_sesion(sesion: ChatSession) -> list:
    nombres = [((sesion.intake_state or {}).get('datos') or {}).get('nombre') or '']
    nombres += [i.cliente_nombre for i in sesion.inquiries.all()]
    return [n for n in nombres if n]


def dato_del_turno(paso_antes: str, reintentos_antes: int, session: ChatSession, message: str) -> tuple:
    """(campo, rechazado) del mensaje del cliente en la toma de datos, o
    ('', False). Rechazado = el validador no lo aceptó: el paso no cambió y
    subieron los reintentos, o se saltó el campo tras los reintentos."""
    if not (paso_antes or '').startswith('contacto_') or (message or '').startswith('__'):
        return '', False
    campo = paso_antes[len('contacto_'):][:40]
    estado = session.intake_state or {}
    reintentos = int(estado.get('reintentos_campo_actual') or 0)
    if session.ultimo_paso == paso_antes:
        return campo, reintentos > reintentos_antes
    datos = estado.get('datos') or {}
    saltado = reintentos_antes > 0 and campo in datos and datos.get(campo) is None
    return campo, saltado


# ---------------------------------------------------------------------------
# Embudo y abandono
# ---------------------------------------------------------------------------
def conversaciones(rango: Rango):
    """Sesiones iniciadas en el rango con al menos un mensaje del cliente."""
    return (ChatSession.con_resultado_actual().filter(rango.filtro('created_at'))
            .annotate(n_cliente=Count('messages', filter=Q(messages__role='user')))
            .filter(n_cliente__gte=1))


def tiene_idea(sesion: ChatSession) -> bool:
    estado = sesion.intake_state or {}
    idea = estado.get('idea') or {}
    necesidad = estado.get('necesidad') or {}
    return bool(sesion.tiene_solicitud or estado.get('servicios_acumulados') or estado.get('arbol_resultado')
                or estado.get('arbol_categoria') or idea.get('texto') or idea.get('trabajo')
                or necesidad.get('texto') or estado.get('en_contacto') or estado.get('finalizada'))


def tiene_datos(sesion: ChatSession) -> bool:
    """Llegó a la toma de datos de la cotización (no cuenta el contacto 6C)."""
    estado = sesion.intake_state or {}
    paso = sesion.ultimo_paso or ''
    return bool(sesion.tiene_solicitud or estado.get('en_contacto') or estado.get('en_resumen')
                or estado.get('finalizada') or paso.startswith('contacto') or paso in ('resumen',
                                                                                        'solicitud_registrada'))


def embudo(rango: Rango, sesiones: Optional[list] = None) -> dict:
    from apps.agenda.models import Appointment
    sesiones = list(conversaciones(rango)) if sesiones is None else sesiones
    total = len(sesiones)
    con_idea = sum(1 for s in sesiones if tiene_idea(s))
    con_datos = sum(1 for s in sesiones if tiene_datos(s))
    ids = [s.pk for s in sesiones]
    solicitudes = sum(1 for s in sesiones if s.tiene_solicitud)
    visitas = (Appointment.objects.filter(proyecto_inquiry__session_id__in=ids,
                                          estado=Appointment.Estado.CONFIRMADA)
               .values('proyecto_inquiry__session_id').distinct().count())
    contactos = sum(1 for s in sesiones if s.resultado_actual == ChatSession.Resultado.CONTACTO)
    pasos = [('Conversaciones', total), ('Con idea', con_idea), ('Con datos', con_datos),
             ('Solicitudes de cotización', solicitudes), ('Visitas agendadas', visitas)]
    filas = []
    for i, (nombre, n) in enumerate(pasos):
        filas.append({'nombre': nombre, 'n': n, 'sobre_total': tasa(n, total),
                      'sobre_anterior': tasa(n, pasos[i - 1][1]) if i else None})
    return {'filas': filas, 'conversaciones': total, 'con_idea': con_idea, 'con_datos': con_datos,
            'solicitudes': solicitudes, 'visitas': visitas, 'contactos_directos': contactos,
            'tasa_solicitud': tasa(solicitudes, total), 'tasa_visita': tasa(visitas, solicitudes),
            'tasa_contacto': tasa(contactos, total)}


def abandono_por_paso(sesiones: list) -> dict:
    abandonadas = [s for s in sesiones if s.resultado_actual == ChatSession.Resultado.ABANDONADA]
    conteo: dict = {}
    for s in abandonadas:
        conteo.setdefault(s.ultimo_paso or 'inicio', []).append(s.pk)
    filas = sorted(({'paso': paso, 'etiqueta': etiqueta_ultimo_paso(paso), 'n': len(pks),
                     'porcentaje': tasa(len(pks), len(abandonadas)), 'sesiones': pks[:3]}
                    for paso, pks in conteo.items()), key=lambda f: (-f['n'], f['etiqueta']))
    return {'total': len(abandonadas), 'tasa': tasa(len(abandonadas), len(sesiones)), 'filas': filas}


# ---------------------------------------------------------------------------
# Respuestas: tiempos, origen, descartes y tokens
# ---------------------------------------------------------------------------
def respuestas(rango: Rango):
    return ChatMessage.objects.filter(rango.filtro('timestamp'), role='assistant')


def tiempos(rango: Rango) -> dict:
    filas = list(respuestas(rango).exclude(duracion_ms=None).values_list('origen', 'duracion_ms'))
    por_origen = []
    for valor, etiqueta in ChatMessage.Origen.choices:
        datos = [d for o, d in filas if o == valor]
        if datos:
            por_origen.append({'origen': valor, 'etiqueta': etiqueta, 'n': len(datos),
                               'p50': percentil(datos, 50), 'p95': percentil(datos, 95)})
    todos = [d for _, d in filas]
    return {'n': len(todos), 'p50': percentil(todos, 50), 'p95': percentil(todos, 95), 'por_origen': por_origen}


def origenes(rango: Rango) -> dict:
    qs = respuestas(rango)
    total = qs.count()
    c = qs.aggregate(
        modelo=Count('pk', filter=Q(origen__in=ORIGENES_MODELO)),
        reglas=Count('pk', filter=Q(origen__in=ORIGENES_REGLAS) | Q(origen='')),
        respaldo=Count('pk', filter=Q(origen=ChatMessage.Origen.RESPALDO)),
        excepciones=Count('pk', filter=Q(motivo_descarte=MOTIVO_EXCEPCION) | Q(motivo_descarte__startswith=MOTIVO_EXCEPCION + ':')),
        # Parte 4: turnos en que el modelo se omitió por el cortacircuitos (G27, B8: el
        # motivo puede traer proveedor y fase, «circuito_abierto:local:entendimiento»).
        circuito=Count('pk', filter=Q(motivo_descarte__startswith='circuito_abierto')),
    )
    descartes = qs.exclude(motivo_descarte='').exclude(motivo_descarte=MOTIVO_EXCEPCION).exclude(
        motivo_descarte__startswith=MOTIVO_EXCEPCION + ':')
    motivos = list(descartes.values('motivo_descarte').annotate(n=Count('pk')).order_by('-n', 'motivo_descarte'))
    tokens = qs.exclude(modelo_nube='').aggregate(
        llamadas=Count('pk'), contados=Sum('tokens_contados'), entrada=Sum('tokens_entrada'),
        salida=Sum('tokens_salida'), cache=Sum('tokens_cache'))
    dia = ConsumoNubeDia.objects.filter(fecha__gte=rango.desde, fecha__lte=rango.hasta).aggregate(
        llamadas=Sum('llamadas'), contados=Sum('tokens_contados'))
    n_descartes = descartes.count()
    return {
        'total': total, **c,
        'pct_modelo': tasa(c['modelo'], total), 'pct_reglas': tasa(c['reglas'], total),
        'pct_respaldo': tasa(c['respaldo'], total),
        'descartes': n_descartes, 'pct_descartes': tasa(n_descartes, total), 'motivos_descarte': motivos,
        'tokens': {k: v or 0 for k, v in tokens.items()},
        'tokens_dia': {k: v or 0 for k, v in dia.items()},
        'hay_nube': bool(tokens['llamadas'] or dia['llamadas']),
    }


def datos_rechazados(rango: Rango) -> list:
    filas = (ChatMessage.objects.filter(rango.filtro('timestamp'), role='user').exclude(campo_dato='')
             .values('campo_dato').annotate(n=Count('pk'), rechazados=Count('pk', filter=Q(dato_rechazado=True)))
             .order_by('campo_dato'))
    from .conversaciones import ETIQUETAS_CONTACTO
    return [{'campo': f['campo_dato'], 'etiqueta': ETIQUETAS_CONTACTO.get(f['campo_dato'], f['campo_dato']),
             'n': f['n'], 'rechazados': f['rechazados'], 'porcentaje': tasa(f['rechazados'], f['n'])}
            for f in filas]


# ---------------------------------------------------------------------------
# Gestión de solicitudes (EventoSolicitud)
# ---------------------------------------------------------------------------
def _horas(delta: timedelta) -> float:
    return round(delta.total_seconds() / 3600, 1)


def gestion(rango: Rango) -> dict:
    from apps.portal.models import ProjectInquiry
    from apps.requests_mgmt.models import EventoSolicitud
    T = EventoSolicitud.Tipo
    solicitudes = list(ProjectInquiry.objects.filter(rango.filtro('fecha_creacion')).prefetch_related('eventos'))
    revision, envio = [], []
    for s in solicitudes:
        eventos = sorted(s.eventos.all(), key=lambda e: e.fecha)
        creada = next((e.fecha for e in eventos if e.tipo == T.SOLICITUD_CREADA), s.fecha_creacion)
        revisada = next((e.fecha for e in eventos if e.tipo == T.REVISADA), None)
        enviada = next((e.fecha for e in eventos if e.tipo == T.COTIZACION_ENVIADA), None)
        if revisada:
            revision.append(_horas(revisada - creada))
        if enviada:
            envio.append(_horas(enviada - creada))
    return {
        'solicitudes': len(solicitudes),
        'revisadas': len(revision), 'sin_revisar': len(solicitudes) - len(revision),
        'horas_revision_mediana': round(median(revision), 1) if revision else None,
        'horas_revision_p95': percentil(revision, 95),
        'con_cotizacion': len(envio), 'sin_cotizacion': len(solicitudes) - len(envio),
        'horas_envio_mediana': round(median(envio), 1) if envio else None,
        'horas_envio_p95': percentil(envio, 95),
    }


# ---------------------------------------------------------------------------
# Quejas (sobre los MENSAJES del cliente)
# ---------------------------------------------------------------------------
def mensajes_queja(rango: Rango, tipo: str = '', nivel: str = ''):
    qs = ChatMessage.objects.filter(rango.filtro('timestamp'), role='user', es_queja=True)
    if tipo:
        qs = qs.filter(tipo_queja=tipo)
    if nivel:
        qs = qs.filter(nivel_queja=nivel)
    return qs


def _por_tipo(rango: Rango) -> dict:
    return dict(mensajes_queja(rango).values_list('tipo_queja').annotate(n=Count('pk'))
                .values_list('tipo_queja', 'n'))


def quejas(rango: Rango, conversaciones_n: Optional[int] = None, semanas_tendencia: int = 6) -> dict:
    conversaciones_n = conversaciones(rango).count() if conversaciones_n is None else conversaciones_n
    actual, anterior = _por_tipo(rango), _por_tipo(rango.anterior())
    total, total_ant = sum(actual.values()), sum(anterior.values())
    # Tendencia: las últimas semanas (o periodos del mismo largo) por tipo.
    periodos, r = [], rango
    for _ in range(semanas_tendencia):
        periodos.insert(0, (r, _por_tipo(r)))
        r = r.anterior()
    por_tipo = []
    for tipo in q.TIPOS:
        n, n_ant = actual.get(tipo, 0), anterior.get(tipo, 0)
        serie = [p.get(tipo, 0) for _, p in periodos]
        maximo = max(serie) or 1
        por_tipo.append({'tipo': tipo, 'etiqueta': q.ETIQUETAS[tipo], 'n': n, 'anterior': n_ant,
                         'porcentaje': tasa(n, total), 'variacion': variacion(n, n_ant),
                         'serie': [{'n': v, 'alto': round(v * 100 / maximo)} for v in serie]})
    niveles = dict(mensajes_queja(rango).values_list('nivel_queja').annotate(n=Count('pk'))
                   .values_list('nivel_queja', 'n'))
    return {'total': total, 'anterior': total_ant, 'variacion': variacion(total, total_ant),
            'por_100': tasa(total, conversaciones_n), 'por_tipo': por_tipo,
            'por_nivel': {n: niveles.get(n, 0) for n in q.NIVELES},
            'periodos': [p.etiqueta for p, _ in periodos]}


_ALERTA_DE_TIPO = {q.RECLAMO_EMPRESA: AlertaConversacion.Tipo.RECLAMO_EMPRESA,
                   q.QUIERE_PERSONA: AlertaConversacion.Tipo.PIDIO_PERSONA}


def filas_quejas(qs) -> list:
    """Filas de la tabla de quejas: fecha, tipo, extracto enmascarado,
    nivel, estado de la alerta (si la hay) y enlaces."""
    filas = []
    mensajes = list(qs.select_related('session').prefetch_related('session__alertas', 'session__inquiries'))
    for m in mensajes:
        sesion = m.session
        nombres = nombres_de_sesion(sesion)
        tipo_alerta = _ALERTA_DE_TIPO.get(m.tipo_queja, AlertaConversacion.Tipo.FRUSTRACION)
        alerta = next((a for a in sesion.alertas.all() if a.tipo == tipo_alerta), None)
        filas.append({
            'fecha': m.timestamp, 'tipo': m.tipo_queja, 'tipo_etiqueta': q.ETIQUETAS.get(m.tipo_queja, m.tipo_queja),
            'nivel': m.nivel_queja, 'extracto': enmascarar(m.display_content or m.content, nombres),
            'iniciales': ''.join(p[0] for p in (nombres[0].split() if nombres else [])[:2]).upper(),
            'estado': alerta.get_estado_display() if alerta else 'Sin alerta',
            'alerta_id': alerta.pk if alerta else None, 'sesion_id': sesion.pk,
        })
    return filas


def ultimas_quejas(rango: Rango, tipo: str = '', nivel: str = '', limite: int = 15) -> list:
    return filas_quejas(mensajes_queja(rango, tipo, nivel).order_by('-timestamp', '-pk')[:limite])


# ---------------------------------------------------------------------------
# Clientes
# ---------------------------------------------------------------------------
def distribucion(rango: Rango) -> dict:
    from apps.portal.models import ProjectInquiry
    qs = ProjectInquiry.objects.filter(rango.filtro('fecha_creacion'))
    total = qs.count()
    perfiles = dict(qs.values_list('perfil_cliente').annotate(n=Count('pk')).values_list('perfil_cliente', 'n'))
    prioridades = dict(qs.values_list('prioridad_estrategica').annotate(n=Count('pk'))
                       .values_list('prioridad_estrategica', 'n'))
    return {
        'total': total,
        'perfiles': [{'valor': v, 'etiqueta': e, 'n': perfiles.get(v, 0), 'porcentaje': tasa(perfiles.get(v, 0), total)}
                     for v, e in ProjectInquiry.PerfilCliente.choices],
        'prioridades': [{'valor': v, 'etiqueta': e, 'n': prioridades.get(v, 0),
                         'porcentaje': tasa(prioridades.get(v, 0), total)}
                        for v, e in ProjectInquiry.PrioridadEstrategica.choices],
    }


def pidieron_persona(sesiones: list) -> list:
    """Sesiones en las que el cliente pidió una persona (alerta o queja)."""
    ids = [s.pk for s in sesiones]
    por_alerta = set(AlertaConversacion.objects.filter(sesion_id__in=ids, tipo=AlertaConversacion.Tipo.PIDIO_PERSONA)
                     .values_list('sesion_id', flat=True))
    por_queja = set(ChatMessage.objects.filter(session_id__in=ids, role='user', tipo_queja=q.QUIERE_PERSONA)
                    .values_list('session_id', flat=True))
    por_capa = {s.pk for s in sesiones if (((s.intake_state or {}).get('capa') or {}).get('pidio_persona'))}
    return sorted(por_alerta | por_queja | por_capa)


# ---------------------------------------------------------------------------
# Series y comparaciones para los gráficos (docs/tablero_gestion.md, sección
# "Datos de los gráficos"). Mismas fuentes que las métricas de arriba.
# ---------------------------------------------------------------------------
DIAS_SEMANA = ('Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom')


def dias_del_rango(rango: Rango) -> list:
    return [rango.desde + timedelta(days=i) for i in range(rango.dias)]


def serie_diaria(rango: Rango, sesiones: Optional[list] = None) -> dict:
    """Por día local del rango: conversaciones (por día de inicio), las que
    terminaron en solicitud, las que pidieron una persona y las quejas (por
    día del mensaje). Cada serie suma lo mismo que su tarjeta."""
    sesiones = list(conversaciones(rango)) if sesiones is None else sesiones
    dias = dias_del_rango(rango)
    indice = {d: i for i, d in enumerate(dias)}
    vacia = lambda: [0] * len(dias)  # noqa: E731
    conv, sol, persona, quejas_dia = vacia(), vacia(), vacia(), vacia()
    con_persona = set(pidieron_persona(sesiones))
    for s in sesiones:
        i = indice.get(timezone.localtime(s.created_at).date())
        if i is None:
            continue
        conv[i] += 1
        sol[i] += 1 if s.tiene_solicitud else 0
        persona[i] += 1 if s.pk in con_persona else 0
    for momento in mensajes_queja(rango).values_list('timestamp', flat=True):
        i = indice.get(timezone.localtime(momento).date())
        if i is not None:
            quejas_dia[i] += 1
    return {'dias': dias, 'conversaciones': conv, 'solicitudes': sol, 'persona': persona, 'quejas': quejas_dia}


def matriz_dia_hora(rango: Rango) -> dict:
    """Mensajes del cliente por día de la semana (lunes = 0) y hora local."""
    matriz = [[0] * 24 for _ in range(7)]
    for momento in ChatMessage.objects.filter(rango.filtro('timestamp'), role='user').values_list('timestamp',
                                                                                                    flat=True):
        local = timezone.localtime(momento)
        matriz[local.weekday()][local.hour] += 1
    total = sum(sum(f) for f in matriz)
    pico = None
    if total:
        dia, hora = max(((d, h) for d in range(7) for h in range(24)), key=lambda x: (matriz[x[0]][x[1]], -x[0], -x[1]))
        pico = {'dia': DIAS_SEMANA[dia], 'hora': hora, 'n': matriz[dia][hora]}
    return {'matriz': matriz, 'filas': list(DIAS_SEMANA), 'columnas': [f'{h}h' for h in range(24)],
            'total': total, 'pico': pico}


def comparar(actual, anterior, menor_es_mejor: bool = False, neutro: bool = False) -> dict:
    """Valor frente al periodo anterior: variación %, dirección y si el
    cambio es bueno (tono). Sin dato en un lado: sin dirección."""
    if actual is None or anterior is None:
        direccion = None
    else:
        direccion = 'sube' if actual > anterior else 'baja' if actual < anterior else 'igual'
    if neutro or direccion in (None, 'igual'):
        tono = 'neutra'
    else:
        tono = 'buena' if (direccion == 'baja') == menor_es_mejor else 'mala'
    return {'valor': actual, 'anterior': anterior, 'direccion': direccion, 'tono': tono,
            'variacion': variacion(actual or 0, anterior or 0) if direccion else None,
            'diferencia': round(actual - anterior, 1) if direccion else None}


def kpis(actual: dict, anterior: dict) -> dict:
    """Indicadores de las tarjetas, cada uno con su comparación."""
    def par(f):
        return f(actual), f(anterior)
    definiciones = {
        'conversaciones': (lambda m: m['embudo']['conversaciones'], False, False),
        'solicitudes': (lambda m: m['embudo']['solicitudes'], False, False),
        'tasa_solicitud': (lambda m: m['embudo']['tasa_solicitud'], False, False),
        'quejas': (lambda m: m['quejas']['total'], True, False),
        'persona': (lambda m: m['persona']['n'], True, False),
        'abandonos': (lambda m: m['abandono']['total'], True, False),
        'tasa_abandono': (lambda m: m['abandono']['tasa'], True, False),
        'p50': (lambda m: m['tiempos']['p50'], True, False),
        'p95': (lambda m: m['tiempos']['p95'], True, False),
        'respaldo': (lambda m: m['origenes']['respaldo'], True, False),
        'contactos': (lambda m: m['embudo']['contactos_directos'], False, True),
        'horas_revision': (lambda m: m['gestion']['horas_revision_mediana'], True, False),
        'horas_envio': (lambda m: m['gestion']['horas_envio_mediana'], True, False),
    }
    return {clave: comparar(*par(f), menor_es_mejor=menor, neutro=neutro)
            for clave, (f, menor, neutro) in definiciones.items()}


def respuestas_por_origen(rango: Rango) -> dict:
    """Respuestas del asistente por origen guardado (None y '' juntos)."""
    conteo = {}
    for origen, n in respuestas(rango).values_list('origen').annotate(n=Count('pk')).values_list('origen', 'n'):
        conteo[origen or ''] = conteo.get(origen or '', 0) + n
    return conteo


def consumo_nube(rango: Rango) -> dict:
    """Tokens contados de la nube frente al cupo diario: promedio de los días
    con consumo y el día de más consumo, como % de la suma de los cupos
    diarios (tpd) de los modelos usados en el rango. Solo lee la base."""
    from .engine import presupuesto_nube as pn
    filas = list(ConsumoNubeDia.objects.filter(fecha__gte=rango.desde, fecha__lte=rango.hasta)
                 .values('fecha').annotate(contados=Sum('tokens_contados'), llamadas=Sum('llamadas'))
                 .order_by('fecha'))
    usados = [f for f in filas if f['contados'] or f['llamadas']]
    modelos = sorted(set(ConsumoNubeDia.objects.filter(fecha__gte=rango.desde, fecha__lte=rango.hasta)
                         .values_list('modelo', flat=True))) or pn.modelos()
    cupo = sum(pn.limites(m).tpd for m in modelos)
    promedio = round(sum(f['contados'] or 0 for f in usados) / len(usados)) if usados else 0
    pico = max((f['contados'] or 0 for f in usados), default=0)
    return {'dias_con_consumo': len(usados), 'promedio_dia': promedio, 'pico_dia': pico, 'cupo_dia': cupo,
            'pct_promedio': tasa(promedio, cupo) if usados else None, 'pct_pico': tasa(pico, cupo) if usados else None}


# ---------------------------------------------------------------------------
# Todo junto
# ---------------------------------------------------------------------------
def calcular(rango: Rango) -> dict:
    sesiones = list(conversaciones(rango))
    e = embudo(rango, sesiones)
    persona = pidieron_persona(sesiones)
    return {
        'rango': rango,
        'embudo': e,
        'abandono': abandono_por_paso(sesiones),
        'tiempos': tiempos(rango),
        'origenes': origenes(rango),
        'datos_rechazados': datos_rechazados(rango),
        'gestion': gestion(rango),
        'quejas': quejas(rango, e['conversaciones']),
        'distribucion': distribucion(rango),
        'persona': {'n': len(persona), 'porcentaje': tasa(len(persona), e['conversaciones']),
                    'sesiones': persona[:3]},
    }


def resumen_comparado(actual: dict, anterior: dict) -> list:
    """Indicadores principales frente al periodo anterior (para el informe)."""
    def fila(nombre, a, b, menor_es_mejor=False):
        return {'nombre': nombre, 'actual': a, 'anterior': b,
                'variacion': variacion(a or 0, b or 0) if a is not None and b is not None else None,
                'menor_es_mejor': menor_es_mejor}
    return [
        fila('Conversaciones', actual['embudo']['conversaciones'], anterior['embudo']['conversaciones']),
        fila('Solicitudes de cotización', actual['embudo']['solicitudes'], anterior['embudo']['solicitudes']),
        fila('Visitas agendadas', actual['embudo']['visitas'], anterior['embudo']['visitas']),
        fila('Contactos directos', actual['embudo']['contactos_directos'], anterior['embudo']['contactos_directos']),
        fila('Abandonos', actual['abandono']['total'], anterior['abandono']['total'], True),
        fila('Quejas', actual['quejas']['total'], anterior['quejas']['total'], True),
        fila('Tiempo p95 (ms)', actual['tiempos']['p95'], anterior['tiempos']['p95'], True),
        fila('Respuestas de respaldo', actual['origenes']['respaldo'], anterior['origenes']['respaldo'], True),
    ]


def numeros_sin_datos_personales(m: dict) -> dict:
    """Solo cifras (para el resumen con IA): sin textos de clientes."""
    return {
        'periodo': m['rango'].etiqueta,
        'embudo': {k: v for k, v in m['embudo'].items() if k != 'filas'},
        'abandono_por_paso': [{'paso': f['etiqueta'], 'n': f['n'], 'porcentaje': f['porcentaje']}
                              for f in m['abandono']['filas']],
        'tiempos_ms': {'p50': m['tiempos']['p50'], 'p95': m['tiempos']['p95']},
        'origenes': {k: m['origenes'][k] for k in ('total', 'modelo', 'reglas', 'respaldo', 'pct_respaldo',
                                                   'descartes', 'pct_descartes')},
        'gestion': m['gestion'],
        'quejas': {'total': m['quejas']['total'], 'por_100': m['quejas']['por_100'],
                   'variacion': m['quejas']['variacion'],
                   'por_tipo': {f['tipo']: f['n'] for f in m['quejas']['por_tipo'] if f['n']}},
        'pidieron_persona_pct': m['persona']['porcentaje'],
    }
