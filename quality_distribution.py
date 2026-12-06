"""Indicadores reproducibles del conjunto inicial, sin llamadas adicionales a modelos."""
import json
import math
import os
import statistics
from collections import defaultdict
from datetime import datetime, timezone
import boto3

bucket = os.environ['PROJECT_BUCKET']
s3 = boto3.client('s3')
chunks = json.loads(s3.get_object(Bucket=bucket, Key='processed/v1/chunks.json')['Body'].read())
by_doc = defaultdict(list)
for item in chunks:
    by_doc[item['document_id']].append(item)
def cosine(a,b):
    norm = math.sqrt(sum(x*x for x in a)*sum(x*x for x in b))
    return sum(x*y for x,y in zip(a,b))/norm if norm else 0
sizes = sorted(len(c['text'].split()) for c in chunks)
cohesion = [cosine(a['vector'],b['vector']) for items in by_doc.values() for a,b in zip(items,items[1:])]
report = {'created_utc':datetime.now(timezone.utc).isoformat(),
          'dataset':'processed/v1/chunks.json; ejecución inicial histórica',
          'documents':len(by_doc), 'chunks':len(chunks),
          'empty_chunks':sum(not c.get('text','').strip() for c in chunks),
          'metadata_complete':sum(all(c.get(k) for k in ('document_id','title','section','source_sha256','model')) for c in chunks),
          'word_sizes':{'min':min(sizes),'median':statistics.median(sizes),'p95':sizes[math.ceil(.95*len(sizes))-1],'max':max(sizes)},
          'adjacent_in_document':{'pairs':len(cohesion),'mean_cosine':round(statistics.mean(cohesion),4),'median_cosine':round(statistics.median(cohesion),4),'over_093':sum(v>.93 for v in cohesion)},
          'limitations':'Heurística: similitud entre fragmentos vecinos en el orden almacenado, no cohesión interna ni métrica RAGAS; tamaño en palabras, no tokens.'}
key='reports/v1/chunk-quality-distribution.json'
s3.put_object(Bucket=bucket,Key=key,Body=json.dumps(report,ensure_ascii=False,indent=2).encode(),ContentType='application/json')
print(json.dumps({'report_key':key,**report},ensure_ascii=False))

