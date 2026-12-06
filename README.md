# Pipeline documental para LLM en AWS

**Autor: Carlos Upson**

Prototipo académico de ingeniería de datos para búsqueda semántica sobre manuales de infraestructura. Genera documentos sintéticos, extrae secciones, calcula embeddings con Amazon Titan Text Embeddings V2 y los indexa en Amazon OpenSearch. Implementado para el [Proyecto 7 de Diseño de Infraestructura Escalable](https://github.com/arojaspa76/Repo-Diseno-Infraestructura-Escalable/blob/main/projects/Proyecto7_LLM_Data_Engineering_Pipeline.md).

Consulta [ENTREGA.md](ENTREGA.md) para la rúbrica, métricas verificadas, decisiones técnicas y estimación de costos con sus límites.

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

El procesamiento inicial usa `pipeline.py`: crea 300 manuales HTML simulados y divide cada uno en secciones. Genera vectores normalizados de 256 dimensiones y compara secciones vecinas, fusionándolas si su similitud coseno supera 0,93. Guarda los fragmentos y el manifiesto en S3. `indexer.py` crea el índice vectorial y carga los fragmentos; también ejecuta una consulta de ejemplo. `deploy.py` configura la Lambda de procesamiento y Step Functions; `link-index.py` añade la Lambda de indexación. El procesador incremental actual limpia HTML con `etl.py`, normaliza Unicode NFC y usa el conteo real de Titan para limitar a 150 tokens la entrada de cada fragmento. Fusiona vecinos con similitud superior a 0,93 si el texto combinado también cumple el límite y recalcula su embedding. El sufijo de identificación se añade después de generar el embedding. El procesamiento inicial histórico no utilizó este límite de tokens.

## Resultados observados

- 300 documentos sintéticos, 900 fragmentos y 900 embeddings; 18 690 tokens, 16 segundos y cero errores registrados en el procesamiento inicial.
- Ejecución independiente de Step Functions: 300 documentos y 900 fragmentos en 23,637 segundos. Posteriormente, una prueba integral de dos documentos produjo e indexó seis fragmentos.
- Una consulta sobre copias de seguridad devolvió manuales relacionados. Tres consultas de evaluación preliminar no obtuvieron el tema esperado en el primer resultado; la calidad requiere mejoras y evaluación más amplia.
- Los 18 690 tokens de embeddings iniciales se estimaron en USD 0,000374 usando USD 0,02 por millón de tokens. Es solo una estimación de esa operación, no el costo total.

## Archivos

- `pipeline.py`: generación de datos, extracción, embeddings y manifiesto.
- `etl.py`, `token_chunking.py` y `processor_lambda.py`: extracción, límite real de tokens, embeddings y métricas.
- `quality_distribution.py`: distribución y heurísticas del conjunto inicial.
- `hybrid_search.py`: consulta exploratoria que combina coincidencia textual y kNN.
- `evaluacion_entrega.py`: 20 preguntas etiquetadas y carga controlada de 30 segundos.
- `snapshot_schedule.py`: configuración y consulta de la política diaria de snapshots.
- `deploy_processor.py` y `demo_formats.py`: actualización del procesador y generación de documentos de prueba.
- `test_etl.py`: pruebas de limpieza y división de texto.
- `benchmark_manifest.py`: manifiesto del índice y muestra de latencias.
- `compare_embeddings.py`: comparación pequeña de las dimensiones 256 y 1024 de Titan V2.
- `advanced_validation.py`: snapshot nativo y restauración separada, comparación de modelos y prueba de carga acotada.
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
python -m pip install -r requirements.txt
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

Desde CloudShell, con `PROJECT_BUCKET` y la región configurados, se operan documentos individuales HTML, PDF con texto o DOCX. El flujo se inicia de forma manual mediante el script, no por un portal ni por un evento automático de S3.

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

El procesamiento inicial `pipeline.py` sigue limitado al HTML sintético; el flujo incremental admite PDF y DOCX. El código integra Textract para OCR, pero en esta cuenta una política de control de la organización deniega el servicio: el OCR de PDF escaneados permanece bloqueado. Se rechazan PDF cifrados y Word antiguo .doc. DOCX extrae párrafos y filas de tablas y guarda imágenes en S3; no procesa encabezados ni pies. El tamaño máximo es 10 MiB y el PDF admite hasta 20 páginas. La comparación de modelos y la prueba de carga son exploratorias y pequeñas; no se han realizado pruebas de alta disponibilidad ni una evaluación estadística amplia. La Lambda incremental emite métricas EMF automáticamente; las métricas de la ejecución inicial fueron publicadas manualmente.

## PDF, DOCX y snapshots programados

El 6 de diciembre de 2026 se desplegó la Lambda con `pypdf` y se probaron cuatro casos de extracción. Dos documentos sintéticos, `raw/demo-formato.pdf` y `raw/demo-formato.docx`, recorrieron S3, Step Functions, Lambda, Bedrock y OpenSearch; cada uno produjo un fragmento indexado y fue reprocesado correctamente. El índice cuenta con 902 fragmentos tras esas pruebas. El procesamiento inicial de 300 HTML y 900 fragmentos es una cifra histórica, anterior a estos documentos de prueba.

```bash
python -m pip install -r requirements.txt
python demo_formats.py
python lifecycle.py add raw/ejemplo.pdf --file ejemplo.pdf
python lifecycle.py reprocess raw/ejemplo.docx --file ejemplo.docx
python lifecycle.py inspect raw/ejemplo.pdf
python lifecycle.py delete raw/ejemplo.pdf
```

Use `add` solo para claves nuevas y `reprocess` o `delete` para claves existentes. Se valida la estructura antes de sobrescribir el original; si el procesamiento posterior falla, la carga puede quedar parcialmente aplicada. La eliminación es lógica y conserva versiones de S3 e imágenes extraídas. Si Textract deniega el OCR del PDF, el procesamiento falla sin indexar texto inventado. Consulte la ejecución de Step Functions antes de reintentar.

Para actualizar únicamente la Lambda existente desde CloudShell, instala primero las dependencias y prepara el paquete con `processor_lambda.py` como `lambda_function.py`, `etl.py`, `token_chunking.py` y el directorio `pypdf` en la raíz del ZIP. Después ejecuta `python deploy_processor.py processor-formats.zip`. No es necesario ejecutar `deploy.py` ni recrear la máquina de estados para esta actualización.

La política nativa `bsg-copia-diaria` está habilitada en OpenSearch 2.17 y programa una copia de `bsg-manuales-v1` en el repositorio S3 `bsg-proyecto7` diariamente a las **02:00, hora de Lima**. El primer disparo programado todavía no se ha verificado; la copia manual y su restauración fueron verificadas por separado. Consultar con `python snapshot_schedule.py status`. OpenSearch mostró los valores predeterminados de eliminación `min_count=1`, `max_count=400`; no hay límite por edad configurado. Las copias y las versiones del bucket pueden generar almacenamiento adicional, por lo que debe revisarse la retención y el gasto. La política depende de que el dominio continúe activo y saludable.

## Tablas e imágenes de Word y OCR

Las tablas DOCX se convierten en filas de texto separadas por `|`. Las imágenes incluidas en `word/media/` se guardan en `processed/media/<sha256-del-documento>/<sha256-de-la-imagen>.<extensión>` y su referencia aparece en un fragmento indexado. El procesador intenta reconocer texto en imágenes PNG y JPEG de hasta 5 MiB con Textract. Si el acceso se deniega conserva la imagen y registra explícitamente que el OCR no está disponible. Otros formatos se conservan sin OCR; no se generan descripciones visuales. Se admiten hasta 20 imágenes y 20 MiB de contenido multimedia descomprimido por DOCX. Las tablas anidadas y la estructura avanzada no se han validado.

Se probó `raw/demo-tabla-imagen.docx` en AWS: el documento produjo cuatro fragmentos, incluidas dos filas de una tabla y una referencia a una imagen PNG de 26 883 bytes guardada en S3. La lectura OCR de esa imagen fue denegada por permisos. Cinco pruebas unitarias pasaron en CloudShell. `demo_ocr.py` genera los documentos de prueba y requiere instalar `pillow` y `python-docx` únicamente para generarlos.

El código de OCR de PDF envía el PDF en S3 a Textract asíncrono cuando alguna página carece de texto extraíble y conserva el texto por página. En la prueba real, AWS devolvió `AccessDeniedException` con una denegación explícita en la política de control de servicios de la organización para `textract:StartDocumentTextDetection`. El archivo `raw/demo-escaneado.pdf` quedó cargado, pero la ejecución falló y no quedó indexado; el OCR no está verificado. El administrador de AWS Organizations debe revisar la política aplicable y permitir las operaciones necesarias de Textract si corresponde; un permiso IAM adicional no anula una denegación explícita. Luego se puede ejecutar `python lifecycle.py reprocess raw/demo-escaneado.pdf`. El trabajo OCR tiene un límite de espera de 80 segundos por intento y puede generar cargos por página.

## Snapshot, comparación y carga (6 de diciembre de 2026)

**Actualización:** al consultar el 6 de diciembre, la política automática estaba habilitada y su primer disparo estaba previsto para el 7 de diciembre a las 02:00 en Lima; solo existía la copia manual. Una evaluación posterior de 20 preguntas sintéticas obtuvo 15/20 aciertos del tema en el primer resultado para cada una de las búsquedas léxica, vectorial e híbrida. Una carga limitada de 30 segundos produjo 180/180 consultas con resultado, con p95 de 72,15 ms al nivel de cinco clientes y una tasa impuesta de 10 solicitudes por segundo. Estos ensayos no demuestran calidad general ni capacidad máxima. Detalles, supuestos y limitaciones en [ENTREGA.md](ENTREGA.md); reportes en S3 `reports/v1/evaluacion-relevancia-20.json` y `reports/v1/carga-controlada-30s.json`.

El repositorio nativo `bsg-proyecto7` de OpenSearch guarda copias en el prefijo `snapshots/opensearch/` del bucket del proyecto. El snapshot `indice-20261206-150632` terminó en `SUCCESS`. La restauración en el índice independiente `bsg-restauracion-20261206150655` recuperó 900 fragmentos, iguales al recuento del índice original, con un fragmento de índice restaurado correctamente. La validación comprueba el recuento, no la igualdad completa del contenido ni la búsqueda restaurada. El índice restaurado se conserva para la demostración y ocupa almacenamiento adicional. `reports/v1/snapshot.json` registra la captura y `reports/v1/restauracion.json` la validación: el primer archivo representa el estado anterior a la prueba de restauración.

La comparación utilizó 10 fragmentos de procedimientos sintéticos y tres preguntas etiquetadas, con vectores de 256 dimensiones y similitud coseno. Titan Text Embeddings V2 y Cohere Embed v4 acertaron 3 de 3 resultados en primer lugar. Titan realizó 13 llamadas individuales (1,35 s) y Cohere dos llamadas por lotes (0,46 s), por lo que los tiempos no son una comparación equivalente de latencia. Se usó el perfil regional `us.cohere.embed-v4:0`. Los datos y resultados están en `reports/v1/comparacion-modelos.json`; esta muestra no permite concluir superioridad general.

Se ejecutaron 20 búsquedas por nivel, con 1, 3 y 5 solicitudes concurrentes, contra una instancia, sin calentamiento y excluyendo la generación del embedding. Las 60 búsquedas devolvieron resultados. Los tiempos son del cliente y la tasa es observada para cada ráfaga, no una capacidad garantizada.

| Concurrencia | Correctas | p50 | p95 | Consultas por segundo |
| --- | --- | --- | --- | --- |
| 1 | 20/20 | 24,79 ms | 151,70 ms | 5,66 |
| 3 | 20/20 | 28,52 ms | 51,25 ms | 17,16 |
| 5 | 20/20 | 181,77 ms | 287,37 ms | 24,26 |

Informe: `reports/v1/prueba-carga.json`. Con solo 20 mediciones por nivel, los percentiles son sensibles a valores extremos y no sustituyen una prueba sostenida de capacidad.

Para reproducir desde CloudShell, con permisos apropiados y las variables `PROJECT_BUCKET` y `AWS_DEFAULT_REGION` configuradas:

```bash
python advanced_validation.py snapshot
python advanced_validation.py restore --snapshot-name NOMBRE_DEL_SNAPSHOT
python advanced_validation.py compare
python advanced_validation.py load
```

El snapshot crea o reutiliza un rol IAM del proyecto con permisos sobre el prefijo de copias y registra el repositorio; requiere `iam:PassRole`. La restauración crea un índice nuevo con nombre temporal y lo conserva para inspección. Estas operaciones y el dominio OpenSearch pueden generar costos; después de la presentación revisa los recursos y retención en AWS. No ejecutar las pruebas de carga sobre un entorno de producción sin ajustar sus límites.

Los servicios AWS pueden generar cargos; OpenSearch sigue cobrando mientras el dominio esté activo. Los presupuestos y alertas no detienen recursos automáticamente. Consulta los precios vigentes y elimina los recursos de prueba cuando ya no se necesiten, tras conservar la información que corresponda.

