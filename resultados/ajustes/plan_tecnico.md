# Plan técnico de ajustes al catálogo del chatbot (previo a la corrida única de EV3)

Fecha: 12 de noviembre de 2026. Estado: pendiente de la plantilla `tarifas_catalogo.csv` llena por el dueño de P8.

Regla que rige todo el plan: ninguna tarifa, rango, recargo ni factor se calcula aquí. Solo se cargan valores de la lista de precios del dueño (B01 a B10) o de lo que él escriba en la plantilla, y solo en las filas con `confirmado_por_dueno = sí`. Una fila vacía o ambigua se consulta antes de implementarla.

## 1. Servicios nuevos en el catálogo y en el documento de precios

`arbol_servicios.json` no se edita a mano: lo genera `chatbot_p8/scripts/parse_arbol_servicios.py` a partir de `Servicios_Remodelacion_P8_ACTUALIZADO.md`, `Servicios_Construccion_P8_ACTUALIZADO.md` y `04_Precios_Remodelacion_y_Construccion_P8.txt`. Cada servicio nuevo confirmado (teja, desmonte de cubierta, guardaescobas, enchape de muros, puntos hidráulicos, salidas eléctricas, pintura anticorrosiva, aseo, dinteles, fachaleta, cielo en panel, lineales, carteras, empaste, aparatos de baño y los demás que el dueño confirme) se agrega en tres lugares. Primero, un bloque `### N. Nombre` en el `.md` de servicios que le corresponde, con descripción, roles y observaciones. Segundo, un bloque `REMODELACIÓN — SERVICIO N.` o `CONSTRUCCIÓN — SERVICIO N.` en el documento 04, con «Tipo de cobro», «Solo mano de obra» y «Mano de obra + materiales» copiados de la plantilla. Tercero, su ubicación en el menú: la sección del `.md` define la categoría (`categoria_for`), y en construcción el grupo se fija en `CONSTRUCCION_GRUPOS` / `SUBGRUPOS_GRUPO` de `servicios_catalogo.py`. Los servicios por m² o ml nuevos necesitan un perfil de medidas de ejemplo en `medidas_ejemplo.py`. Esos ejemplos son de cantidad y no de precio; se toman del rango de cantidades que el dueño indique o, si no lo indica, del perfil genérico existente. Después se regenera el JSON con el script y se revisa el cruce de precios que imprime («Cruce de precios … 04»), que no debe dejar servicios sin precio ni advertencias nuevas. El documento 04 es también la fuente del asesor RAG, así que el mismo cambio alimenta la ruta texto de B. Hay que reindexar ChromaDB con `chatbot_p8/scripts/indexar.py` (con respaldo previo de `data/chromadb`). Nota: el registro interno del proyecto daba los precios del documento 04 (24 de octubre de 2026) como definitivos; este cambio los modifica por instrucción expresa y queda documentado en el commit.

## 2. Canalización y cableado por ml; portón por m²

Hoy la canalización y el cableado caen en «Acometida eléctrica y ductería de obra» (`construccion_nueva 15`), un paquete fijo que no escala con los 52 m + 52 m de la ficha. El portón usa «Instalación/cambio de puerta metálica/seguridad» (`carpinteria 25b`), cobrado por unidad, que no recibe los 10,5 m². El cambio previsto crea servicios propios con `unidad_cobro` «ml» (canalización y cableado, juntos o por separado, según la plantilla) y «m²» (portón metálico), con las tarifas de las filas T24, T25 y T28. Así no se cambia la semántica del paquete de acometida ni de la puerta por unidad, que usan otros flujos y pruebas. Con la unidad m² o ml, el árbol pide la cantidad y multiplica (`_requiere_area`), sin cambios de código. Solo se agregan los perfiles de medidas.

## 3. Recargo por ubicación fuera de Popayán

La política de viáticos de la base de conocimiento (`01_Cobertura_Geografica_P8.txt`) dice hoy lo contrario de un recargo: no existe tarifa fija y los costos de desplazamiento se acuerdan caso a caso. Por eso este cambio depende por completo de la fila T47. Si el dueño no define un valor y una forma de aplicarlo (porcentaje o monto, y sobre qué base), no se implementa. Si lo define, implica tres cambios. Primero, actualizar la política en el documento 01 y en el aviso determinístico `AVISO_POLITICA_VIATICOS` de `conversation_manager.py`. Segundo, cambiar el orden del flujo: hoy municipio y zona se piden en la Fase 3, después del precio y del resumen, así que el recargo solo puede reflejarse en el total si esas dos preguntas pasan antes de «Ir a la cotización». Tercero, aplicar el recargo en `_formatear_resumen_servicios` como una línea separada. Consecuencia para EV3: si el recargo se implementa, el protocolo de la corrida debe ingresar la ubicación de cada ficha antes del total, y la zona urbana de COT-H-01 sigue siendo un supuesto por confirmar.

## 4. Rango en los precios de solo mano de obra

La mayoría de los servicios tiene hoy un valor único de solo mano de obra (mínimo igual a máximo), y el chatbot muestra una sola cifra. Se cargan los rangos `tarifa_mo_min` / `tarifa_mo_max` de la plantilla en las líneas «Solo mano de obra: $X – $Y» del documento 04. El parser ya acepta rangos en esa línea y `formatear_rango_cop` ya los muestra. Un servicio sin rango confirmado conserva su valor único; no se inventa un rango.

## 5. Corrección de la regla de intención de la FAQ `pisos_opciones`

La FAQ `pisos_opciones` (`knowledge_base.py`) tiene la palabra clave «enchape» y, con el umbral de una coincidencia del modo libre, intercepta cualquier pregunta que la mencione, incluidas las de precio («¿Cuál es el precio de Enchape faltante?»). Responde un texto fijo sin cifras. La corrección propuesta tiene dos partes. Primero, quitar «enchape» como palabra clave suelta y dejar frases específicas de la consulta que esa FAQ sí responde («cambiar el piso», «opción económica piso»). Segundo, agregar en `clasificar_intencion` una regla general: una pregunta de precio («precio», «cuánto cuesta», «cuánto vale», «valor») no se responde con una FAQ sin cifras y pasa al asesor RAG, salvo las FAQ de política de precios. Se revisa el resto de `FAQ_BASE` con el mismo criterio, para no trasladar el problema a otra palabra clave.

## 6. Pruebas que hay que actualizar

Unitarias (`apps/chatbot/tests.py`, `test_routing_normalizacion.py` y demás `test_*.py` del chatbot): conteo de servicios del catálogo, servicios y precios específicos que cambien, enrutamiento de preguntas de enchape (hoy esperan la FAQ) y nuevos casos para la regla de preguntas de precio. Los tests de `apps/apu` y `apps/requests_mgmt` usan precios del catálogo para prellenar el APU y deben revisarse si cambian los servicios que referencian. La verificación estructural de precios incluye el cruce del parser (sin servicios sin precio ni advertencias nuevas) y la verificación de cifras citadas del RAG (`_verificar_precios_citados`): se corre sobre preguntas de los servicios nuevos para confirmar que el asesor puede citar las tarifas nuevas y que no las descarta. Botium: regenerar las conversaciones de ruta feliz con `tests_botium/generate_convos.py` (hoy son 22) y revisar a mano TC82 (FAQ `pisos_opciones`), TC22 (puerta metálica por unidad), TC31 (acometida), TC36 a TC40 (preferencia de precio y valores únicos), TC74 y las de contexto RAG. Por la RAM (8 GB), Botium se corre por lotes, primero las de reglas y después las que llaman al asesor.

## 7. Orden de implementación (Fase 2)

1. Respaldo de `chatbot_p8/data/chromadb` y de los documentos fuente.
2. Documentos 04 y `.md` con las filas confirmadas; política de viáticos solo si T47 está confirmada.
3. Regeneración de `arbol_servicios.json` y revisión del cruce de precios.
4. Perfiles de medidas y grupos de menú.
5. Regla de intención.
6. Reindexación.
7. Pruebas unitarias, verificación estructural y Botium por lotes.
8. Commit, copia de la plantilla a `tarifas_dueno.csv` y generación de `mapeo_EV3.csv` con `opcion_elegida` y `criterio` vacíos.
