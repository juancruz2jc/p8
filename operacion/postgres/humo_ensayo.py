# =============================================================================
# GUÍA DE MANTENIMIENTO — operacion/postgres/humo_ensayo.py  (N53, Fase 3)
# -----------------------------------------------------------------------------
# Prueba de humo del ENSAYO de producción. La corre humo_ensayo.ps1, que deja
# Waitress con los ajustes de producción (config.settings.ensayo_produccion:
# sin correos, media/ aparte) sobre p8_produccion_ensayo con el rol
# p8_app_prod, en 127.0.0.1:<puerto> (nunca 8765 ni 8766).
# HTTP real (cookies y CSRF a mano, con X-Forwarded-Proto: https como
# cloudflared). Recorre: portal, HTTPS, chat por reglas hasta la cita,
# encuesta, panel (sesión temporal de un Administrador Principal), APU,
# cotización con número (select_for_update) y PDF, CSV de encuestas.
# Datos ficticios (Ana Ensayo). No imprime claves, cookies ni datos de clientes.
# El reporte JSON (solo nombres de comprobaciones y resultados) va a
# ..\respaldos\migracion_postgres.
# Uso: python operacion/postgres/humo_ensayo.py --url http://127.0.0.1:8767
# =============================================================================
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from http.cookies import SimpleCookie
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROYECTO))

import django  # noqa: E402

django.setup()
from django.conf import settings  # noqa: E402
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY  # noqa: E402
from django.contrib.auth.models import User  # noqa: E402
from django.contrib.sessions.backends.db import SessionStore  # noqa: E402
from django.db import connection  # noqa: E402

BASE_ENSAYO = 'p8_produccion_ensayo'
NOMBRE = 'Ana Ensayo'
PASOS = ['Quiero pintar la sala', 'Paredes por dentro', 'Solo pintura, dos manos', '40 metros cuadrados',
         'Solo mano de obra', 'Seguir con la cotización', 'Ir a la cotización', 'Acepto',
         'ubicacion:2.4448,-76.6147', 'Sí, es correcto', 'Urbana', 'casa azul frente a la cancha', '2 meses',
         NOMBRE, '3001112233', 'ana.ensayo@ejemplo.com', 'Mi casa o apartamento', 'Confirmar mis datos',
         '<VISITA>']


class SinRedireccion(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Humo:
    def __init__(self, url: str):
        self.url = url.rstrip('/')
        self.cookies = {}
        self.resultados = []
        self.abridor = urllib.request.build_opener(SinRedireccion)

    def ok(self, nombre, condicion, detalle=''):
        self.resultados.append({'comprobacion': nombre, 'ok': bool(condicion), 'detalle': detalle})
        print(f"[{'OK' if condicion else 'FALLA'}] {nombre} {detalle}")

    def pedir(self, metodo, ruta, datos=None, json_=None, cabeceras=None, https=True):
        cab = {'Referer': self.url.replace('http://', 'https://') + '/',
               'X-CSRFToken': self.cookies.get(settings.CSRF_COOKIE_NAME, ''), **(cabeceras or {})}
        if https:
            cab['X-Forwarded-Proto'] = 'https'
        if self.cookies:
            cab['Cookie'] = '; '.join(f'{k}={v}' for k, v in self.cookies.items())
        cuerpo = None
        if json_ is not None:
            cuerpo = json.dumps(json_).encode()
            cab['Content-Type'] = 'application/json'
        elif datos is not None:
            cuerpo = urllib.parse.urlencode({'csrfmiddlewaretoken': self.cookies.get(settings.CSRF_COOKIE_NAME, ''),
                                             **datos}).encode()
            cab['Content-Type'] = 'application/x-www-form-urlencoded'
        for intento in range(4):
            req = urllib.request.Request(self.url + ruta, data=cuerpo, method=metodo, headers=cab)
            try:
                r = self.abridor.open(req, timeout=120)
                estado, encabezados, contenido = r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                estado, encabezados, contenido = e.code, e.headers, e.read()
            # Las cookies son "Secure": el tarro de urllib no las mandaría por http://.
            for valor in encabezados.get_all('Set-Cookie') or []:
                for nombre, morsel in SimpleCookie(valor).items():
                    self.cookies[nombre] = morsel.value
            if estado != 429 or intento == 3:
                return estado, encabezados, contenido
            espera = int(encabezados.get('Retry-After') or 20)
            print(f'   (límite de mensajes: espero {espera} s)')
            time.sleep(espera)
        return estado, encabezados, contenido


def correr(h: Humo) -> dict:
    datos = {'base': connection.settings_dict['NAME'], 'usuario': connection.settings_dict['USER']}

    # 1. Portal y HTTPS
    for ruta in ('/', '/servicios/', '/proyectos/', '/contacto/', '/politica-privacidad/'):
        s, _h, _b = h.pedir('GET', ruta)
        h.ok(f'GET {ruta}', s == 200, f'HTTP {s}')
    s, cab, _b = h.pedir('GET', '/politica-privacidad/', https=False)
    h.ok('Sin X-Forwarded-Proto redirige a HTTPS', s == 301 and (cab.get('Location') or '').startswith('https://'),
         f'HTTP {s}')
    s, cab, _b = h.pedir('GET', '/politica-privacidad/')
    h.ok('HSTS presente', 'max-age=' in (cab.get('Strict-Transport-Security') or ''))

    # 2. Chat por reglas hasta la cita
    estado = {'sid': None, 'opciones': [], 'selector': None, 'turnos': []}

    def di(texto):
        valor = texto
        if texto == '<VISITA>':
            valor = next((o['value'] for g in (estado['selector'] or {}).get('groups') or []
                          for o in (g.get('options') or g.get('opciones') or []) if o.get('value')),
                         'Ninguno me sirve')
        else:
            valor = next((o.get('value') for o in estado['opciones'] if (o.get('label') or '').strip() == texto), texto)
        cuerpo = {'message': valor, **({'session_id': estado['sid']} if estado['sid'] else {})}
        s, _c, b = h.pedir('POST', '/chatbot/api/mensaje/', json_=cuerpo)
        d = json.loads(b) if s == 200 else {}
        estado['sid'] = d.get('session_id') or estado['sid']
        estado['opciones'], estado['selector'] = d.get('options') or [], d.get('selector')
        estado['turnos'].append((s, d.get('encuesta')))
        print(f'   turno {len(estado["turnos"]):>2}: HTTP {s}')

    for paso in PASOS:
        di(paso)
    h.ok('Chat: todos los turnos HTTP 200', all(t[0] == 200 for t in estado['turnos']),
         f'{len(estado["turnos"])} turnos')
    from apps.agenda.models import Appointment
    from apps.chatbot.models import ChatSession, EncuestaSatisfaccion
    from apps.portal.models import ProjectInquiry
    sesion = ChatSession.objects.get(session_id=estado['sid'])
    inquiry = ProjectInquiry.objects.filter(session=sesion).first()
    h.ok('Chat: solicitud creada', inquiry is not None, f'#{inquiry.pk}' if inquiry else '')
    cita = Appointment.objects.filter(proyecto_inquiry=inquiry).first() if inquiry else None
    h.ok('Chat: cita creada con la franja elegida', cita is not None and cita.fecha_hora is not None)
    datos.update({'sesion_chat': sesion.pk, 'solicitud': getattr(inquiry, 'pk', None), 'cita': getattr(cita, 'pk', None)})

    # 3. Cierre y encuesta
    for _ in range(3):
        if any(t[1] for t in estado['turnos']):
            break
        boton = next((o.get('label') for o in estado['opciones']
                      if (o.get('label') or '').lower().startswith(('no', 'eso es todo'))), None)
        di(boton or 'No, eso es todo, gracias')
    momento = next((t[1]['momento'] for t in estado['turnos'] if t[1]), None)
    h.ok('Chat: se ofrece la encuesta al cerrar', momento is not None, f'momento={momento}')
    s, _c, _b = h.pedir('POST', '/chatbot/api/encuesta/', json_={
        'session_id': estado['sid'], 'calificacion': 9, 'recomendaria': 'si',
        'observaciones': 'Ensayo N53: ñandú, tildes áéíóú 👍', 'momento': momento or 'cierre'})
    h.ok('Encuesta: guardada', s == 201, f'HTTP {s}')
    enc = EncuestaSatisfaccion.objects.filter(sesion=sesion).first()
    h.ok('Encuesta: ñ, tildes y emoji intactos', enc is not None and '👍' in enc.observaciones and 'ñandú' in enc.observaciones)

    # 4. Panel con una sesión temporal de un Administrador Principal
    admin = User.objects.filter(is_active=True, groups__name='Administrador Principal').order_by('pk').first()
    h.ok('Panel: hay un Administrador Principal activo', admin is not None)
    if admin is None or inquiry is None:
        return datos
    tmp = SessionStore()
    tmp[SESSION_KEY] = str(admin.pk)
    tmp[BACKEND_SESSION_KEY] = settings.AUTHENTICATION_BACKENDS[0]
    tmp[HASH_SESSION_KEY] = admin.get_session_auth_hash()
    tmp.create()
    h.cookies[settings.SESSION_COOKIE_NAME] = tmp.session_key
    try:
        for ruta in ('/admin-p8/', '/admin-p8/solicitudes/', f'/admin-p8/solicitudes/{inquiry.pk}/',
                     '/admin-p8/tablero/', '/admin-p8/conversaciones/', '/admin-p8/agenda/', '/admin-p8/apu/',
                     '/admin-p8/cotizaciones/', '/admin-p8/encuestas/'):
            s, _c, _b = h.pedir('GET', ruta)
            h.ok(f'Panel GET {ruta}', s == 200, f'HTTP {s}')
        s, _c, b = h.pedir('GET', '/admin-p8/solicitudes/?q=' + urllib.parse.quote_plus(NOMBRE))
        h.ok('Panel: la búsqueda encuentra la solicitud nueva', s == 200 and NOMBRE.encode() in b)
        from apps.apu.models import APU
        from apps.catalog.models import CatalogItem
        from apps.quotations.models import Quotation, SequenceCounter
        antes = set(APU.objects.values_list('pk', flat=True))
        s, _c, _b = h.pedir('POST', f'/admin-p8/apu/nuevo/?solicitud={inquiry.pk}',
                            datos={'solicitud': inquiry.pk, 'nombre_proyecto': 'Pintura sala — ensayo N53',
                                   'cliente_nombre': NOMBRE, 'cliente_telefono': '3001112233'})
        nuevo = APU.objects.exclude(pk__in=antes).order_by('-pk').first()
        h.ok('APU: creado desde la solicitud', s in (302, 303) and nuevo is not None, f'HTTP {s}')
        if nuevo is None:
            return datos
        datos['apu'] = nuevo.pk
        item = CatalogItem.objects.filter(activo=True).order_by('pk').first() if hasattr(CatalogItem, 'activo') \
            else CatalogItem.objects.order_by('pk').first()
        s, _c, _b = h.pedir('POST', f'/admin-p8/apu/{nuevo.pk}/items/agregar-catalogo/',
                            datos={'catalog_item': item.pk, 'cantidad': '12.5'}, cabeceras={'HX-Request': 'true'})
        h.ok('APU: línea del catálogo (cantidad decimal)', s == 200 and nuevo.items.count() == 1, f'HTTP {s}')
        s, _c, _b = h.pedir('GET', f'/admin-p8/apu/{nuevo.pk}/')
        h.ok('APU: detalle', s == 200, f'HTTP {s}')
        contador_antes = {c.anio: c.ultimo_numero for c in SequenceCounter.objects.all()}
        s, _c, _b = h.pedir('POST', f'/admin-p8/apu/{nuevo.pk}/enviar-cotizacion/',
                            datos={'accion': 'revisar', 'cliente_email': 'ana.ensayo@ejemplo.com'})
        q = Quotation.objects.filter(apu=nuevo).first()
        h.ok('Cotización: generada con número', s in (302, 303) and q is not None,
             f'HTTP {s} {getattr(q, "numero_cotizacion", "-")}')
        if q:
            anio = int(q.numero_cotizacion.split('-')[1])
            despues = SequenceCounter.objects.filter(anio=anio).first()
            previo = contador_antes.get(anio, 0)
            h.ok('Cotización: el contador sigue al de producción (+1)',
                 despues is not None and despues.ultimo_numero == previo + 1,
                 f'{anio}: {previo} -> {getattr(despues, "ultimo_numero", "-")}')
            datos['cotizacion'] = q.numero_cotizacion
            s, c, b = h.pedir('GET', f'/admin-p8/cotizaciones/{q.pk}/pdf/')
            h.ok('Cotización: PDF', s == 200 and b[:4] == b'%PDF', f'HTTP {s} {len(b)} bytes')
            pdf = Path(settings.MEDIA_ROOT) / q.pdf_file.name if q.pdf_file else None
            h.ok('Cotización: el PDF quedó en la carpeta del ensayo, no en media/',
                 pdf is not None and pdf.exists() and Path(settings.MEDIA_ROOT).resolve() != (PROYECTO / 'media').resolve())
        s, c, b = h.pedir('GET', '/admin-p8/encuestas.csv')
        texto = b.decode('utf-8-sig', errors='replace')
        h.ok('Encuestas CSV', s == 200 and 'ñandú' in texto and '👍' in texto, f'HTTP {s}')
        s, _c, _b = h.pedir('GET', '/admin-p8/tablero/quejas.csv')
        h.ok('Tablero: quejas CSV', s == 200, f'HTTP {s}')
    finally:
        tmp.delete()
        h.ok('Sesión temporal del panel borrada', not SessionStore().exists(tmp.session_key))
    return datos


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument('--url', required=True)
    a = p.parse_args()
    puerto = urllib.parse.urlparse(a.url).port
    if puerto in (8765, 8766):
        print('El ensayo no usa los puertos 8765 ni 8766.')
        return 2
    if connection.vendor != 'postgresql' or connection.settings_dict['NAME'] != BASE_ENSAYO:
        print(f'Base equivocada: este script solo corre sobre {BASE_ENSAYO}.')
        return 2
    h = Humo(a.url)
    inicio = datetime.now()
    try:
        datos = correr(h)
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        h.ok('Sin errores inesperados', False, type(exc).__name__)
        datos = {}
    fallas = [r for r in h.resultados if not r['ok']]
    reporte = {'fecha': inicio.isoformat(timespec='seconds'), 'url': a.url, 'ajustes': settings.SETTINGS_MODULE,
               'filas_del_ensayo': datos, 'total': len(h.resultados), 'fallas': len(fallas),
               'comprobaciones': h.resultados}
    carpeta = PROYECTO.parent / 'respaldos' / 'migracion_postgres'
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f'humo_ensayo_{inicio:%Y%m%d-%H%M%S}{"_FALLO" if fallas else ""}.json'
    ruta.write_text(json.dumps(reporte, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'\n{len(h.resultados) - len(fallas)}/{len(h.resultados)} comprobaciones OK. Reporte: {ruta}')
    return 1 if fallas else 0


if __name__ == '__main__':
    sys.exit(main())
