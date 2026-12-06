# Proyecto 7: evaluación técnica y guía de entrega

**Autor:** Carlos Upson  
**Caso:** búsqueda semántica sobre manuales de infraestructura  
**Fecha de pruebas:** 6 de diciembre de 2026, región us-east-2

## Caso, decisiones y patrón

El conjunto inicial son 300 manuales HTML sintéticos en diez temas. La meta es recuperar fragmentos relevantes para una pregunta, con origen y sección. S3 almacena originales y resultados, Step Functions coordina las Lambdas, Bedrock Titan V2 genera embeddings de 256 dimensiones y OpenSearch almacena los vectores. La ejecución inicial produjo 900 fragmentos y 900 vectores; los documentos posteriores de prueba no forman parte de esa cifra histórica.

```mermaid
flowchart LR
 A[HTML PDF DOCX] --> B[S3 originales]
 B --> C[Step Functions y Lambda]
 C --> D[Limpiar y extraer estructura]
 D --> E[Dividir y medir tokens con Titan]
 E --> F[Comparar vecinos y fusionar si coseno supera 0.93]
 F --> G[Embedding final y metadatos]
 G --> H[S3 procesados]
 H --> I[Lambda de indexación por lotes]
 I --> J[OpenSearch vectorial]
 J --> K[Snapshot a S3]
 C --> L[CloudWatch]
 I --> L
```

**Semantic Chunking Pattern:** el flujo incremental parte de secciones o páginas, calcula sus vectores y compara fragmentos vecinos. Si el coseno supera 0,93, calcula un nuevo embedding para el texto fusionado y conserva la fusión solo si su entrada no supera 150 tokens. Si Titan reporta más de 150 tokens, divide el texto y vuelve a medir. El límite incluye el encabezado enviado al modelo; el sufijo identificador del fragmento se añade después y no forma parte de esa entrada. Es una heurística local, no un algoritmo de segmentación semántica global. Las invocaciones adicionales elevan latencia y costo, por lo que el umbral y el tamaño deben ajustarse con una evaluación real.

**Elección de Titan y OpenSearch:** Titan V2 está disponible en la región y devuelve el conteo de tokens; 256 dimensiones reducen el tamaño del vector frente a 1024. En una muestra de 10 fragmentos y tres preguntas, Titan y Cohere acertaron 3/3; esto no demuestra superioridad general. El tiempo medido no es comparable porque Titan usó 13 solicitudes individuales y Cohere dos solicitudes por lotes. OpenSearch permite recuperación vectorial e integración posterior con RAG. Una consulta exploratoria combinó coincidencia textual y kNN, y devolvió documentos relacionados con copias de seguridad; los pesos no están calibrados y no se comparó su relevancia con otras estrategias. `python hybrid_search.py` reproduce la consulta y guarda `reports/v1/busqueda-hibrida.json`. No se ha implementado generación de respuestas RAG.

**Optimización:** el procesamiento inicial usa hasta cinco solicitudes simultáneas y la indexación incremental agrupa hasta 100 documentos de índice por operación bulk. Esto es concurrencia y agrupación de indexación, no una ejecución de Bedrock Batch Inference. La comparación con Cohere sí usó dos llamadas por lotes en la muestra. No se ha ejecutado un trabajo masivo de Bedrock Batch.

## Resultados y métricas

### Evaluación adicional del 6 de diciembre

Se compararon tres modalidades en OpenSearch con **20 preguntas elaboradas para el conjunto sintético, dos por cada uno de sus diez temas**. El criterio automático consideró relevante un resultado si el título del manual indicaba el tema esperado; solo se consultaron documentos `raw/manual-*`. No son juicios humanos por fragmento, ni evalúa una respuesta generada por RAG. Los tres métodos obtuvieron 15/20 aciertos en primer lugar y 15/20 entre los cinco primeros, con MRR@5 de 0,75 y cero errores de consulta. Las preguntas acertadas no son necesariamente las mismas entre métodos. La mediana de tiempo de búsqueda desde el cliente, sin generar el embedding, fue 71,22 ms para léxica, 63,09 ms para vectorial y 74,90 ms para híbrida. En varias preguntas ambiguas se recuperaron temas cercanos: por ejemplo, una pregunta sobre información respaldada obtuvo primero un manual de continuidad o despliegues. El reporte completo, con preguntas, etiquetas y resultados, está en S3 `reports/v1/evaluacion-relevancia-20.json`.

La prueba de carga fue controlada: **tres niveles de 10 segundos**, con 1, 3 y 5 clientes, cada uno limitado a dos solicitudes por segundo, sobre una instancia. Se generó un embedding previo y se excluyó su tiempo de las mediciones. No hubo calentamiento.

| Clientes | Consultas con resultado | p50 | p95 | Tasa observada |
| --- | --- | --- | --- | --- |
| 1 | 20/20 | 59,47 ms | 227,15 ms | 2/s |
| 3 | 60/60 | 38,88 ms | 108,81 ms | 6/s |
| 5 | 100/100 | 48,85 ms | 72,15 ms | 10/s |

Las 180 consultas devolvieron resultados; no hubo errores ni respuestas vacías. Las tasas fueron impuestas por el límite de los clientes y **no representan capacidad máxima**. Los percentiles proceden de muestras cortas y no prueban operación sostenida. El clúster estaba amarillo con un nodo y 10 shards sin asignar antes y después, sin tareas pendientes al terminar. Reporte S3: `reports/v1/carga-controlada-30s.json`. Las dos pruebas usaron 21 invocaciones de Titan y 261 tokens en total; bajo la hipótesis previa de USD 0,02 por millón, son aproximadamente USD 0,00000522 solo por tokens de embeddings, sin otros servicios ni cargos mínimos. Cost Explorer seguía mostrando USD 0 con estado estimado y sin desglose; no es el costo definitivo.

La política `bsg-copia-diaria` se consultó el 6 de diciembre a las 11:26–11:28 de Lima: estaba habilitada, en espera de creación, con primer disparo indicado para el **7 de diciembre a las 02:00, hora de Lima**. En el repositorio había únicamente el snapshot manual `indice-20261206-150632`, `SUCCESS`; por tanto **el automático aún no se había ejecutado**. Tras la hora programada debe consultarse `python snapshot_schedule.py status` y el repositorio; una política habilitada no garantiza que el primer intento termine correctamente.

| Indicador | Resultado observado | Alcance |
| --- | --- | --- |
| Ejecución inicial | 300 documentos, 900 fragmentos, 18 690 tokens, 16 s, cero errores registrados | HTML sintético; procesamiento inicial |
| Metadatos | 900 de 900 fragmentos completos; cero vacíos | Documento, título, sección, hash y modelo |
| Distribución | Mínimo 9, mediana 10, p95 16 y máximo 16 palabras | Los 900 fragmentos históricos, no tokens |
| Similitud vecina | 600 pares; coseno medio 0,3569, mediana 0,3785, ninguno por encima de 0,93 | Orden almacenado; no mide cohesión interna ni calidad RAGAS |
| Prueba real de tokens | 5 fragmentos: 79, 80, 80, 81 y 145 tokens | Un HTML sintético nuevo, no reprocesamiento de los 300 originales |
| Indexación de esa prueba | 5 fragmentos, 0 fallos, 1.558,6 ms | Registro EMF de una ejecución |
| Latencia de búsqueda | p95 de 287,37 ms con 5 solicitudes concurrentes | 20 consultas por nivel; excluye generación del embedding |

El reporte de distribución está en S3 `reports/v1/chunk-quality-distribution.json`. La prueba de tokens registró 1.782 tokens sumando **todas** las llamadas de prueba y candidatos, incluidos aquellos que se dividieron o no se fusionaron; no equivale a sumar solo los cinco fragmentos finales. El procesador registró lectura 142,8 ms, extracción 1,1 ms, embeddings 1.304,7 ms y escritura 65,6 ms. Son tiempos de una sola ejecución. Los logs EMF de CloudWatch incluyen duración, documentos, fragmentos, tokens y fallos del procesador; la indexadora registra duración, documentos, fragmentos y fallos. Los tiempos de etapas incompletas durante un error pueden quedar en cero.

La evaluación histórica de tres consultas sobre los 900 vectores no recuperó el tema esperado en primera posición. Por ello hay que ampliar y etiquetar las preguntas antes de afirmar una precisión general. Las dos comparaciones usaron conjuntos diferentes y no deben confundirse.

## Estimación de costos

Para orientar el presupuesto, con **una instancia t3.small.search, 10 GB gp3 y 730 horas/mes**, usando precios de referencia en Ohio de USD 0,036/h e hipótesis de USD 0,122/GB-mes, la proyección es **USD 26,28 + USD 1,22 = USD 27,50/mes** por nodo y almacenamiento. Fuentes: [precio de instancia en Ohio](https://cloudprice.net/aws/opensearch?filter=%5Et3%5C.&region=us-east-2) y [precios de OpenSearch de AWS](https://aws.amazon.com/opensearch-service/pricing/). Es una proyección parcial antes de créditos e impuestos: excluye S3 y versiones, snapshots, Bedrock, Lambda, Step Functions, CloudWatch, solicitudes y transferencias. No representa el costo total real del proyecto. Cost Explorer consultado el 6 de diciembre devolvió USD 0 y sin desglose, con indicador estimado; por posible demora no es evidencia de costo cero.

La ejecución inicial estimó 18.690 tokens a USD 0,02 por millón, equivalente a USD 0,000374 en embeddings y USD 0,000415 por 1.000 embeddings. La tarifa asumida y el número de invocaciones deben verificarse contra la factura y los precios vigentes. La prueba actual de 1.782 tokens, bajo la misma hipótesis, equivale a USD 0,00003564 solo en entrada de embeddings. Las alertas de presupuesto no detienen recursos.

## Docker, versiones y operación

El Dockerfile agrupa extracción, división, generación y metadatos en el procesador, y los módulos de indexación, en una imagen multietapa con usuario no root y pruebas integradas. El contenedor se usa para el flujo inicial; las funciones incrementales están desplegadas como Lambdas y no se ejecutaron en ECS. Las credenciales se obtienen del entorno de AWS, sin incluir secretos en la imagen.

El alta, reproceso y eliminación lógicos se demostraron en un HTML con 3, 2 y 0 fragmentos; cada operación exitosa deja auditoría en S3. S3 conserva versiones anteriores y archivos agregados, y las imágenes extraídas permanecen tras la eliminación. El snapshot manual se restauró a un índice independiente con 900 fragmentos. La política diaria de snapshots está habilitada a las 02:00 de Lima; su primer disparo programado todavía no se ha verificado. El reporte del snapshot y su restauración son distintos. Se necesita revisar retención, costos y estado del dominio.

## Limitaciones y lecciones para exponer

- Los datos son sintéticos, la infraestructura tiene un solo nodo y no se ha probado alta disponibilidad ni carga sostenida.
- Textract está denegado por una política de AWS Organizations. La prueba de PDF escaneado falló, y el OCR de imágenes tampoco está disponible; tablas e imágenes de Word sí se extrajeron. Los PDF con texto y DOCX simples sí se procesaron.
- El flujo incremental es manual y no transaccional; un fallo puede dejar un estado parcial. PDF de hasta 20 páginas y archivos de hasta 10 MiB; Word antiguo `.doc` y PDF cifrados no se admiten.
- Un embedding por fragmento y los intentos adicionales pueden encarecer la ingestión; medir la cantidad total de tokens es necesario para estimar costo. Un conjunto muy pequeño de preguntas no demuestra calidad general.
- Antes de apagar el dominio o borrar recursos, conservar lo necesario para la exposición y validar la restauración y los costos de almacenamiento. El índice restaurado ocupa espacio adicional.

## Trazabilidad de los doce componentes

1. Caso y KPIs: descritos arriba; costo total real aún sin desglose fiable.
2. Modelo e infraestructura: Titan V2, AWS y comparación pequeña documentados.
3. Patrón: regla semántica, diagrama y compromisos documentados; evaluación limitada.
4. Docker: imagen multietapa con módulos; ECS no desplegado.
5. Orquestación: Step Functions y Lambda con reintentos; tolerancia completa no demostrada.
6. Arquitectura: diagrama Mermaid y servicios implementados.
7. ETL y chunking: limpieza y tokens en flujo incremental; muestra histórica conserva método original.
8. Embeddings: 256 dimensiones, S3/OpenSearch, concurrencia y costo parcial; Batch Inference no probado.
9. Índice: OpenSearch, muestra de latencia y consulta híbrida exploratoria; generación RAG y evaluación de relevancia híbrida no probadas.
10. Versionamiento: manifiestos, auditoría, operaciones y snapshot manual restaurado; primera ejecución automática prevista para el 7 de diciembre a las 02:00 de Lima, aún pendiente al momento de la revisión.
11. Observabilidad: logs EMF por etapa y por indexador; no hay costo total del proyecto atribuido.
12. Documentación: README, guía de usuario y administración, esta ficha y presentación; se indican límites y lecciones.

