# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/geocodificador.py
# -----------------------------------------------------------------------------
# Dirección aproximada a partir del punto del mapa (Nominatim/OpenStreetMap).
# Se elige con GEOCODER en .env (nominatim | ninguno) y exige GEOCODER_CONTACTO.
# Si cambias de proveedor, respeta la interfaz: callable(lat, lng) -> dict.
# N53: la dirección se devuelve entera; si no cabe, se recorta con «…» y
# registro al guardar la solicitud (apps/core/utils.recortar_a_max_length).
# =============================================================================
"""
geocodificador.py
=================
Geocodificación inversa (coordenadas -> dirección aproximada y municipio),
SOLO desde el servidor y con interfaz intercambiable:

    GEOCODER=nominatim  (por defecto)   GEOCODER=ninguno

Nominatim (https://operations.osmfoundation.org/policies/nominatim/):
    - máx. 1 petición/s sumando todos los usuarios: el sitio corre en un solo
      proceso (waitress con hilos), así que basta un lock de proceso;
    - User-Agent propio con contacto (GEOCODER_CONTACTO); sin contacto no se
      llama al servicio;
    - caché de resultados (coordenadas redondeadas a ~1 m);
    - sin autocompletado: solo una consulta cuando el cliente confirma el punto;
    - se envían solo las coordenadas (y el idioma/formato de respuesta);
    - atribución "© OpenStreetMap" donde se muestra la dirección.
Timeout 5 s; si falla, devuelve None y el flujo continúa (el municipio se
estima con el centro poblado más cercano, ver rules/ubicacion.py).
"""

import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from typing import Optional

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

URL_NOMINATIM = "https://nominatim.openstreetmap.org/reverse"
TIMEOUT_S = 5
INTERVALO_MIN_S = 1.0
CACHE_SEGUNDOS = 60 * 60 * 24 * 30
ATRIBUCION = "datos © OpenStreetMap"

# Claves de `address` de Nominatim que pueden traer el municipio, en orden.
_CLAVES_MUNICIPIO = ("municipality", "city", "town", "village", "county")


class SinGeocodificador:
    def __call__(self, lat: float, lng: float) -> Optional[dict]:
        return None


class Nominatim:
    """callable(lat, lng) -> {"direccion", "nombres_municipio", "departamento"} | None"""

    _lock = threading.Lock()
    _ultima = 0.0

    def __init__(self, contacto: str, url: str = URL_NOMINATIM, timeout: float = TIMEOUT_S):
        self.user_agent = f"p8-chatbot/1.0 (+{contacto})"
        self.url = url
        self.timeout = timeout

    def __call__(self, lat: float, lng: float) -> Optional[dict]:
        clave = f"geo:nominatim:{lat:.5f},{lng:.5f}"
        en_cache = cache.get(clave)
        if en_cache is not None:
            return en_cache or None
        inicio, motivo, resultado = time.monotonic(), "ok", None
        try:
            datos = self._pedir(lat, lng)
            resultado = self._interpretar(datos)
            cache.set(clave, resultado or {}, CACHE_SEGUNDOS)
        except Exception as exc:  # timeout, red, JSON roto: el flujo sigue
            motivo = type(exc).__name__
        # Sin coordenadas ni dirección en el log (datos del cliente).
        logger.info("geocodificador=nominatim motivo=%s duracion_ms=%d",
                    motivo, int((time.monotonic() - inicio) * 1000))
        return resultado

    def _pedir(self, lat: float, lng: float) -> dict:
        consulta = urllib.parse.urlencode({
            "format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lng:.6f}",
            "zoom": 18, "addressdetails": 1, "accept-language": "es",
        })
        peticion = urllib.request.Request(f"{self.url}?{consulta}", headers={"User-Agent": self.user_agent})
        with Nominatim._lock:  # serializa y espacia: 1 petición/s en todo el proceso
            espera = INTERVALO_MIN_S - (time.monotonic() - Nominatim._ultima)
            if espera > 0:
                time.sleep(espera)
            try:
                with urllib.request.urlopen(peticion, timeout=self.timeout) as respuesta:
                    return json.loads(respuesta.read().decode("utf-8"))
            finally:
                Nominatim._ultima = time.monotonic()

    @staticmethod
    def _interpretar(datos: dict) -> Optional[dict]:
        if not isinstance(datos, dict) or "error" in datos:
            return None
        direccion = datos.get("address") or {}
        if direccion.get("country_code") not in (None, "co"):
            # p8 solo trabaja en Colombia: el paso del mapa rechaza el punto.
            return {"fuera_de_colombia": True}
        return {
            # N53: entera; si pasa de 255 se recorta con «…» y registro al guardar la solicitud.
            "direccion": datos.get("display_name") or "",
            "nombres_municipio": [direccion.get(k) for k in _CLAVES_MUNICIPIO if direccion.get(k)],
            "departamento": direccion.get("state") or "",
        }


def obtener_geocodificador():
    """Según settings.GEOCODER. Nominatim sin contacto configurado no se usa."""
    tipo = (getattr(settings, "GEOCODER", "nominatim") or "ninguno").lower()
    if tipo == "nominatim":
        contacto = getattr(settings, "GEOCODER_CONTACTO", "")
        if contacto:
            return Nominatim(contacto)
        logger.warning("GEOCODER=nominatim sin GEOCODER_CONTACTO: no se usará el geocodificador.")
    return SinGeocodificador()
