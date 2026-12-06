# Pipeline documental para LLM en AWS

Prototipo académico de ingeniería de datos para búsqueda semántica sobre manuales de infraestructura. Genera documentos sintéticos, extrae secciones, calcula embeddings con Amazon Titan Text Embeddings V2 y los indexa en Amazon OpenSearch. Implementado para el [Proyecto 7 de Diseño de Infraestructura Escalable](https://github.com/arojaspa76/Repo-Diseno-Infraestructura-Escalable/blob/main/projects/Proyecto7_LLM_Data_Engineering_Pipeline.md).

## Arquitectura y funcionamiento

```mermaid
flowchart LR
 A[Manuales HTML sintéticos] --> B[S3: raw]
 B --> C[Extracción de secciones]
 C --> D[Bedrock: Titan Embeddings V2]
 D --> E[S3: fragmentos y manifiesto]
 E --> F[OpenSearch: índice vectorial]
 B --> G[Step Functions: Map y reintentos]
 G --> H[Lambda: procesa cada documento]
 H --> I[S3: resultados incrementales]
 I --> J[Lambda: indexación]
 J --> F
```

El procesamiento inicial usa `pipeline.py`: crea 300 manuales HTML simulados y divide cada uno en secciones. Genera vectores normalizados de 256 dimensiones y compara secciones vecinas, fusionándolas si su similitud coseno supera 0,93. Guarda los fragmentos y el manifiesto en S3. `indexer.py` crea el índice vectorial y carga los fragmentos; también ejecuta una consulta de ejemplo. `deploy.py` configura la Lambda de procesamiento y Step Functions; `link-index.py` añade la Lambda de indexación. El procesador incremental limpia HTML con `etl.py`, normaliza Unicode NFC y limita los fragmentos a 150 palabras; fusiona secciones adyacentes si su similitud supera 0,93 y el resultado no supera ese límite. Las palabras son una aproximación, no un recuento exacto de tokens.

## Resultados observados

- 300 documentos sintéticos, 900 fragmentos y 900 embeddings; 18 690 tokens, 16 segundos y cero errores registrados en el procesamiento inicial.
- Ejecución independiente de Step Functions: 300 documentos y 900 fragmentos en 23,637 segundos. Posteriormente, una prueba integral de dos documentos produjo e indexó seis fragmentos.
- Una consulta sobre copias de seguridad devolvió manuales relacionados. Tres consultas de evaluación preliminar no obtuvieron el tema esperado en el primer resultado; la calidad requiere mejoras y evaluación más amplia.
- Los 18 690 tokens de embeddings iniciales se estimaron en USD 0,000374 usando USD 0,02 por millón de tokens. Es solo una estimación de esa operación, no el costo total.

## Archivos

- `pipeline.py`: generación de datos, extracción, embeddings y manifiesto.
- `etl.py` y `processor_lambda.py`: limpieza HTML, fragmentación incremental, embeddings y métricas.
- `test_etl.py`: pruebas de limpieza y división de texto.
- `benchmark_manifest.py`: manifiesto del índice y muestra de latencias.
- `compare_embeddings.py`: comparación pequeña de las dimensiones 256 y 1024 de Titan V2.
- `indexer.py`: creación y carga del índice y consulta de ejemplo.
- `deploy.py`: despliegue inicial de Lambda, roles y Step Functions.
- `link-index.py`: Lambda de indexación y conexión al flujo.
- `lifecycle.py`: alta, reprocesamiento, eliminación lógica e inspección de un documento.
- `lifecycle_indexer.py`: Lambda que sustituye los fragmentos anteriores del documento.
- `quality.py` y `quality-context.py`: exploración preliminar de calidad.
- `Dockerfile`: imagen multietapa sin usuario root; ejecuta el procesamiento inicial.

## Requisitos y ejecución

Se requiere Python 3.12, `boto3` y `urllib3`, credenciales AWS disponibles por los mecanismos estándar de AWS, permisos apropiados, acceso al modelo Titan, un bucket S3 y un dominio OpenSearch existente. Los scripts están orientados a `us-east-2` y al dominio `bsg-llm-demo`. El dominio debe permitir solicitudes firmadas de la identidad correspondiente. Los scripts de despliegue crean o modifican recursos e IAM; revisa sus políticas y nombres antes de ejecutarlos. La infraestructura de S3, OpenSearch y presupuestos se preparó por separado y estos scripts no la crean automáticamente.

```bash
python -m pip install boto3 urllib3
export AWS_DEFAULT_REGION=us-east-2
export PROJECT_BUCKET="nombre-de-tu-bucket"
export AWS_ACCOUNT_ID="tu-id-de-cuenta"
python pipeline.py generate
python pipeline.py process
python indexer.py
python deploy.py
python link-index.py
```

`generate` escribe 300 objetos bajo `raw/`; `process` guarda `processed/v1/chunks.json` y `manifests/v1.json`. La indexación escribe en `bsg-manuales-v1`. Las ejecuciones pueden modificar recursos o datos existentes; usa un entorno de prueba. Para Step Functions, el evento es por ejemplo:

```json
{"documents":[{"key":"raw/manual-001.html"},{"key":"raw/manual-002.html"}]}
```

La imagen Docker v2 se construyó y ejecutó dos pruebas de extracción correctamente; no se desplegó en ECS. Para construirla: `docker build -t bsg-proyecto7 .`.

## Altas, reprocesamiento y eliminación

Desde CloudShell, con `PROJECT_BUCKET` y la región configurados, se operan documentos individuales con HTML del formato sintético del proyecto. El flujo se inicia de forma manual mediante el script, no por un portal ni por un evento automático de S3.

```bash
python lifecycle.py add raw/ejemplo.html --file ejemplo-v1.html
python lifecycle.py reprocess raw/ejemplo.html --file ejemplo-v2.html
python lifecycle.py inspect raw/ejemplo.html
python lifecycle.py delete raw/ejemplo.html
```

El alta carga el HTML, ejecuta Step Functions y verifica el número de fragmentos indexados. El reprocesamiento puede recibir otro archivo o volver a procesar el actual; elimina del índice las secciones antiguas y carga las nuevas. La eliminación retira los fragmentos de OpenSearch y crea marcadores de eliminación para el original y la salida incremental de S3. Cada operación exitosa escribe un registro en `manifests/changes/` con fecha, acción, recuentos y, para alta o reprocesamiento, hash y ejecución. El bucket tiene versionado: las versiones anteriores permanecen y pueden generar cargos. La salida histórica agregada `processed/v1/chunks.json`, los manifiestos y los reportes anteriores no se modifican; por ello no es una purga definitiva de todos los rastros.

Prueba realizada: alta con **3** fragmentos, reprocesamiento con **2** (se eliminó una sección antigua) y eliminación con **0** fragmentos y documento inactivo. Se conservaron dos versiones del original y un marcador de eliminación en S3.

El proceso es secuencial y no transaccional: no ejecutar operaciones simultáneas sobre un mismo documento. Si falla una operación, puede quedar un estado parcial entre S3 y OpenSearch; revise el estado con `inspect`, el historial de Step Functions y repita el reprocesamiento o la eliminación después de corregir la causa. La indexación sustituye temporalmente fragmentos antiguos antes de completar los nuevos, por lo que puede haber una ventana sin resultados. La eliminación lógica requiere permisos de borrado en S3 y OpenSearch. No es un procedimiento de borrado legal o definitivo.

## Validación, observabilidad y registro del índice

La prueba en AWS cargó un HTML con encabezado, tabla y pie. El resultado conservó dos párrafos de contenido; el reprocesamiento mantuvo dos fragmentos y la eliminación dejó cero. Dos pruebas unitarias pasaron en local y en la imagen Docker v2. La Lambda emite en sus registros CloudWatch métricas EMF de documentos, fragmentos, tokens, fallos y duración por documento; se verificaron eventos con dos fragmentos y cero fallos.

`python benchmark_manifest.py` guarda un manifiesto fechado en `manifests/index_versions/` con documentos, fragmentos, embeddings, firma SHA-256 del conjunto de identificadores y hashes, y una muestra de cinco consultas consecutivas. La captura verificada registró 300 documentos y 900 vectores. Las latencias de cliente fueron 211,64; 28,10; 30,43; 18,76 y 26,10 ms, con mediana 28,10 ms. La medición excluye la generación del embedding de la pregunta, usa una sola consulta repetida y no es un benchmark de carga. No realizar cambios simultáneos en el índice durante la captura. El manifiesto no es una copia restaurable del índice y está limitado a 10 000 fragmentos.

En la ejecución inicial, 18 690 tokens y 900 embeddings equivalen aproximadamente a **USD 0,000415 por 1 000 embeddings**, suponiendo USD 0,02 por millón de tokens; es una estimación de esa ejecución y no incluye otros servicios.

La comparación de `compare_embeddings.py` usó 10 fragmentos sintéticos y tres preguntas etiquetadas. Titan V2 con 256 y con 1024 dimensiones acertó 3 de 3 en esa muestra. Se hicieron 13 invocaciones por configuración, con 303 tokens y tiempos de 1,37 y 1,42 segundos respectivamente. El resultado se guardó en `reports/v1/comparacion-embeddings.json`. Es una prueba pequeña de configuraciones del mismo modelo, no una comparación entre modelos ni evidencia de calidad general. Titan V1 no apareció en el catálogo de la región usada.

## Límites y costos

El procesamiento inicial `pipeline.py` sigue limitado al HTML sintético. El procesador incremental usa HTMLParser con reglas simples; PDF y Word no están implementados. No se crean snapshots restaurables ni versiones independientes del índice. La evaluación de búsqueda y la medición de latencia son muestras pequeñas; no se han realizado pruebas de alta disponibilidad ni una comparación formal de modelos. La Lambda incremental emite métricas EMF automáticamente; las métricas de la ejecución inicial fueron publicadas manualmente. El límite de 150 palabras no es una medición exacta de tokens.

Los servicios AWS pueden generar cargos; OpenSearch sigue cobrando mientras el dominio esté activo. Los presupuestos y alertas no detienen recursos automáticamente. Consulta los precios vigentes y elimina los recursos de prueba cuando ya no se necesiten, tras conservar la información que corresponda.

