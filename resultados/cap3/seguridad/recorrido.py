"""Recorrido dinámico mínimo contra el servidor local (127.0.0.1:8010)."""
import json
import re
import sys
import time
from pathlib import Path

import requests

BASE = "http://127.0.0.1:8010"
HTTPS = {"X-Forwarded-Proto": "https"}  # lo que añade el túnel delante de Waitress
CLAVES = json.loads(Path(sys.argv[1]).read_text())
salida = []


def log(*a):
    linea = " ".join(str(x) for x in a)
    salida.append(linea)
    print(linea)


def get(ruta, cookies=None, extra=None, **kw):
    h = {**HTTPS, **(extra or {})}
    return requests.get(BASE + ruta, headers=h, cookies=cookies, allow_redirects=False, timeout=30, **kw)


def post(ruta, cookies=None, extra=None, **kw):
    h = {**HTTPS, "Origin": "https://127.0.0.1:8010", "Referer": "https://127.0.0.1:8010" + ruta, **(extra or {})}
    return requests.post(BASE + ruta, headers=h, cookies=cookies, allow_redirects=False, timeout=60, **kw)


def set_cookies(r):
    return r.raw.headers.getlist("Set-Cookie") if hasattr(r.raw.headers, "getlist") else []


def jar(r, previo=None):
    c = dict(previo or {})
    for sc in set_cookies(r):
        nombre, valor = sc.split(";", 1)[0].split("=", 1)
        c[nombre.strip()] = valor.strip()
    return c


def atributos(sc):
    partes = [p.strip() for p in sc.split(";")]
    nombre = partes[0].split("=", 1)[0]
    attrs = {p.split("=")[0].lower(): (p.split("=", 1)[1] if "=" in p else True) for p in partes[1:]}
    return nombre, {"Secure": "secure" in attrs, "HttpOnly": "httponly" in attrs,
                    "SameSite": attrs.get("samesite", "—"), "Max-Age": attrs.get("max-age", "—")}


def login(usuario, clave):
    r = get("/admin-p8/login/")
    c = jar(r)
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', r.text).group(1)
    r2 = post("/admin-p8/login/", cookies=c, data={"username": usuario, "password": clave,
                                                     "csrfmiddlewaretoken": token})
    return r2, jar(r2, c)


ENC = ["Strict-Transport-Security", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy",
       "Permissions-Policy", "Cross-Origin-Opener-Policy", "Content-Security-Policy", "Server"]

log("## 1. HTTP sin túnel")
r = requests.get(BASE + "/", allow_redirects=False, timeout=30)
log("GET / sin X-Forwarded-Proto ->", r.status_code, r.headers.get("Location"))

log("## 2. Encabezados")
for ruta in ("/", "/proyectos/", "/chatbot/", "/admin-p8/login/", "/no-existe-xyz/"):
    r = get(ruta)
    log(ruta, r.status_code, {k: r.headers.get(k, "AUSENTE") for k in ENC})
r = get("/no-existe-xyz/")
log("404 con traza o 'Traceback':", "Traceback" in r.text or "DEBUG = True" in r.text)
r = get("/", extra={"Host": "malicioso.example"})
log("Host ajeno ->", r.status_code)

log("## 3. Cookies")
r = get("/admin-p8/login/")
for sc in set_cookies(r):
    log("login GET:", atributos(sc))
r = post("/chatbot/api/sesion/nueva/", json={})
log("sesion nueva ->", r.status_code, [atributos(sc) for sc in set_cookies(r)])
r2, c_asesor = login("prueba_asesor", CLAVES["prueba_asesor"])
log("login asesor ->", r2.status_code, r2.headers.get("Location"))
for sc in set_cookies(r2):
    log("login POST:", atributos(sc))

log("## 4. Vistas protegidas sin sesión")
for ruta in ("/admin-p8/", "/admin-p8/conversaciones/", "/admin-p8/catalogo/", "/admin-p8/parametros-costo/",
             "/admin-p8/agenda/", "/admin/", "/api/schema/", "/api/docs/swagger/"):
    r = get(ruta)
    log("anónimo", ruta, "->", r.status_code, r.headers.get("Location", ""))

log("## 5. Rol sin permiso")
r2, c_experto = login("prueba_experto", CLAVES["prueba_experto"])
log("login experto ->", r2.status_code)
casos = [("asesor", c_asesor, "/admin-p8/conversaciones/"),  # control: permitido
         ("asesor", c_asesor, "/admin-p8/catalogo/"),
         ("asesor", c_asesor, "/admin-p8/parametros-costo/"),
         ("experto", c_experto, "/admin-p8/catalogo/"),       # control: permitido
         ("experto", c_experto, "/admin-p8/conversaciones/"),
         ("experto", c_experto, "/admin-p8/agenda/"),
         ("asesor", c_asesor, "/admin/"),
         ("asesor", c_asesor, "/api/schema/")]
for rol, c, ruta in casos:
    r = get(ruta, cookies=c)
    log(rol, ruta, "->", r.status_code, r.headers.get("Location", ""))

log("## 6. Endpoint del chat")
r = post("/chatbot/api/mensaje/", data="hola", extra={"Content-Type": "text/plain"})
log("text/plain ->", r.status_code, r.text[:120])
r = post("/chatbot/api/mensaje/", data=b"message=hola", extra={"Content-Type": "application/x-www-form-urlencoded"})
log("form-urlencoded ->", r.status_code, r.text[:120])
grande = json.dumps({"message": "a" * 20000})
r = post("/chatbot/api/mensaje/", data=grande, extra={"Content-Type": "application/json"})
log("JSON de", len(grande), "bytes ->", r.status_code, r.text[:120])
r = post("/chatbot/api/mensaje/", json={"message": "a" * 601})
log("mensaje de 601 caracteres ->", r.status_code, r.text[:120])
r = post("/chatbot/api/mensaje/", json={"message": "<script>alert(1)</script>"})
log("mensaje con <script> ->", r.status_code, "eco crudo:", "<script>alert(1)</script>" in r.text)
r = post("/chatbot/api/mensaje/", data="{no es json", extra={"Content-Type": "application/json"})
log("JSON inválido ->", r.status_code, r.text[:120], "| traza:", "Traceback" in r.text)

log("## 7. CSRF")
r = post("/admin-p8/login/", data={"username": "x", "password": "y"})
log("login sin token ->", r.status_code)
r = post("/chatbot/api/encuesta/", json={"puntaje": 5})
log("encuesta sin token ->", r.status_code)

log("## 8. Bloqueo por intentos fallidos")
for i in range(1, 6):
    r2, _ = login("prueba_bloqueo", "clave-incorrecta")
    log("intento fallido", i, "->", r2.status_code)
r2, _ = login("prueba_bloqueo", CLAVES["prueba_bloqueo"])
log("clave correcta tras 5 fallos ->", r2.status_code, r2.headers.get("Location", ""),
    "| mensaje de bloqueo:", bool(re.search(r"bloquead|demasiados|intentos", r2.text, re.I)))

Path(sys.argv[2]).write_text("\n".join(salida), encoding="utf-8")
