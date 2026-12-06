"""Compara dos dimensiones de Titan V2 en una muestra pequeña etiquetada."""
import json
import math
import time
from lifecycle import BUCKET, s3, session

modelos = [256, 1024]
bedrock = session.client('bedrock-runtime')
items = json.loads(s3.get_object(Bucket=BUCKET, Key='processed/v1/chunks.json')['Body'].read())
items = [x for x in items if x['document_id'] in {'raw/manual-%03d.html' % i for i in range(1, 11)} and x['section'] == 'Procedimiento']
if len(items) != 10:
    raise RuntimeError('Se requieren los diez documentos originales y su sección Procedimiento')
queries = [('Como restaurar una copia de seguridad?', 'copias de seguridad'),
           ('Como proteger acceso con autenticacion multifactor?', 'identidad'),
           ('Como revisar alertas y metricas?', 'monitoreo')]

def embed(dimensions, text):
    payload = {'inputText': text, 'dimensions': dimensions, 'normalize': True}
    data = json.loads(bedrock.invoke_model(modelId='amazon.titan-embed-text-v2:0', body=json.dumps(payload))['body'].read())
    vector = data['embedding']
    norm = math.sqrt(sum(x*x for x in vector))
    return [x/norm for x in vector], data['inputTextTokenCount']

report = {'scope': '10 fragmentos sintéticos, 3 preguntas etiquetadas; no representa rendimiento general', 'models': []}
for dimensions in modelos:
    start, tokens = time.perf_counter(), 0
    vectors = []
    for item in items:
        v, n = embed(dimensions, item['section'] + '. ' + item['text'])
        vectors.append(v); tokens += n
    results = []
    for query, target in queries:
        v, n = embed(dimensions, query); tokens += n
        scores = [sum(a*b for a,b in zip(v, candidate)) for candidate in vectors]
        title = items[max(range(len(scores)), key=scores.__getitem__)]['title']
        results.append({'query': query, 'expected_topic': target, 'top_title': title, 'correct': target in title})
    report['models'].append({'model': 'amazon.titan-embed-text-v2:0', 'dimensions': len(vectors[0]), 'embedding_calls': 13,
                             'tokens': tokens, 'seconds': round(time.perf_counter()-start, 2),
                             'top1_correct': sum(r['correct'] for r in results), 'queries': results})
key = 'reports/v1/comparacion-embeddings.json'
s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps(report, ensure_ascii=False, indent=2).encode(), ContentType='application/json')
print(json.dumps({'report_key': key, **report}, ensure_ascii=False))

