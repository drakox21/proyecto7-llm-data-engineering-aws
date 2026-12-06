"""Lambda indexadora: sustituye todas las secciones previas de cada documento."""
import hashlib
import json
import os
import time
import boto3
import urllib3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

S3 = boto3.client('s3')
SESSION = boto3.Session()
HTTP = urllib3.PoolManager()
BUCKET = os.environ['BUCKET']
ENDPOINT = os.environ['ENDPOINT']
REGION = os.environ.get('AWS_REGION', 'us-east-2')
INDEX = 'bsg-manuales-v1'


def request(path, payload):
    url = 'https://' + ENDPOINT + path
    data = payload if isinstance(payload, str) else json.dumps(payload)
    req = AWSRequest(method='POST', url=url, data=data,
                     headers={'Content-Type': 'application/json'})
    SigV4Auth(SESSION.get_credentials().get_frozen_credentials(), 'es', REGION).add_auth(req)
    prepared = req.prepare()
    result = HTTP.request('POST', url, body=prepared.body, headers=dict(prepared.headers))
    if result.status >= 300:
        raise RuntimeError('OpenSearch HTTP %s: %s' % (result.status, result.data.decode()[:500]))
    return json.loads(result.data)


def _index(event, context):
    chunks = []
    for item in event:
        doc = item['source']
        records = json.loads(S3.get_object(Bucket=BUCKET, Key=item['output'])['Body'].read())
        if not records or any(row['document_id'] != doc for row in records):
            raise ValueError('Salida vacía o con identificador inconsistente: ' + doc)
        chunks.extend(records)
    # Al reprocesar se eliminan también las secciones que ya no existen.
    for doc in {item['source'] for item in event}:
        deleted = request('/' + INDEX + '/_delete_by_query?refresh=true',
                          {'query': {'term': {'document_id': doc}}})
        if deleted.get('timed_out') or deleted.get('failures'):
            raise RuntimeError('No se pudieron limpiar todos los fragmentos: ' + doc)
    for start in range(0, len(chunks), 100):
        lines = []
        for item in chunks[start:start + 100]:
            ident = hashlib.sha256((item['document_id'] + '|' + item['section']).encode()).hexdigest()
            lines.extend([json.dumps({'index': {'_index': INDEX, '_id': ident}}), json.dumps(item)])
        result = request('/_bulk', '\n'.join(lines) + '\n')
        if result.get('errors'):
            raise RuntimeError('Error en indexación: ' + json.dumps(result)[:500])
    request('/' + INDEX + '/_refresh', {})
    return {'documents': len(event), 'chunks_indexed': len(chunks)}


def handler(event, context):
    start = time.monotonic()
    result = None
    try:
        result = _index(event, context)
        return result
    finally:
        metrics = {'DocumentsIndexed': (result or {}).get('documents', 0),
                   'ChunksIndexed': (result or {}).get('chunks_indexed', 0),
                   'IndexFailures': int(result is None),
                   'IndexDurationMs': round((time.monotonic()-start)*1000, 1)}
        metrics['_aws'] = {'Timestamp': int(time.time()*1000), 'CloudWatchMetrics': [{
            'Namespace':'BSG/LLMPipeline', 'Dimensions':[[]], 'Metrics':[
                {'Name':'DocumentsIndexed','Unit':'Count'}, {'Name':'ChunksIndexed','Unit':'Count'},
                {'Name':'IndexFailures','Unit':'Count'}, {'Name':'IndexDurationMs','Unit':'Milliseconds'}]}]}
        print(json.dumps(metrics))

