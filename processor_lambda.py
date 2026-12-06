"""Procesa documentos, aplica OCR, genera embeddings y emite métricas."""
import hashlib
import json
import math
import os
import time
import pathlib
import boto3
from botocore.exceptions import ClientError
from etl import extract_document

s3 = boto3.client('s3')
bedrock = boto3.client('bedrock-runtime')
textract = boto3.client('textract')
BUCKET = os.environ['BUCKET']
MODEL = 'amazon.titan-embed-text-v2:0'


def pdf_ocr(key):
    """OCR asíncrono limitado a 80 segundos; procesa todo el PDF en S3."""
    job = textract.start_document_text_detection(DocumentLocation={'S3Object': {'Bucket': BUCKET, 'Name': key}})['JobId']
    deadline = time.monotonic() + 80
    while True:
        result = textract.get_document_text_detection(JobId=job, MaxResults=1000)
        status = result['JobStatus']
        if status == 'SUCCEEDED':
            break
        if status != 'IN_PROGRESS':
            raise RuntimeError('OCR PDF falló o fue parcial: ' + status + ' ' + result.get('StatusMessage', ''))
        if time.monotonic() >= deadline:
            raise TimeoutError('OCR PDF superó 80 segundos; JobId=' + job)
        time.sleep(2)
    pages = {}
    while True:
        for block in result.get('Blocks', []):
            if block.get('BlockType') == 'LINE':
                pages.setdefault(block.get('Page', 1), []).append(block['Text'])
        token = result.get('NextToken')
        if not token:
            break
        result = textract.get_document_text_detection(JobId=job, MaxResults=1000, NextToken=token)
    return {number: ' '.join(lines) for number, lines in pages.items()}


def save_image(document_digest, name, data):
    suffix = pathlib.PurePosixPath(name).suffix.lower()
    image_digest = hashlib.sha256(data).hexdigest()
    safe_suffix = suffix if suffix in ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tif', '.tiff', '.svg', '.emf', '.wmf', '.webp') else '.bin'
    key = 'processed/media/%s/%s%s' % (document_digest, image_digest, safe_suffix)
    s3.put_object(Bucket=BUCKET, Key=key, Body=data)
    text = ''
    status = 'Sin texto OCR reconocido o formato no compatible con OCR.'
    if suffix in ('.png', '.jpg', '.jpeg') and len(data) <= 5 * 1024 * 1024:
        try:
            result = textract.detect_document_text(Document={'Bytes': data})
            text = ' '.join(b['Text'] for b in result.get('Blocks', []) if b.get('BlockType') == 'LINE')
        except ClientError as error:
            if error.response['Error']['Code'] not in ('AccessDeniedException', 'UnauthorizedOperation'):
                raise
            status = 'OCR no disponible por permisos; imagen conservada.'
            print(json.dumps({'image_ocr_status': 'access_denied', 'image_key': key}))
    return 'Imagen extraída %s. S3: %s. %s' % (name, key, ('Texto OCR: ' + text) if text else status)


def handler(event, context):
    started = time.monotonic()
    key = event['key']
    if not key.startswith('raw/') or '/' in key[4:] or not key.lower().endswith(('.html', '.pdf', '.docx')):
        raise ValueError('Clave no admitida')
    try:
        raw = s3.get_object(Bucket=BUCKET, Key=key)['Body'].read()
        sha = hashlib.sha256(raw).hexdigest()
        title, sections = extract_document(raw, key, pdf_ocr=lambda: pdf_ocr(key),
            image_handler=lambda name, data: save_image(sha, name, data))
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

