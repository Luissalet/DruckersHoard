# Drucker's Hoard

[Read in English](README.md)

Drucker's Hoard guarda un expediente por encargo profesional y permite comparar cambios de alcance, preparar propuestas, revisar entregables y montar paquetes de entrega.

Los contactos siguen en People, los cobros en Ledger y los archivos de origen en Atlas. El expediente puede guardar referencias (`{app, id}`, una ruta o una URL) y el ZIP de entrega contiene los archivos locales seleccionados. Un cobro sin referencia a Ledger queda marcado como `manual`.

## Arrancar

Python 3.11 o posterior. Para las pruebas, instala `".[dev]"`.

Windows:

```powershell
git clone https://github.com/Luissalet/DruckersHoard.git
cd DruckersHoard
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m drucker   # http://127.0.0.1:5246
```

Linux y macOS:

```sh
git clone https://github.com/Luissalet/DruckersHoard.git
cd DruckersHoard
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m drucker   # http://127.0.0.1:5246
```

`--port` cambia el puerto. `--data-dir` prevalece sobre `DRUCKER_DATA`. La carpeta de datos por defecto es `data/` en el repositorio y Git la ignora. Contiene `drucker.db` (SQLite), el `mcp-token` de la app, `packages/` y `proposals/`.

## Qué hace

| Página | Tarea |
| --- | --- |
| Encargos | Empieza por lo que hay por atender en los encargos abiertos: fechas vencidas o próximas, versiones por revisar, cambios pedidos, resultados por devolver, pruebas que han cambiado, preguntas abiertas y cobros, cada cosa a un clic de su sitio exacto. Busca por nombre o cliente y filtra por estado. Cada expediente se abre por sus entregables. Descompón el trabajo en varios a la vez, cada uno con su fecha y sus criterios de acabado. Pestañas: Entregables, Alcance, Hitos, Preguntas, Decisiones, Materiales, Cobros, Horas reales, Supuestos, Órdenes de cambio, Referencias, Historial. El historial enumera los cambios registrados. La API del historial incluye los valores anteriores y nuevos al editar campos del encargo o sus elementos. |
| Comparar alcance | Compara la petición inicial, el acuerdo y la petición nueva (texto o elementos). En modo `delta`, indica solo los cambios. En modo `full`, indica todo el alcance para detectar lo que se ha quitado. Cada elemento sale como añadido, quitado, ambiguo, ya incluido o sin cambio. La comparación explica las estimaciones y ofrece opciones para los cambios. Elige un encargo para guardar la decisión. Se pueden proponer bandas desde horas reales y editar sinónimos. |
| Propuesta | Borrador en Markdown, HTML o DOCX, con plantilla opcional por tipo de encargo. Cada frase lleva etiqueta: verificada (con su dato de origen), supuesto o pregunta. La exportación se rechaza si el texto contiene un nombre interno de la lista prohibida. |
| Revisión | Compara lo pedido con cada versión recibida, criterio a criterio. Acepta una versión o pide cambios con una nota. Versiones de cada entregable con referencia de archivo (ruta, URL, archivo de Atlas o dirección de familia) y SHA-256 opcional. Si el archivo local existe, se calcula su hash. Los comentarios se anclan a una versión y, si se quiere, a una página, región, tramo de tiempo u objeto. Un comentario puede estar abierto, corregido en una versión posterior o marcado como «no se corrige». Se puede marcar una versión para entregar. Un comentario abierto queda obsoleto si hay una versión posterior con otro hash o se desconoce alguno de los dos. |
| Paquete | Permite verificar sin generar un paquete. Comprueba los archivos locales, los hashes esperados, los formatos reconocidos, la autorización declarada de las fuentes, las instrucciones y los límites. Si se genera correctamente, escribe `manifest.json` y `package.zip` para ese identificador de paquete y ofrece la descarga del ZIP. Cada creación correcta conserva su propia descarga. |

La lista de encargos está siempre a la izquierda, con su buscador, y los datos del encargo abierto a la derecha. Cada entregable puede llevar sus horas: el encargo suma las que quedan. La interfaz está en castellano y en inglés (selector en la cabecera; se recuerda la elección).

## Preguntas desde otras apps

- **¿Entra en lo acordado?** Un correo, una nota o un mensaje de cualquier app se compara con el alcance del encargo al que pertenece. La respuesta es sí, no o en parte, con lo que queda fuera y sus horas (`drucker_scope_check`). Si ningún encargo abierto habla de eso, lo dice.
- Un encargo se entrega a otras apps como tareas con fecha y horas (`task/json`), así que un planificador puede decir si se llega a tiempo. También sale como informe en Markdown y como propuesta en Word.
- Cualquier archivo de la familia se añade como versión de un entregable, y una dirección web como material del encargo.

Encargos y entregables se ven al seleccionarlos y pulsar Espacio. Ctrl K busca y ofrece lo que se puede hacer con lo seleccionado.

## Cambios propuestos por un agente

Un agente puede proponer cambios en los datos, el alcance o los entregables de un encargo sin tocarlos. Se ven en su sitio, y tú guardas unos, descartas otros o deshaces los guardados. Si el dato ha cambiado mientras tanto, la propuesta lo avisa.

## Trabajo que nace de una decisión

Una decisión enviada desde Coase's Hoard llega como encargo con su primer entregable, la fecha, los criterios de acabado y las pruebas exactas que cita. **En qué se apoya** abre la decisión y cada prueba en la app a la que pertenece. **Comprobar si siguen vigentes** pregunta a esas apps si el texto citado sigue igual. Si una fuente se ha corregido, se ve el texto actual y el trabajo queda marcado como desfasado hasta que aceptas el nuevo. El texto citado al principio se conserva. Si una app está parada, queda el último estado conocido.

Los documentos que se envían después entran como versiones nuevas del entregable y pueden añadir criterios. Cuando revisas una versión, **Devolver resultado revisado** la lleva de vuelta a la decisión de origen con su documento, los criterios cumplidos, la nota y las pruebas que hayan cambiado. Repetir un envío recupera el mismo. Las fechas de entrega salen también en el calendario de la familia.

## Horas reales, referencias vivas, decisiones

- **Bandas desde horas reales.** Por defecto, `GET /api/bands/suggest` y `drucker_bands_suggest` usan los puntos `effort` de encargos cerrados para proponer horas por unidad en cada parte de la banda. Con tres o más muestras usan los percentiles 10 y 90, y con menos usan el mínimo y el máximo observados. El resultado incluye media, desviación, mínimo, máximo y el estado `ok`, `scattered` (desviación por encima del 60 % de la media) o `insufficient` (por debajo del mínimo de muestras). «Aplicar las propuestas fiables» guarda las bandas que cambian y tienen suficientes muestras, incluidas las marcadas `scattered`, mediante `PUT /api/settings`.
- **Referencias vivas.** `GET /api/engagements/{id}/refs` y `drucker_refs_resolve` consultan a People (`get_person`) por el nombre actual, a Ledger (`list_entries` / `search_entries`) por el importe y a Atlas (`atlas_file_resolve`) por la ruta. Indican si coinciden con la etiqueta o el importe guardados cuando están disponibles. La consulta no modifica el expediente. Si el Hub o la app propietaria no están disponibles, la consulta puede devolver `unavailable`. Usa `HOARD_HUB_URL` para indicar otra URL del Hub.
- **Punteros de Atlas en paquetes.** Una exportación o un editable puede ser `atlas:<id>` o `{atlas, path}`. Si Atlas resuelve el puntero, Drucker usa la ruta actual y compara los bytes con el SHA-256 cuando Atlas lo proporciona. Si Atlas no está disponible, se puede usar una ruta local guardada que exista y el puntero queda marcado como no verificado.
- **Más formatos.** DOCX, XLSX, SVG y MP4/M4V se validan por estructura (partes y relaciones OOXML, hojas, viewBox y formas, moov / pistas / mdat). Para PDF se comprueban la cabecera, el fin de archivo, la tabla o el flujo de referencias cruzadas y la referencia raíz, además de los marcadores de catálogo y páginas si el archivo no tiene flujos de objetos. Para GLB se comprueban los bloques, accesores y rangos de búfer. Si el GLB supera la comprobación estructural, Drucker solicita a Vulcan la validación Khronos mediante `gltf_validate`. Los errores de validación impiden generar el paquete y los avisos por sí solos se admiten. Si Vulcan o el validador no están disponibles, se agota el tiempo o Vulcan comunica que la validación no se completó, Drucker conserva el resultado estructural e indica que la validación Khronos no estuvo disponible. Los demás fallos de la llamada impiden generar el paquete.
- **Plantillas y DOCX.** Un encargo tiene tipo (`general`, `report`, `data`, `design`, `training`). La propuesta añade el método, las condiciones y las preguntas habituales de ese tipo como `assumption` o `question`. `general` no añade texto de plantilla. El borrador JSON incluye las infracciones de la lista prohibida. `format: docx` escribe `propuesta.docx` o `proposal.docx` (bytes deterministas) en `proposals/<id-encargo>/<sha256>/` dentro de la carpeta de datos configurada si supera la comprobación de la lista prohibida.
- **Sinónimos.** Grupos como `informe = reporte` se comparten (`drucker_settings` con `synonyms`) o van por encargo (`drucker_synonyms`, `PUT /api/engagements/{id}/synonyms`). Las coincidencias logradas por sinónimo llevan `via_synonyms`.
- **Entregables afectados.** En Comparar alcance, despliega Entregables afectados para un cambio estimado y selecciona las versiones que debes revisar. Incluir la petición o aprobar la orden abre un comentario por versión seleccionada. Órdenes de cambio enlaza la decisión, la versión de partida y la última versión. Una versión nueva sigue pendiente de revisión. En Revisión puedes marcar el comentario como corregido en una versión posterior concreta o decidir que no se corrige. En API y MCP, pasa los valores elegidos de `review_targets[].version_id` del informe como `affected_versions` al decidir. Una selección desactualizada cancela toda la operación. Pulsa Actualizar versiones y selecciona cada sustitución expresamente.
- **Decisiones y órdenes de cambio.** `drucker_scope_decide` y `POST /api/engagements/{id}/decide` registran `include`, `change_order`, `defer` o `specify`. Una orden de cambio requiere un rango de horas. El importe es opcional. Incluir y orden de cambio añaden un punto de alcance acordado si el título es nuevo, salvo si `add_to_scope` es `false`. `drucker_change_orders` y `GET /api/engagements/{id}/change-orders` (`.md` para Markdown) muestran las órdenes vigentes, sus totales y el presupuesto. En el informe solo cuenta la última decisión para cada petición.

## Comparación de alcance

La comparación usa palabras sin tildes con raíz simplificada, solapamiento de Jaccard y razón de secuencia de difflib. Un cambio de número o de negación puede hacer que un elemento parecido sea `ambiguous`.

El esfuerzo sale de bandas editables y de qué entregables e hitos toca cada elemento:

- `format`: formato de salida de entregables existentes. Solo la última etapa. Por defecto 1-4 h por entregable.
- `pipeline`: cambia cómo se produce el trabajo. Etapa anterior, así que se rehace todo lo posterior. Por defecto 16-40 h más 4-10 h por cada entregable o hito abierto adicional.
- `quantity` se aplica a un cambio de cantidad. Por defecto, 1–3 h por unidad de diferencia antes del ajuste por ambigüedad.
- `content` se aplica a un solapamiento con un punto acordado que pide más. Por defecto, 4–12 h más 2–4 h por entregable afectado. El mínimo de cualquier estimación ambigua que proceda de las bandas se fija en cero.
- `given`: las horas que indiques en el elemento (`{text, hours}` con un número, `[min,max]` o `{min,max}`) se usan tal cual.

El trabajo añadido sin alcance comparable, un cambio de formato o de proceso reconocido ni horas indicadas queda `unestimated`. Se cuenta por separado y se excluye del total de horas. Puedes elegir `specify` para concretarlo y estimarlo aparte, o `defer` para aplazarlo. Los cambios estimados ofrecen `include`, `change_order` y `defer`.

### Idioma

Cada herramienta `drucker_*` acepta `lang` (`es` o `en`). La ruta de propuesta también admite `lang` y la interfaz envía `X-Lang` en sus peticiones a la API. Por defecto, los mensajes del servidor salen en inglés y las propuestas en castellano. Se conservan los códigos, los números y el texto del expediente. Las líneas del historial guardadas como claves de mensaje se traducen al leerlas.

La comparación explica cómo se clasificó cada elemento y por qué se le asignó una estimación. Para estimar importes hace falta un rango de tarifa por hora.

Bandas guardadas: Comparar alcance > Bandas de esfuerzo edita cada par [mín, máx] y lo guarda para todos los encargos (`GET`/`PUT /api/settings` con `bands`, MCP `drucker_settings`). Solo se guardan las partes cambiadas; «Volver a las de por defecto» (`bands: {}`) las borra. Las `bands` de una llamada siguen mandando sobre las guardadas, parte a parte, y cada comparación devuelve las `bands` que usó.

## Superficies

`faustus-plugin.json` declara el relevo de `production-order` a `production-brief`. Para comprobar el documento de producción, relee el encargo por ID y coteja el alcance, los supuestos y las referencias con la petición.

El esquema de `drucker_engagement_save` enumera los campos de cada tipo de elemento. Un punto de alcance nuevo requiere `title` y un supuesto nuevo requiere `text`.

- REST usa `/api/...`. Consulta la API en `/docs` o lee `/openapi.json`. La API rechaza las peticiones de modificación si el host de `Origin` del navegador difiere del indicado en `Host`. Crea el borrador con `POST /api/engagements/{id}/proposal`, descarga la propuesta en Markdown, HTML o DOCX con `GET /api/engagements/{id}/proposal.{ext}` y un paquete generado con `GET /api/packages/{id}/zip`.
- MCP (stdio). Ejecuta `python -m drucker.mcp_server` con el mismo entorno virtual. El puente puede listar las herramientas de Drucker antes de arrancar la app. Las llamadas van a `POST /api/agent/call` con el token de la app. Usa `DRUCKER_URL` si cambias el puerto HTTP local y `DRUCKER_TOKEN_FILE` si cambias la ruta del token. La URL por defecto es `http://127.0.0.1:5246` y el fichero de token por defecto es `mcp-token` en la carpeta seleccionada por `DRUCKER_DATA` o en la carpeta de datos por defecto del repositorio. Si usas `--data-dir` al arrancar la app, apunta el puente a la misma carpeta. `GET /api/agent/tools` lista las herramientas de la app por HTTP.

  Herramientas de Drucker. `drucker_engagements`, `drucker_engagement_get`, `drucker_engagement_save`, `drucker_item_save`, `drucker_item_delete`, `drucker_history`, `drucker_scope_compare`, `drucker_proposal`, `drucker_review`, `drucker_deliverable_save`, `drucker_version_add`, `drucker_comment_add`, `drucker_comment_status`, `drucker_deliver_select`, `drucker_package_verify`, `drucker_package`, `drucker_settings`, `drucker_example`, `drucker_bands_suggest`, `drucker_refs_resolve`, `drucker_synonyms`, `drucker_proposal_templates`, `drucker_scope_decide`, `drucker_change_orders`, `drucker_scope_check`. Las propuestas usan `proposal_list`, `proposal_get`, `proposal_ready`, `proposal_decide` y `proposal_undo`. Las herramientas de solo lectura declaran `readOnlyHint`. `drucker_item_delete` declara `destructiveHint`. `drucker_proposal` escribe un archivo con `docx`.
- Abrir por dirección. Los encargos, entregables, elementos y versiones guardadas tienen dirección de familia. El taller abre la vista y resalta el elemento. La revisión de un entregable elegible muestra resultados de la memoria central mediante el título guardado.
- El panel y el lanzador comunes del copiloto usan `/api/copilot/*`. `window.hoardCopilot` informa de la página, pestaña, encargo y entregable activos cuando están disponibles. `/api/copilot/info` devuelve los metadatos locales y el último destino detectado; el lanzador comprueba el destino al abrir el panel. `DRUCKER_FAUSTUS_URL` o la variable común `HOARD_FAUSTUS_URL` permiten cambiar la URL del relé.

## Datos

Tablas SQLite: `engagements`, `items` (alcance, hito, material, decisión, cobro, supuesto, pregunta, esfuerzo), `history`, `deliverables`, `versions`, `comments`, `packages`, `settings`. Los datos de ejemplo son inventados y se marcan como tales («Cooperativa Ejemplo S. L. (ficticia)»); se cargan desde la página Encargos.

## Pruebas

```
.venv/Scripts/python -m pytest -q
```

Las pruebas usan carpetas de datos temporales, respuestas simuladas de otras apps y archivos de muestra generados.

## Límites

- Las horas se estiman mediante reglas o las indica quien hace la petición. La comparación funciona sin modelo.
- El paquete necesita archivos locales. En los punteros de Atlas se puede comprobar la revisión actual si Atlas proporciona el hash. Usa la ruta local guardada si Atlas no está disponible.
- La validación estructural cubre ZIP, JSON, CSV, PDF, PNG, GLB, STL, DOCX, XLSX, SVG y MP4/M4V. Se pueden incluir otras extensiones sin comprobación de formato. La validación Khronos de un GLB requiere Vulcan.
- Las consultas en directo necesitan el Hub y la app propietaria. Drucker busca en Ledger por ventana de fechas o título y coteja el ID guardado con los resultados.
- La interfaz se sirve en `127.0.0.1` sin inicio de sesión. Las llamadas de agente usan el token de la app.

## Skills para los agentes que se conectan

El bloque `skills` de `faustus-plugin.json` solicita `engagement-proposal-and-delivery`, `writing-plans`, `pretask-interview`, `docs-release-review` y `studio-drucker-engagement-brief`. Si el puente MCP tiene skills en su colección local, las anuncia al conectar, las ofrece como prompts y expone `skills_list`, `skill_read`, `skills_library` y `skills_assign`. Gestiona la selección desde la pestaña Skills del Hub. Usa `DRUCKER_DATA_DIR` si el puente debe buscar su colección de skills en otra carpeta. Para desactivar las skills, usa `HOARD_SKILLS=0`.

## Memoria central

El bloque `x-knowledge` del manifiesto declara los tipos de escritura en la memoria central (ninguno) y los eventos que se pueden indexar (ninguno). El catálogo de solo lectura puede consultar `deliverables`, `engagements`, `items`, `versions`.

La herramienta de solo lectura `drucker_link_health` acepta una llamada HTTP autenticada sin argumentos. Devuelve el ID y la versión de la app sin consultar los expedientes.
