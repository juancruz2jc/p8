# Resultados de las pruebas automatizadas de la plataforma

## Condiciones de la ejecución

| Dato | Valor |
|---|---|
| Fecha | 13 de diciembre de 2026 |
| Hora de inicio y fin (UTC−5) | Django: 16:44:44 – 17:23:31 · pytest: 16:44:44 – 16:45:18 |
| Sistema operativo | Windows 11 Home (10.0.26300), 64 bits |
| Python | 3.12.2 |
| Django | 6.0.6 |
| pytest | 9.1.1 |
| Base de datos de pruebas | SQLite en memoria, creada y destruida por cada ejecutor (no se tocó ninguna base real) |
| Configuración | `config.settings.development`, sin `DJANGO_SQLITE_PATH` |

Las dos ejecuciones corrieron al mismo tiempo, en procesos separados y cada una con su propia base en memoria. La salida completa de ambas está en `resultados/cap3/pruebas_unitarias_salida.txt`.

**Sin red.** Los dos ejecutores activan la guarda de red del proyecto (`apps/core/guarda_red.py`). Esa guarda impide cualquier llamada real a un proveedor de modelo en la nube o a Ollama, y marca como fallida la prueba que lo intente. También instalan un RAG simulado en lugar del modelo de embeddings real. Las pruebas que dependen de un modelo de lenguaje usan clientes simulados. Por eso ninguna prueba necesitó red ni claves, y ninguna se omitió por ese motivo.

## Qué ejecuta cada ejecutor

- **Django** (`python manage.py test -v 2`, con el ejecutor `apps.core.test_runner.RunnerSinRed`): descubre las clases `TestCase` de `apps/` y de `tests/`. En `tests/` están las pruebas de guiones de conversación y las de diagnóstico.
- **pytest** (`python -m pytest -v`): `pytest.ini` amplía el patrón de archivos a `test_*.py tests.py *_test.py`, y `conftest.py` configura Django y la misma guarda de red. Se ejecutaron solo los cuatro archivos que tienen pruebas escritas al estilo pytest, es decir, funciones o clases que no heredan de `TestCase`. El ejecutor de Django no las descubre:
  - `apps/chatbot/test_reintentos.py`
  - `apps/chatbot/test_routing_normalizacion.py`
  - `apps/chatbot/test_tema_sesion.py`
  - `apps/chatbot/test_volver_arbol.py`

  Ninguno de esos archivos contiene clases `TestCase`, así que ningún caso se cuenta dos veces.

## Totales

| Ejecutor | Casos | Aprobados | Fallidos | Con error | Omitidos | Duración |
|---|---:|---:|---:|---:|---:|---|
| Django | 2 260 | 2 259 | 1 | 0 | 0 | 2 321,8 s según el ejecutor (38 min 47 s de reloj) |
| pytest | 131 | 131 | 0 | 0 | 0 | 29,6 s según el ejecutor (34 s de reloj) |
| **Total** | **2 391** | **2 390** | **1** | **0** | **0** | — |

Aprobó el 99,96 % de los casos. La batería de caminos (`test_caminos`) cuenta como un solo caso, con un subcaso por camino.

## Resultados por módulo

| Módulo (app) | Casos | Resultado | Qué verifica |
|---|---:|---|---|
| Chatbot (`apps.chatbot`) | 1 358 (1 227 Django + 131 pytest) | Todos aprobados | Conversación completa: validadores, árbol de servicios, intención, modelos simulados, conocimiento, perfilamiento, ubicación, alertas, tablero, encuesta y seguridad (desglose abajo). |
| Solicitudes (`apps.requests_mgmt`) | 107 | Todos aprobados | Bandeja con filtros y flujo de la solicitud, historial de eventos, descarte con aviso, corrección del perfil y prioridad, retirada de cotizaciones, visitas por coordinar y cambios del cliente después del envío. |
| APU (`apps.apu`) | 50 | Todos aprobados | Cálculo de totales, líneas con precio congelado, bloqueo de edición según el estado, medidas de la visita y envío a cotización. |
| Agenda (`apps.agenda`) | 38 | Todos aprobados | Citas, franjas de los lunes, cruces de horario, confirmación, cancelación y avisos al cliente. |
| Portal (`apps.portal`) | 32 | Todos aprobados | Sección educativa «Aprende» y sus artículos. |
| Cotizaciones (`apps.quotations`) | 27 | Todos aprobados | Numeración COT-AAAA-NNNN, generación del PDF, aprobación, rechazo, envío y enlace público de descarga. |
| Catálogo (`apps.catalog`) | 19 | Todos aprobados | Ítems y categorías, historial automático de precios e importación por CSV. |
| Auditoría (`apps.auditoria`) | 13 | Todos aprobados | Registro de inicios de sesión, bloqueo de login e inmutabilidad de los registros. |
| Panel administrativo (`apps.admin_panel`) | 42 | Todos aprobados | Login, matriz completa de roles y permisos, menú, página de inicio y comando de datos de demostración. |
| Núcleo (`apps.core`) | 38 | Todos aprobados | Respaldo de la base, protección de la base de desarrollo frente a las pruebas y gráficos SVG del panel. |
| Guiones de conversación (`tests.guiones`) | 643 | 642 aprobados, 1 fallido (`test_caminos`, camino c110) | Conversaciones completas por la API del widget, con modelo simulado o sin modelo: guiones de aceptación, caminos, precios de referencia, toma de datos, comprensión y respuestas sin eco del cliente. |
| Diagnóstico (`tests.diagnostico`) | 24 | Todos aprobados | Formato del banco de comprensión, preparación del piloto y simulación de capacidad. |
| **Total** | **2 391** | **2 390 aprobados, 1 fallido** | |

### Desglose del chatbot por tema

| Tema | Archivos de prueba | Casos | Resultado |
|---|---|---:|---|
| Validadores, árbol de servicios y medidas | `tests`, `test_lexico`, `test_unidades_n21`, `test_g26_unidades`, `test_mesones_n24`, `test_n24`, `test_municipio_correccion`; con pytest: `test_reintentos`, `test_volver_arbol` | 208 + 48 = 256 | Aprobados |
| Router, intención y comprensión del turno | `test_intencion_turno`, `test_meta_intencion`, `test_comprension_turno`, `test_ayuda_turno`, `test_preguntas_turno`, `test_idea_cliente`, `test_idea_primero`, `test_matriz_desvios`, `test_mejoras_conversacion`; con pytest: `test_routing_normalizacion`, `test_tema_sesion` | 268 + 83 = 351 | Aprobados |
| Modo conductor y modelos de lenguaje (simulados) | `test_conductor`, `test_conductor_n14`, `test_cadena_n20`, `test_llm_cliente`, `test_entendimiento_modelo`, `test_respuestas_modelo`, `test_validador_asesor`, `test_timeouts_n18`, `test_presupuesto_nube`, `test_cuotas_n41`, `test_reparacion_ficha`, `test_segunda_ronda_n17` | 328 | Aprobados |
| Base de conocimiento y estimados de precio | `test_conocimiento_n25`, `test_cobertura_conocimiento`, `test_recuperacion_n16`, `test_probar_conocimiento`, `test_estimado_n19`, `test_rango_n22` | 82 | Aprobados |
| Perfilamiento y calificación | `test_calificacion`, `test_perfiles` | 41 | Aprobados |
| Ubicación, autorización de datos y privacidad | `test_ubicacion_mapa`, `test_autorizacion_datos` | 36 | Aprobados |
| API, registro de la conversación y paso a solicitud y cita | `test_api`, `test_appointment_integration`, `test_conversaciones`, `test_n23`, `test_probar_caminos` | 82 | Aprobados |
| Alertas de conversación | `test_alertas` | 46 | Aprobados |
| Tablero de gestión | `test_tablero`, `test_tablero_diseno` | 54 | Aprobados |
| Encuesta de satisfacción | `test_encuestas` | 32 | Aprobados |
| Seguridad y límites de uso | `test_seguridad`, `test_limites` | 50 | Aprobados |
| **Total chatbot** | | **1 358** | **Aprobados** |

## Fallos y omisiones

Hubo un fallo y ninguna omisión. Las tres pruebas con omisión condicional sí se ejecutaron, porque se cumplían sus condiciones:

- `test_limites`: requiere Node.js, que está instalado.
- `test_idea_primero`: requiere la carpeta `docs/evidencias`, que existe.
- `test_g25_reparacion`: no tuvo que omitir ningún caso.

**Cambio respecto a la ejecución anterior (07:19).** El número oficial de WhatsApp es +57 312 219 8088 (`config/settings/base.py:423` y las plantillas). Se actualizaron al número oficial las aserciones que esperaban el anterior:
- `apps/chatbot/test_seguridad.py:179` y `:183` (`EnlacesTests.test_limpiar`);
- `apps/chatbot/test_ubicacion_mapa.py:547` (`test_autorizacion_y_politica`);
- la afirmación del camino c110 (`tests/guiones/caminos/escenarios.py:732`).

Con eso pasan las dos pruebas que fallaban antes. Ahora falla otra:

| Prueba | Qué esperaba | Qué ocurrió | Causa |
|---|---|---|---|
| `tests.guiones.caminos.test_caminos.CaminosTests.test_caminos`, subcaso `camino='c110'` | La respuesta a «Dame el WhatsApp de P8» con el número oficial, +57 312 219 8088 | La respuesta trae +57 312 319 8088 | Esta prueba corre la batería de caminos dentro del entorno de los guiones, que fija `WHATSAPP_NUMBER="+573123198088"` (`tests/guiones/motor.py:66`). La afirmación del camino ya espera el número oficial, pero el entorno de prueba todavía impone el anterior. |

El fallo no indica un defecto de la lógica: el chatbot repite el número que le da la configuración de la prueba. La misma batería, ejecutada con `probar_caminos` y la configuración real, aprueba c110 con el número oficial. Desaparece si el entorno de los guiones (`tests/guiones/motor.py:66`) usa el número oficial. Ese cambio arrastra a las pruebas de guiones que afirman el número anterior bajo ese entorno:
- `tests/guiones/guiones.py:39`, `:78` y `:146`;
- `tests/guiones/test_n44.py:165`;
- `tests/guiones/test_n51.py:33`.

No se modificaron porque quedaban fuera de las aserciones indicadas.

## Cobertura de código

No se pudo medir. El paquete `coverage` no está instalado en el entorno virtual del proyecto, y para instalarlo habría que modificar ese entorno, lo que esta ejecución debía evitar. Para obtenerla, se instala `coverage` como dependencia de desarrollo y se ejecuta `coverage run manage.py test` seguido de `coverage report`.
