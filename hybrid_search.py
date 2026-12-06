"""Consulta demostrativa que combina texto y vector sin calibración de pesos."""
import json
import sys
from datetime import datetime, timezone
from lifecycle import BUCKET, INDEX, request, s3, session

question = ' '.join(sys.argv[1:]) or 'Como restaurar una copia de seguridad?'
bedrock = session.client('bedrock-runtime')
embedding = json.loads(bedrock.invoke_model(modelId='amazon.titan-embed-text-v2:0',
    body=json.dumps({'inputText':question,'dimensions':256,'normalize':True}))['body'].read())
query = {'size':5, '_source':['document_id','title','section','text'],
         'query':{'bool':{'should':[{'match':{'text':{'query':question,'boost':1.0}}},
                                    {'knn':{'vector':{'vector':embedding['embedding'],'k':10,'boost':1.0}}}],
                          'minimum_should_match':1}}}
hits = request('/'+INDEX+'/_search', query)['hits']['hits']
report={'created_utc':datetime.now(timezone.utc).isoformat(),'question':question,
        'embedding_tokens':embedding['inputTextTokenCount'],
        'method':'bool should: match léxico y kNN, pesos 1.0; puntuaciones sin calibrar',
        'limitations':'Demostración exploratoria, no evaluación comparativa de relevancia ni generación RAG',
        'results':[{'score':h['_score'],**h['_source']} for h in hits]}
key='reports/v1/busqueda-hibrida.json'
s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps(report,ensure_ascii=False,indent=2).encode(),ContentType='application/json')
print(json.dumps({'report_key':key,**report},ensure_ascii=False))

