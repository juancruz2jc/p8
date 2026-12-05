# Plataforma Web p8 — Construcción y Remodelación

Proyecto de trabajo de grado: plataforma web integral para p8, empresa de
construcción y remodelación en Popayán, Cauca. Incluye portal público,
panel administrativo, y un chatbot con motor de reglas (árbol de decisión
guiado) + un asesor conversacional basado en RAG (Retrieval-Augmented
Generation).

## Estructura del repositorio

```
Web_p8/
├── apps/                  # Apps de Django: portal, admin_panel, chatbot,
│                           agenda, apu, catalog, quotations, portal
├── config/                # Settings y URLs raíz de Django
├── templates/              # Templates HTML de todo el sitio y el panel
├── static/                # CSS, JS, imágenes
├── chatbot_p8/             # Motor del chatbot: RAG, árbol de servicios,
│                           scripts de indexado, evaluación (RAGAS)
│   ├── src/                # Pipeline del RAG (rag_pipeline.py,
│   │                        vector_store.py, etc.)
│   ├── scripts/             # indexar.py y otros scripts standalone
│   └── data/
│       ├── documentos/      # Base de conocimiento en texto plano/markdown
│       ├── arbol_servicios.json  # Catálogo de servicios del árbol
│       └── chromadb/        # Índice vectorial (NO se versiona, se
│                             reconstruye localmente — ver instalación)
├── tests_botium/           # Suite de pruebas conversacionales end-to-end
│   ├── convos/               # ~100 casos de prueba
│   └── botium.json           # Configuración (apunta a localhost:8000)
├── docs/                   # Contenido y documentación adicional
└── manage.py
```

## Requisitos previos

- **Python** 3.12.2
- **Node.js** (para correr la suite de Botium y para recompilar los estilos
  de Tailwind — cualquier versión LTS reciente debería servir; producción no
  lo necesita)
- **Ollama**, con el modelo `qwen2.5:7b` descargado localmente
- Git

## Instalación paso a paso

### 1. Clonar el repositorio

```powershell
git clone https://github.com/juancruz2jc/p8.git
cd p8
```

### 2. Configurar el entorno de Django (`Web_p8/`)

```powershell
cd Web_p8
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configurar el entorno del chatbot (`chatbot_p8/`) — es un venv aparte

```powershell
cd chatbot_p8
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
cd ..
```

**Por qué dos venvs separados en vez de uno solo**: `chatbot_p8` necesita
poder correr de forma standalone (sin Django) para las evaluaciones de
calidad del RAG (RAGAS). Tiene dependencias propias que Django no
necesita, y viceversa.

### 4. Variables de entorno

```powershell
cd Web_p8
copy .env.example .env
```

Abre `.env` y completa los valores reales (credenciales de correo, claves,
etc.). El valor de `CHATBOT_PATH` ya viene correcto (`chatbot_p8`) — no lo
cambies a menos que muevas la carpeta de lugar.

**Base de trabajo obligatoria en desarrollo.** Con
`config.settings.development`, el programa no arranca si `DJANGO_SQLITE_PATH`
no está definida ("Fije DJANGO_SQLITE_PATH a la base de trabajo"): ya no cae
en `db.sqlite3`, que es la base real. Defínela en cada terminal de trabajo:

```powershell
$env:DJANGO_SETTINGS_MODULE = "config.settings.development"
$env:DJANGO_SQLITE_PATH = "$PWD\db.mejoras.sqlite3"
```

Las pruebas (`python manage.py test` y `python -m pytest`) funcionan sin la
variable: usan una base en memoria.

### 5. Instalar Ollama y descargar el modelo

Sigue las instrucciones de [ollama.com](https://ollama.com) para instalar,
luego:

```powershell
ollama pull qwen2.5:7b
```

### 6. Migraciones y datos iniciales

Con el venv de `Web_p8` activo:

```powershell
python manage.py migrate
python manage.py load_articulos
```

El segundo comando carga los artículos de la sección educativa "Aprende"
desde `docs/contenido_educativo/`.

### 7. Construir el índice del asesor RAG

Con el venv de `chatbot_p8` activo, desde `chatbot_p8/`:

```powershell
python scripts/indexar.py
```

Este script lee los documentos de `data/documentos/`, los divide en
fragmentos, calcula los embeddings, y persiste el índice en
`data/chromadb/` — ese índice no viene incluido en el repositorio (se
regenera localmente, como un archivo compilado).

## Cómo correr cada pieza

**Servidor de Django** (venv de `Web_p8` activo, desde `Web_p8/`):
```powershell
python manage.py runserver
```
Sitio público y panel admin en `http://127.0.0.1:8000/`.

**Ollama**, en una terminal aparte (si no lo tienes corriendo como
servicio de fondo):
```powershell
ollama serve
```

**Pruebas unitarias del chatbot**:
```powershell
pytest apps\chatbot -q
```

**Suite de Botium** (con Django y Ollama corriendo, desde
`tests_botium/`):
```powershell
botium-cli run --convos .\convos --timeout 120000
```

**Evaluación de calidad del RAG (RAGAS)**, venv de `chatbot_p8` activo,
desde `chatbot_p8/`:
```powershell
python evaluar_chatbot.py --smoke   # rápida, ~20 min
python evaluar_chatbot.py           # completa, ~2h
```

### Estilos (Tailwind)

El portal usa una hoja de Tailwind **3.4.17** compilada,
`static/css/tailwind.css`, que se versiona en el repositorio (producción no
necesita Node). La configuración (colores de marca, fuentes, pesos y
sombras) está en `tailwind.config.js`; la entrada, en
`assets/tailwind.input.css`.

Después de agregar o cambiar clases de Tailwind en las plantillas, en
`static/js/` o en el Python que genera HTML, recompila desde `Web_p8/`:
```powershell
npm install          # una vez: instala tailwindcss 3.4.17 (devDependency)
npm run build:css    # regenera static/css/tailwind.css minificado
```
`npm run watch:css` recompila en cada cambio mientras desarrollas. Si una
clase solo se arma desde JavaScript, agrégala al `safelist` de
`tailwind.config.js`. El panel (`templates/base_admin.html`) todavía carga
Tailwind desde el CDN.

Con `DEBUG=False`, los estáticos se sirven desde el manifiesto de WhiteNoise
(nombres con hash, caché de un año, copias `.gz` y `.br`): ejecuta
`python manage.py collectstatic` después de cualquier cambio en `static/`.

## Puesta en producción local (Windows + Cloudflare Tunnel + SQLite)

Producción corre en este equipo: Waitress sirve Django solo en `127.0.0.1:8765`
y un túnel rápido de Cloudflare lo publica en
`https://<aleatorio>.trycloudflare.com`. SQLite es el único motor de base de datos.

### Requisitos

- Dependencias de `requirements.txt` instaladas en `venv/` (incluye Waitress).
- `cloudflared` instalado y disponible en el `PATH`.
- Ollama corriendo con `qwen2.5:7b`. Sin él, el árbol de botones sigue
  funcionando y el asesor remite a WhatsApp.
- Runtime GTK3, que WeasyPrint necesita para generar los PDF.
- El equipo no debe suspenderse: revisa las opciones de energía de Windows.

### Configuración

Crea `.env.produccion` a partir de `.env.example`. Está ignorado por git y es
independiente de `.env`, que sigue siendo el de desarrollo. Como mínimo:

| Variable | Valor |
|---|---|
| `DJANGO_SECRET_KEY` | Aleatoria, de al menos 50 caracteres; el comando está en `.env.example` |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Cuenta de Gmail y contraseña de aplicación. Sin esto no salen avisos ni cotizaciones |
| `NOTIFICACIONES_ADMIN_EMAIL` | Buzón del equipo |
| `WHATSAPP_NUMBER` | Número real de p8 |
| `DJANGO_RESPALDOS_DIR` | Carpeta de respaldos |
| `DJANGO_SQLITE_PATH` | Opcional. Vacío usa `db.sqlite3` de la raíz |

Producción (`operacion\*.ps1`, con `config.settings.production`) sigue
usando `db.sqlite3` de la raíz cuando `DJANGO_SQLITE_PATH` está vacío.

**Protección de la base real en desarrollo**
(`config/settings/proteccion_bd.py`):

| Situación con `config.settings.development` | Resultado |
|---|---|
| `DJANGO_SQLITE_PATH` sin definir o vacía | Se detiene: "Fije DJANGO_SQLITE_PATH a la base de trabajo" |
| Apunta a `db.sqlite3` y el comando es `runserver`, `migrate`, `shell`, `loaddata`, `flush`, `createsuperuser` o `asignar_rol` | Se detiene, salvo `P8_CONFIRMO_BASE_REAL=1` |
| Apunta a `db.sqlite3` con otro comando (`check`, `showmigrations`...) | Sigue |
| Apunta a otra base (por ejemplo `db.mejoras.sqlite3`) | Sigue |
| `manage.py test` o `pytest` sin la variable | Sigue, con una base en memoria |

`P8_CONFIRMO_BASE_REAL` es una confirmación consciente para trabajar sobre
los datos reales con la configuración de desarrollo (por ejemplo, crear un
usuario del panel). Solo vale el valor `1`, y conviene definirla solo en esa
terminal y quitarla al terminar:

```powershell
$env:P8_CONFIRMO_BASE_REAL = "1"
python manage.py asignar_rol <usuario> <rol>
Remove-Item Env:P8_CONFIRMO_BASE_REAL
```

Nunca la pongas en `.env` ni en `.env.produccion`. Producción no la necesita.

### Arrancar y detener

```powershell
powershell -ExecutionPolicy Bypass -File operacion\start_produccion.ps1
```

El script comprueba Ollama, corre `migrate` y `collectstatic`, arranca Waitress y
el túnel, y muestra la URL pública, que también queda en
`logs_produccion\url_publica.txt`. **Ctrl+C** detiene todo. Los registros están
en `logs_produccion\`.

### Respaldo diario

```powershell
# Programarlo (una sola vez), a las 2:00 a. m.
powershell -ExecutionPolicy Bypass -File operacion\programar_respaldo.ps1
# Probarlo ahora
Start-ScheduledTask -TaskName 'p8 Respaldo diario'
Get-Content logs_produccion\respaldo.log -Tail 10
```

- Crea `db-AAAAMMDD-HHMMSS.sqlite3` y `media-AAAAMMDD-HHMMSS.zip`, y conserva los
  últimos `DJANGO_RESPALDOS_CONSERVAR` (14 por defecto).
- Usa la API de respaldo de SQLite. **No copies `db.sqlite3` a mano mientras el
  sistema está en uso**: con WAL, parte de los datos está en `db.sqlite3-wal`.
- La tarea corre con tu sesión de Windows iniciada. Si el equipo estaba apagado a
  esa hora, corre cuando vuelva a estar disponible.
- Un respaldo en el mismo disco no protege contra una falla del disco: cópialo
  periódicamente a un USB. Contiene datos personales, así que no lo subas a una
  carpeta compartida.
- No se respalda el índice de ChromaDB (se regenera con `scripts/indexar.py`) ni
  `.env.produccion` (guárdalo aparte, porque tiene secretos).

Para restaurar: detén producción, reemplaza `db.sqlite3` por el respaldo, borra
`db.sqlite3-wal` y `db.sqlite3-shm` si existen, y descomprime el `.zip` en `media/`.

### Limitaciones

- La URL cambia cada vez que se reinicia el túnel. Dejan de funcionar los enlaces
  ya enviados (cotizaciones por WhatsApp y avisos internos por correo) y hay que
  volver a iniciar sesión. Reenviar la cotización desde el panel genera el enlace
  con la URL vigente.
- Cloudflare presenta los túneles rápidos como herramienta de prueba: sin garantía
  de disponibilidad y con un máximo de 200 peticiones simultáneas.
- Cloudflare corta una respuesta a los 125 s. Si el asesor tarda más, el cliente
  ve un error, aunque la respuesta queda guardada en la conversación.

## Advertencias operativas — leer antes de reportar un bug

- **Botium con el servidor de Django apagado da error de conexión, no un
  error claro.** Necesitas el servidor de Django corriendo en una
  terminal separada antes de correr Botium — si no, verás errores tipo
  `rest request failed` en vez de un mensaje que apunte al problema real.
- **La suite completa de Botium puede tardar 20-30 minutos**, con casos
  individuales de hasta 1-2 minutos cada uno bajo carga. No es que se
  colgó — es el comportamiento esperado en máquinas con recursos
  limitados. Si tu máquina se queda sin memoria a mitad de la corrida,
  usa `--filter` para correr un subconjunto de casos a la vez.
- **Si mueves o renombras la carpeta `chatbot_p8/`**, revisa también
  `.env` — tiene su propia línea `CHATBOT_PATH` que puede quedar
  apuntando al lugar viejo y silenciosamente ganarle al valor por
  defecto del código. Si el chatbot empieza a fallar con
  `FileNotFoundError` sobre `arbol_servicios.json` después de mover
  algo, este es el primer lugar para revisar.
- **Si instalas una dependencia de Python nueva**, instálala en el venv
  que realmente la necesita — y si tanto Django como el motor del
  chatbot la usan, en los dos. Ya tuvimos un bug real de producción
  (Botium fallando en silencio) por una dependencia instalada en un solo
  venv.
- **`num_ctx=4096` ya está configurado en el código** para las llamadas a
  Ollama — no lo bajes. Sin ese valor explícito, Ollama puede fallar por
  memoria insuficiente en máquinas con GPU/RAM limitada.
- **El índice de ChromaDB no se versiona.** Si acabas de clonar el repo y
  el asesor RAG no responde o responde con información vacía, seguramente
  te falta correr `python scripts/indexar.py` (ver instalación, paso 7).

## Flujo de trabajo en equipo — para evitar conflictos

No trabajen todos directo sobre `main`. El flujo recomendado:

1. **Antes de empezar cualquier sesión de trabajo**, actualiza tu copia:
   ```powershell
   git checkout main
   git pull origin main
   ```
2. **Crea una rama propia** para lo que vayas a hacer:
   ```powershell
   git checkout -b tu-nombre/lo-que-vas-a-hacer
   ```
3. Trabaja y comitea normalmente en tu rama.
4. Cuando termines, actualiza tu rama con los últimos cambios de `main`
   antes de mezclar (esto es lo que evita la mayoría de conflictos reales):
   ```powershell
   git checkout main
   git pull origin main
   git checkout tu-nombre/lo-que-vas-a-hacer
   git merge main
   ```
   Si aquí aparece un conflicto, es normal — Git te va a mostrar
   exactamente qué archivos y qué líneas chocan, para resolverlo con
   calma antes de seguir.
5. Sube tu rama y mezcla a `main` (directo con `git merge`, o abriendo un
   Pull Request en GitHub si prefieren revisarse el trabajo entre
   ustedes antes de integrarlo):
   ```powershell
   git push origin tu-nombre/lo-que-vas-a-hacer
   ```

Revisa siempre `git status` antes de cada `git add` — varias veces en
este proyecto se colaron archivos que no debían (artefactos locales,
descargas sueltas) por agregar carpetas enteras sin revisar primero.