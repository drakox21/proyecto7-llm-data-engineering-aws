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

El procesamiento inicial usa `pipeline.py`: crea 300 manuales HTML simulados y divide cada uno en secciones. Genera vectores normalizados de 256 dimensiones y compara secciones vecinas, fusionándolas si su similitud coseno supera 0,93. Guarda los fragmentos y el manifiesto en S3. `indexer.py` crea el índice vectorial y carga los fragmentos; también ejecuta una consulta de ejemplo. `deploy.py` configura la Lambda de procesamiento y Step Functions; `link-index.py` añade la Lambda de indexación. La Lambda de procesamiento divide por secciones y **no aplica** la fusión semántica del procesamiento inicial.

## Resultados observados

- 300 documentos sintéticos, 900 fragmentos y 900 embeddings; 18 690 tokens, 16 segundos y cero errores registrados en el procesamiento inicial.
- Ejecución independiente de Step Functions: 300 documentos y 900 fragmentos en 23,637 segundos. Posteriormente, una prueba integral de dos documentos produjo e indexó seis fragmentos.
- Una consulta sobre copias de seguridad devolvió manuales relacionados. Tres consultas de evaluación preliminar no obtuvieron el tema esperado en el primer resultado; la calidad requiere mejoras y evaluación más amplia.
- Los 18 690 tokens de embeddings iniciales se estimaron en USD 0,000374 usando USD 0,02 por millón de tokens. Es solo una estimación de esa operación, no el costo total.

## Archivos

- `pipeline.py`: generación de datos, extracción, embeddings y manifiesto.
- `indexer.py`: creación y carga del índice y consulta de ejemplo.
- `deploy.py`: despliegue inicial de Lambda, roles y Step Functions.
- `link-index.py`: Lambda de indexación y conexión al flujo.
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

En la ejecución inicial, la construcción y prueba de la imagen Docker fue satisfactoria; no se desplegó en ECS. Para construirla: `docker build -t bsg-proyecto7 .`.

## Límites y costos

El extractor usa expresiones regulares para el HTML sintético específico, no un parser general; PDF y Word no están implementados. El flujo incremental no implementa eliminación completa ni versionamiento automatizado del índice, y no se han realizado benchmarks representativos ni pruebas de alta disponibilidad. Las métricas de demostración de CloudWatch se publicaron manualmente. La comparación formal de modelos y la evaluación rigurosa de recuperación permanecen pendientes.

Los servicios AWS pueden generar cargos; OpenSearch sigue cobrando mientras el dominio esté activo. Los presupuestos y alertas no detienen recursos automáticamente. Consulta los precios vigentes y elimina los recursos de prueba cuando ya no se necesiten, tras conservar la información que corresponda.

