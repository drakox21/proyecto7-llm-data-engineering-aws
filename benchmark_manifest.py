"""Registra el estado del índice y mide una pequeña muestra de búsquedas."""
import hashlib
import json
import statistics
import time
from datetime import datetime, timezone
from lifecycle import BUCKET, INDEX, es, request, s3, session

bedrock = session.client('bedrock-runtime')
result = request('/' + INDEX + '/_search', {
    'size': 10000,
    'track_total_hits': True,
    '_source': ['document_id', 'section', 'source_sha256', 'vector'],
    'query': {'match_all': {}}
})
hits = result['hits']['hits']
total = result['hits']['total']['value']
if total != len(hits):
    raise RuntimeError('El índice supera el límite de 10000 fragmentos de este prototipo')
documents = {}
for hit in hits:
    source = hit['_source']
    if 'vector' not in source:
        raise ValueError('Fragmento sin vector: ' + hit['_id'])
    doc, digest = source['document_id'], source['source_sha256']
    if doc in documents and documents[doc] != digest:
        raise ValueError('Varias versiones activas del mismo documento')
    documents[doc] = digest
signature = hashlib.sha256(json.dumps(sorted(documents.items()), ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
question = 'Como recuperar informacion usando copias de seguridad?'
answer = json.loads(bedrock.invoke_model(modelId='amazon.titan-embed-text-v2:0',
    body=json.dumps({'inputText': question, 'dimensions': 256, 'normalize': True}))['body'].read())
query = {'size': 3, '_source': ['document_id', 'title', 'section'],
         'query': {'knn': {'vector': {'vector': answer['embedding'], 'k': 3}}}}
latencies = []
for _ in range(5):
    start = time.perf_counter()
    response = request('/' + INDEX + '/_search', query)
    latencies.append(round((time.perf_counter() - start)*1000, 2))
now = datetime.now(timezone.utc)
manifest = {'created_utc': now.isoformat(), 'index': INDEX, 'documents': len(documents),
            'chunks': total, 'embeddings': len(hits), 'dataset_sha256': signature,
            'benchmark': {'query': question, 'requests': 5, 'latency_ms': latencies,
                          'median_ms': round(statistics.median(latencies), 2),
                          'method': 'client-side elapsed time; sequential warm searches; excludes embedding generation',
                          'top_titles': [h['_source'].get('title') for h in response['hits']['hits']]}}
key = 'manifests/index_versions/' + now.strftime('%Y%m%dT%H%M%S%fZ') + '.json'
s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps(manifest, indent=2, ensure_ascii=False).encode(), ContentType='application/json')
print(json.dumps({'manifest_key': key, **manifest}, ensure_ascii=False))

