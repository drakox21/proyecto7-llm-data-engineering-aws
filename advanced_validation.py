"""Snapshot nativo, restauración de prueba, carga y comparación de embeddings.

Autor: Carlos Upson. Ejecutar explícitamente cada operación desde CloudShell.
"""
import argparse
import concurrent.futures
import json
import math
import statistics
import time
from datetime import datetime, timezone
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.exceptions import ClientError
from lifecycle import BUCKET, DOMAIN, INDEX, REGION, account, endpoint, http, request, s3, session

bedrock = session.client('bedrock-runtime')

def call(method, path, payload=None):
    url = 'https://' + endpoint + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = AWSRequest(method=method, url=url, data=data, headers={'Content-Type': 'application/json'})
    SigV4Auth(session.get_credentials().get_frozen_credentials(), 'es', REGION).add_auth(req)
    prepared = req.prepare()
    res = http.request(method, url, body=prepared.body, headers=dict(prepared.headers), retries=False, timeout=60)
    if res.status >= 300:
        raise RuntimeError('OpenSearch HTTP %s: %s' % (res.status, res.data.decode()[:1000]))
    return json.loads(res.data or b'{}')

def save(name, obj):
    obj['created_utc'] = datetime.now(timezone.utc).isoformat()
    key = 'reports/v1/' + name + '.json'
    s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps(obj, ensure_ascii=False, indent=2).encode(), ContentType='application/json')
    print(json.dumps({'report_key': key, **obj}, ensure_ascii=False), flush=True)

def snapshot():
    iam = session.client('iam')
    role = 'bsg-proyecto7-opensearch-snapshot'
    trust = {'Version': '2012-10-17', 'Statement': [{'Effect': 'Allow', 'Principal': {'Service': 'es.amazonaws.com'}, 'Action': 'sts:AssumeRole'}]}
    try:
        arn = iam.create_role(RoleName=role, AssumeRolePolicyDocument=json.dumps(trust), Description='Project 7 OpenSearch snapshots')['Role']['Arn']
    except iam.exceptions.EntityAlreadyExistsException:
        arn = iam.get_role(RoleName=role)['Role']['Arn']
    policy = {'Version': '2012-10-17', 'Statement': [
        {'Effect': 'Allow', 'Action': ['s3:ListBucket'], 'Resource': 'arn:aws:s3:::' + BUCKET},
        {'Effect': 'Allow', 'Action': ['s3:GetObject', 's3:PutObject', 's3:DeleteObject'], 'Resource': 'arn:aws:s3:::' + BUCKET + '/snapshots/opensearch/*'}]}
    iam.put_role_policy(RoleName=role, PolicyName='bsg-snapshot-prefix', PolicyDocument=json.dumps(policy))
    print('Snapshot role:', arn, flush=True)
    repo = '/_snapshot/bsg-proyecto7'
    for attempt in range(6):
        try:
            print('Register:', call('PUT', repo, {'type':'s3','settings':{'bucket':BUCKET,'base_path':'snapshots/opensearch','region':REGION,'role_arn':arn,'server_side_encryption':True}}), flush=True)
            break
        except RuntimeError:
            if attempt == 5: raise
            time.sleep(10)
    name = 'indice-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    result = call('PUT', repo + '/' + name + '?wait_for_completion=true', {'indices':INDEX, 'include_global_state':False})
    snap = result['snapshot']
    if snap['state'] != 'SUCCESS': raise RuntimeError('Snapshot incompleto: ' + json.dumps(snap))
    original = call('GET', '/' + INDEX + '/_count')['count']
    # Explicit restore command is deliberately separate: no existing index is overwritten.
    save('snapshot', {'repository':'bsg-proyecto7','snapshot':name,'state':snap['state'], 'index':INDEX, 'source_count':original, 'bucket_prefix':'snapshots/opensearch/', 'restore_verified':False})

def restore(name):
    target = 'bsg-restauracion-' + datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
    repo = '/_snapshot/bsg-proyecto7/' + name
    result = call('POST', repo + '/_restore?wait_for_completion=true', {'indices': INDEX, 'include_global_state':False, 'rename_pattern':'^' + INDEX + '$', 'rename_replacement':target})
    original = call('GET', '/' + INDEX + '/_count')['count']
    restored = call('GET', '/' + target + '/_count')['count']
    save('restauracion', {'snapshot':name,'temporary_index':target,'source_count':original,'restored_count':restored,'matched':original == restored,'restore_response':result, 'note':'El índice restaurado se conserva para inspección; eliminar manualmente al terminar la demostración.'})

def compare():
    items = json.loads(s3.get_object(Bucket=BUCKET, Key='processed/v1/chunks.json')['Body'].read())
    items = [x for x in items if x['document_id'] in {'raw/manual-%03d.html' % i for i in range(1,11)} and x['section'] == 'Procedimiento']
    if len(items) != 10: raise RuntimeError('Faltan los 10 fragmentos de evaluación')
    questions = [('Como restaurar una copia de seguridad?', 'copias de seguridad'), ('Como proteger acceso con autenticacion multifactor?', 'identidad'), ('Como revisar alertas y metricas?', 'monitoreo')]
    texts = [i['section'] + '. ' + i['text'] for i in items]
    def normalize(v):
        norm = math.sqrt(sum(x*x for x in v)); return [x/norm for x in v]
    def titan(text):
        data = json.loads(bedrock.invoke_model(modelId='amazon.titan-embed-text-v2:0', body=json.dumps({'inputText':text,'dimensions':256,'normalize':True}))['body'].read())
        return data['embedding']
    def cohere(texts, typ):
        data = json.loads(bedrock.invoke_model(modelId='us.cohere.embed-v4:0',body=json.dumps({'texts':texts,'input_type':typ,'embedding_types':['float'],'output_dimension':256}))['body'].read())
        em = data['embeddings']; return em['float'] if isinstance(em,dict) else em
    report = {'scope':'10 fragmentos sintéticos y 3 preguntas etiquetadas; no es una evaluación representativa', 'models':[]}
    for model in ('Titan V2','Cohere Embed v4'):
        start = time.perf_counter()
        if model == 'Titan V2':
            vectors = [titan(t) for t in texts]; qvectors = [titan(q) for q,_ in questions]; calls=13
        else:
            vectors = cohere(texts,'search_document'); qvectors = cohere([q for q,_ in questions],'search_query'); calls=2
        vectors = [normalize(v) for v in vectors]; results=[]
        for (query, target), vec in zip(questions, qvectors):
            v=normalize(vec); scores=[sum(a*b for a,b in zip(v,c)) for c in vectors]
            title=items[max(range(len(scores)),key=scores.__getitem__)]['title']
            results.append({'query':query,'expected_topic':target,'top_title':title,'correct':target in title})
        report['models'].append({'model':model,'dimensions':256,'calls':calls,'seconds':round(time.perf_counter()-start,2),'top1_correct':sum(r['correct'] for r in results),'queries':results})
    save('comparacion-modelos', report)

def load():
    text='Como recuperar informacion usando copias de seguridad?'
    data=json.loads(bedrock.invoke_model(modelId='amazon.titan-embed-text-v2:0',body=json.dumps({'inputText':text,'dimensions':256,'normalize':True}))['body'].read())
    query={'size':3,'_source':['document_id','title'],'query':{'knn':{'vector':{'vector':data['embedding'],'k':3}}}}
    report={'method':'20 consultas por nivel; tiempos de cliente; embedding excluido; sin calentamiento; una sola instancia', 'levels':[]}
    def search(_):
        start=time.perf_counter()
        try:
            result=request('/'+INDEX+'/_search',query)
            return (time.perf_counter()-start)*1000, bool(result.get('hits',{}).get('hits'))
        except Exception:
            return (time.perf_counter()-start)*1000, False
    for workers in (1,3,5):
        start=time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool: values=list(pool.map(search,range(20)))
        elapsed=time.perf_counter()-start; latency=sorted(v for v,ok in values if ok)
        report['levels'].append({'concurrency':workers,'requests':20,'successful':len(latency),'errors_or_empty':20-len(latency),'elapsed_seconds':round(elapsed,3),'requests_per_second':round(len(latency)/elapsed,2),'p50_ms':round(statistics.median(latency),2) if latency else None,'p95_ms':round(latency[math.ceil(.95*len(latency))-1],2) if latency else None})
    save('prueba-carga',report)

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['snapshot','restore','compare','load'])
    parser.add_argument('--snapshot-name')
    args=parser.parse_args()
    if args.operation=='restore':
        if not args.snapshot_name: parser.error('restore requiere --snapshot-name')
        restore(args.snapshot_name)
    else: {'snapshot':snapshot,'compare':compare,'load':load}[args.operation]()

