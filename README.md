# p8 Construcción & Remodelación — Portal Web

Portal web corporativo con chatbot de IA integrado para p8 Construcción & Remodelación.

## Stack

- **Backend**: Python 3.12 + Django 5.x
- **Frontend**: Tailwind CSS (CDN) + HTMX + Vanilla JS
- **Chatbot**: LangChain + Ollama (qwen2.5:7b) + ChromaDB (RAG)
- **BD desarrollo**: SQLite | **BD producción**: PostgreSQL

## Requisitos previos

- Python 3.12+
- Ollama instalado: https://ollama.com
- El chatbot RAG ya indexado en `../chatbot_p8/`

## Setup paso a paso

```bash
# 1. Entrar al directorio
cd Web_p8/

# 2. Crear entorno virtual
python -m venv venv

# Windows PowerShell
.\venv\Scripts\activate

# Linux/Mac
source venv/bin/activate

# 3. Instalar dependencias principales
pip install -r requirements.txt

# 4. Configurar variables de entorno
copy .env.example .env
# Editar .env con los valores correctos

# 5. Aplicar migraciones
python manage.py migrate

# 6. Cargar proyectos del portafolio
python manage.py load_projects

# 6b. Cargar los artículos educativos (/aprende/) desde docs/contenido_educativo/
#     Idempotente; no pisa ediciones hechas en el admin (usa --actualizar para sobrescribir)
python manage.py load_articulos

# 7. Crear superusuario (para admin)
python manage.py createsuperuser

# 8. Asegurarse de que Ollama esté corriendo (en otra terminal)
ollama serve
ollama pull qwen2.5:7b  # si no está descargado

# 9. Correr el servidor
python manage.py runserver

# Abrir: http://localhost:8000
```

## Estructura de URLs

| URL | Descripción |
|-----|-------------|
| `/` | Home |
| `/sobre-nosotros/` | Sobre la empresa |
| `/servicios/` | Servicios (listado) |
| `/servicios/remodelacion/` | Servicios de remodelación |
| `/servicios/construccion/` | Servicios de construcción nueva |
| `/proyectos/` | Portafolio de proyectos |
| `/como-trabajamos/` | Proceso de trabajo |
| `/cobertura/` | Cobertura geográfica |
| `/contacto/` | Contacto |
| `/chatbot/` | Página de chat completa |
| `/chatbot/api/mensaje/` | API POST del chatbot |
| `/admin/` | Panel de administración Django |

## Chatbot

El chatbot se integra como módulo Python directo desde `../chatbot_p8/src/rag_pipeline.py`.

**Requisitos para que funcione:**
1. Ollama corriendo (`ollama serve`)
2. Modelo descargado (`ollama pull qwen2.5:7b`)
3. ChromaDB indexado en `../chatbot_p8/data/chromadb/`

Si Ollama no está disponible, el widget muestra un mensaje amigable invitando a contactar por WhatsApp.

## Variables de entorno (.env)

```env
DJANGO_SECRET_KEY=cambia-esto-en-produccion
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
CHATBOT_PATH=../chatbot_p8
OLLAMA_BASE_URL=http://localhost:11434
CHATBOT_MODEL=qwen2.5:7b
WHATSAPP_NUMBER=+573000000000
```

## Admin Django

Disponible en `/admin/` con las siguientes secciones:
- **Proyectos** — Gestión del portafolio con filtros por categoría
- **Sesiones de chat** — Historial de conversaciones del chatbot

## Producción

Para despliegue en producción:

```bash
# 1. Cambiar settings
export DJANGO_SETTINGS_MODULE=config.settings.production

# 2. Colectar estáticos
python manage.py collectstatic

# 3. Correr con Gunicorn
gunicorn config.wsgi:application --bind 0.0.0.0:8000
```
