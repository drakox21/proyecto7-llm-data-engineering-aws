"""Procesa HTML, PDF y DOCX, genera embeddings y emite métricas."""
import hashlib
import json
import math
import os
import time
import boto3
from etl import extract_document

s3 = boto3.client('s3')
bedrock = boto3.client('bedrock-runtime')
BUCKET = os.environ['BUCKET']
MODEL = 'amazon.titan-embed-text-v2:0'


def handler(event, context):
    started = time.monotonic()
    key = event['key']
    if not key.startswith('raw/') or '/' in key[4:] or not key.lower().endswith(('.html', '.pdf', '.docx')):
        raise ValueError('Clave no admitida')
    try:
        raw = s3.get_object(Bucket=BUCKET, Key=key)['Body'].read()
        title, sections = extract_document(raw, key)
        sha = hashlib.sha256(raw).hexdigest()
        chunks, tokens = [], 0
        for section in sections:
            response = bedrock.invoke_model(modelId=MODEL, body=json.dumps({
                'inputText': section['section'] + '. ' + section['text'],
                'dimensions': 256, 'normalize': True}))
            data = json.loads(response['body'].read())
            tokens += data['inputTextTokenCount']
            item = {'document_id': key, 'title': title, 'section': section['section'],
                    'text': section['text'], 'vector': data['embedding'],
                    'source_sha256': sha, 'model': MODEL}
            if chunks and len((chunks[-1]['text']+' '+item['text']).split()) <= 150 and sum(a*b for a,b in zip(chunks[-1]['vector'],item['vector'])) > .93:
                prior = chunks[-1]
                prior['text'] += ' ' + item['text']
                prior['section'] += ' + ' + item['section']
                vector = [(a+b)/2 for a,b in zip(prior['vector'],item['vector'])]
                norm = math.sqrt(sum(x*x for x in vector))
                prior['vector'] = [x/norm for x in vector]
            else:
                chunks.append(item)
        for i, chunk in enumerate(chunks):
            chunk['section'] += ' [fragmento %03d]' % (i+1)
        output = 'processed/incremental/' + key.split('/')[-1] + '.json'
        s3.put_object(Bucket=BUCKET, Key=output, Body=json.dumps(chunks).encode())
        metrics = {'Documents': 1, 'Chunks': len(chunks), 'Tokens': tokens, 'Failures': 0,
                   'DurationMs': round((time.monotonic()-started)*1000, 1)}
        result = {'source': key, 'output': output, 'chunks': len(chunks)}
    except Exception:
        metrics = {'Documents': 1, 'Chunks': 0, 'Tokens': 0, 'Failures': 1,
                   'DurationMs': round((time.monotonic()-started)*1000, 1)}
        raise
    finally:
        metrics['_aws'] = {'Timestamp': int(time.time()*1000), 'CloudWatchMetrics': [{
            'Namespace': 'BSG/LLMPipeline', 'Dimensions': [[]], 'Metrics': [
                {'Name': 'Documents', 'Unit': 'Count'}, {'Name': 'Chunks', 'Unit': 'Count'},
                {'Name': 'Tokens', 'Unit': 'Count'}, {'Name': 'Failures', 'Unit': 'Count'},
                {'Name': 'DurationMs', 'Unit': 'Milliseconds'}]}]}
        print(json.dumps(metrics))
    return result

