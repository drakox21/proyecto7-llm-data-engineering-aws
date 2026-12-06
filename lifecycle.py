"""Operaciones manuales sobre un documento HTML, PDF o DOCX."""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import time
import uuid
import boto3
import urllib3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import ClientError
from etl import extract_document

REGION = os.environ.get('AWS_DEFAULT_REGION', 'us-east-2')
BUCKET = os.environ['PROJECT_BUCKET']
DOMAIN = os.environ.get('OPENSEARCH_DOMAIN', 'bsg-llm-demo')
INDEX = 'bsg-manuales-v1'
session = boto3.Session(region_name=REGION)
s3 = session.client('s3')
sf = session.client('stepfunctions')
es = session.client('opensearch')
http = urllib3.PoolManager()
account = session.client('sts').get_caller_identity()['Account']
machine = 'arn:aws:states:%s:%s:stateMachine:bsg-proyecto7-pipeline' % (REGION, account)
endpoint = es.describe_domain(DomainName=DOMAIN)['DomainStatus']['Endpoint']


def request(path, payload):
    url = 'https://' + endpoint + path
    req = AWSRequest(method='POST', url=url, data=json.dumps(payload),
                     headers={'Content-Type': 'application/json'})
    SigV4Auth(session.get_credentials().get_frozen_credentials(), 'es', REGION).add_auth(req)
    p = req.prepare()
    result = http.request('POST', url, body=p.body, headers=dict(p.headers))
    if result.status >= 300:
        raise RuntimeError('OpenSearch HTTP %s: %s' % (result.status, result.data.decode()[:500]))
    return json.loads(result.data)


def exists(key):
    try:
        s3.head_object(Bucket=BUCKET, Key=key)
        return True
    except ClientError as exc:
        if exc.response['Error']['Code'] in ('404', 'NoSuchKey', 'NotFound'):
            return False
        raise


def count(key):
    return request('/' + INDEX + '/_count', {'query': {'term': {'document_id': key}}})['count']


def audit(operation, key, details):
    now = datetime.datetime.now(datetime.timezone.utc)
    record = {'operation': operation, 'document_id': key, 'timestamp_utc': now.isoformat(), **details}
    path = 'manifests/changes/%s-%s.json' % (now.strftime('%Y%m%dT%H%M%S'), uuid.uuid4().hex)
    s3.put_object(Bucket=BUCKET, Key=path, Body=json.dumps(record, ensure_ascii=False).encode(), ContentType='application/json')
    return path


def run_pipeline(key):
    execution = sf.start_execution(stateMachineArn=machine, input=json.dumps({'documents': [{'key': key}]}))['executionArn']
    while True:
        result = sf.describe_execution(executionArn=execution)
        if result['status'] != 'RUNNING':
            if result['status'] != 'SUCCEEDED':
                raise RuntimeError('Ejecución fallida: ' + json.dumps(result, default=str))
            return execution, json.loads(result['output'])
        time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['add', 'reprocess', 'delete', 'inspect'])
    parser.add_argument('key', help='Clave bajo raw/, por ejemplo raw/manual-nuevo.html')
    parser.add_argument('--file', help='Archivo HTML, PDF o DOCX local para add o reprocess')
    args = parser.parse_args()
    key = args.key
    if not key.startswith('raw/') or '/' in key[4:] or not key.lower().endswith(('.html', '.pdf', '.docx')) or not pathlib.PurePosixPath(key).stem:
        parser.error('Use un archivo HTML, PDF o DOCX directamente bajo raw/.')
    active = exists(key)
    if args.operation == 'inspect':
        print(json.dumps({'key': key, 'active': active, 'indexed_chunks': count(key)}))
        return
    if args.operation == 'add' and (active or not args.file):
        raise ValueError('add requiere un archivo y una clave que aún no exista')
    if args.operation in ('reprocess', 'delete') and not active:
        raise ValueError('El documento no existe en raw/')
    if args.operation == 'delete' and args.file:
        parser.error('delete no acepta --file')
    if args.file:
        raw = pathlib.Path(args.file).read_bytes()
        extract_document(raw, key, validate_only=True)  # Valida estructura sin generar cargos de OCR.
        types = {'.html': 'text/html; charset=utf-8', '.pdf': 'application/pdf', '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
        s3.put_object(Bucket=BUCKET, Key=key, Body=raw, ContentType=types[pathlib.PurePosixPath(key).suffix.lower()])
    before = count(key)
    if args.operation == 'delete':
        result = request('/' + INDEX + '/_delete_by_query?refresh=true', {'query': {'term': {'document_id': key}}})
        if result.get('timed_out') or result.get('failures'):
            raise RuntimeError('Eliminación parcial en OpenSearch: ' + json.dumps(result))
        s3.delete_object(Bucket=BUCKET, Key=key)
        s3.delete_object(Bucket=BUCKET, Key='processed/incremental/' + key.split('/')[-1] + '.json')
        details = {'previous_chunks': before, 'indexed_chunks': count(key), 'logical_delete': True}
    else:
        execution, output = run_pipeline(key)
        after = count(key)
        if after != output['chunks_indexed']:
            raise RuntimeError('El conteo indexado no coincide con el resultado de Step Functions')
        raw = s3.get_object(Bucket=BUCKET, Key=key)['Body'].read()
        details = {'previous_chunks': before, 'indexed_chunks': after, 'sha256': hashlib.sha256(raw).hexdigest(), 'execution_arn': execution}
    details['audit_key'] = audit(args.operation, key, details)
    print(json.dumps({'operation': args.operation, 'key': key, **details}, ensure_ascii=False))


if __name__ == '__main__':
    main()

