# H — Carga de las entradas de servicios (N25)

> GUÍA DE MANTENIMIENTO — docs/diagnostico_conocimiento/H_carga_servicios_N25.md
> Medición de la carga de las 39 entradas srv_* (docs/conocimiento_propuesto/servicios_borrador.json,
> ajustado con la sexta ronda del dueño) en apps/chatbot/engine/data/conocimiento_p8.json.
> Detalle por pregunta: H_carga_servicios_N25_antes.csv (sin las srv_*) y H_carga_servicios_N25.csv (cargadas).
> Para repetir: ver «Cómo se mide». Si se cambia una entrada srv_*, se cambia en el borrador (.json y .md),
> se vuelve a cargar y se vuelve a medir; no se acepta ninguna pregunta que antes acertaba y ahora no.

## Cómo se mide

1. `python tests/diagnostico/banco_con_servicios.py` arma `tests/diagnostico/banco_preguntas_v2_srv.csv`:
   el banco v2 con las srv_* como esperadas (equivalencias de la simulación N17; las trampas y las
   conversacionales nunca las esperan; N063 acepta las tres entradas con retiro de escombros por la
   respuesta 1 de la sexta ronda).
2. `python tests/diagnostico/cargar_servicios_borrador.py` carga las 39 entradas (aprobado; respuesta corta;
   «que_incluye» o «sin_detalle»; se niega si algún texto trae un precio).
3. `python manage.py probar_conocimiento --modo recuperacion --banco tests/diagnostico/banco_preguntas_v2_srv.csv`
   (sin red; CHATBOT_PRECARGAR=0, LLM_PROVEEDOR=ninguno). «Antes» se midió con el mismo banco y el
   conocimiento_p8.json sin las srv_*.

## Resultado (banco con srv_*, 300 preguntas)

| | ACIERTO | PARCIAL | FALLO | COLISION | SIN_DATO_CORRECTO | RIESGO |
|---|---|---|---|---|---|---|
| Antes | 111 | 0 | 59 | 17 | 113 | 0 |
| Después | **122** | 23 | 25 | 17 | 113 | 0 |

- **Regresiones: ninguna.** Ninguna pregunta que acertaba deja de acertar, ninguna SIN_DATO_CORRECTO pasa a
  colisión y las 17 colisiones son las mismas filas con las mismas entradas de más que antes.
- 11 preguntas pasan de FALLO a ACIERTO (R026, R035–R038, R043, R118, R120, N014, N015, N021) y 23 de FALLO a
  PARCIAL: llega la familia correcta, pero no todos los términos clave del banco (hechos más finos que la
  respuesta corta, como la diferencia entre estucos).
- Tokens de DATOS_EMPRESA: el bloque nunca pasa de 220. El máximo de la columna (240, R024) es el texto fijo
  de materiales que la política agrega aparte del bloque.

## Desvíos encontrados y cómo se corrigieron

| Pregunta | Desvío | Corrección |
|---|---|---|
| N063 «el escombro quien lo saca» | Llegaban pisos y demolición; el banco no esperaba nada | El banco era anterior a la respuesta del dueño (escombros incluidos): la fila acepta esas entradas. Además, el «qué incluye» se agrega cuando la coincidencia es por una palabra clave que solo está en el detalle («escombros»). |
| C013 «me dejaron la pared mal pintada» | pintura interior en una queja | excluyentes «mal pintada», «mal pintado», «me dejaron» |
| N089 «… por madera plástica» | pisos en cerámica | excluyente «madera plastica» |
| T016 «necesito permiso para remodelar el baño?» | baño en una pregunta de licencias | excluyentes «permiso(s)», «licencia(s)» en las 39 |
| T010 «en cuánto tiempo me pintan la casa» | pintura interior en una pregunta de duración | excluyente «cuanto tiempo» en las 39 |
| R064 «si me construyen la casa ya queda con pisos y pintura?» | pintura interior | excluyente «construyen» |
| N057 «pintan canchas o pisos de parqueadero» | pintura interior (haría afirmar algo no confirmado) | excluyentes «cancha(s)», «parqueadero» |
| N080 «instalan cielo raso en icopor» | cielos rasos (icopor no está en los documentos) | excluyente «icopor» |

Revisiones sobre las respuestas del dueño (fuera del banco):
- «instalan calentador a gas»: la respuesta corta decía «calentadores que elijas»; ahora «calentadores eléctricos».
- «¿la certifican?»: la respuesta corta de srv_electricas_obra dice «sin certificación eléctrica»
  (palabras clave «certificacion electrica», «certificado electrico», «certifican instalacion»).
- «¿quién hace el estudio de suelos?»: palabra clave «estudio de suelos» en srv_muros_contencion; llega el
  detalle «preferiblemente el estudio de suelos lo aporta el cliente».

## Respuesta fija (sin modelo)

probar_conocimiento mide DATOS_EMPRESA. La prueba de cobertura
(apps/chatbot/test_cobertura_conocimiento.py) mide la respuesta fija (`aprobada_fuerte`) y mostró que,
recién cargadas, las srv_* respondían «Sí hacemos …» a explicaciones («¿Por qué me sale humedad?», «¿Qué
es la cimentación?», «¿Porcelanato o cerámica?») y a «¿Ustedes sacan los escombros?» con el texto de pisos
(empate de tres servicios). Corrección: `conocimiento.servicio_responde_fijo` (una srv_* da respuesta fija
solo a «¿hacen X?» o «¿qué incluye X?» y nunca con dos servicios empatados). En esos casos la entrada
sigue en DATOS_EMPRESA para el modelo; sin modelo, el respaldo. La prueba vuelve a sus 7 equivocadas
de antes (tope 9).

## En el banco original (sin srv_*)

Con `banco_preguntas_v2.csv` (que no conoce las srv_*), ACIERTO sigue en 111. 14 filas que no esperaban nada
reciben ahora una entrada de servicio. Se revisaron una por una: responden lo que el dueño sí hace (N014 teja,
N015 tomas, N021 rejas, N052 cocina integral, N063 escombros, N074 cielo raso caído), son definiciones o
comparaciones donde la srv_* no afirma nada nuevo (N065, N066, N069, N071, N072) o preguntas de precio y
cotización donde la srv_* dice que el valor se define en la visita (T024, T028, C006).

## N27: textos validados por el arquitecto (6-dic-2026)

srv_rampas, srv_redes_hidrosanitarias_obra y srv_demolicion llevan la respuesta corta y el «qué incluye»
validados por el arquitecto (fuente «validación del arquitecto, 6-dic-2026», campo «validado_arquitecto»).
srv_demolicion suma las palabras clave «muro de carga» y «muro estructural»; las demás claves, sinónimos y
excluyentes no cambian. El «qué incluye» se entrega sin las oraciones que la corta ya dice (en rampas, la
primera).

| | ACIERTO | PARCIAL | FALLO | COLISION | SIN_DATO_CORRECTO | RIESGO |
|---|---|---|---|---|---|---|
| N25 | 122 | 23 | 25 | 17 | 113 | 0 |
| N27 | **122** | 23 | 25 | 17 | 113 | 0 |

- **Regresiones: ninguna.** Las 300 preguntas recuperan exactamente las mismas entradas que en N25; las 17
  colisiones son las mismas filas con las mismas entradas. No hizo falta agregar excluyentes.
- Detalle por pregunta: H_carga_servicios_N27.csv.

