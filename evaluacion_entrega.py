"""Evaluación acotada de relevancia y carga. Autor: Carlos Upson.

Requiere PROJECT_BUCKET y credenciales AWS. Genera resultados en S3.
No ejecuta cargas en producción; detiene la prueba si el clúster está rojo.
"""
import argparse
import concurrent.futures
import json
import math
import statistics
import threading
import time
from datetime import datetime, timezone
from advanced_validation import call, save
from lifecycle import INDEX, session

QUESTIONS = [
 ('Como diagnosticar problemas de DNS y firewall?', 'redes'),
 ('Que debo revisar en las rutas de red?', 'redes'),
 ('Como restaurar una copia de seguridad cifrada?', 'copias de seguridad'),
 ('Que manual explica recuperar informacion desde un respaldo?', 'copias de seguridad'),
 ('Como revisar permisos y activar autenticacion multifactor?', 'identidad'),
 ('Como proteger los accesos de los usuarios?', 'identidad'),
 ('Como activar el versionamiento de archivos?', 'almacenamiento'),
 ('Donde se explica el cifrado de objetos almacenados?', 'almacenamiento'),
 ('Como revisar alertas metricas y registros?', 'monitoreo'),
 ('Que manual ayuda a supervisar el servicio?', 'monitoreo'),
 ('Como comprobar la integridad y respaldos de una base de datos?', 'bases de datos'),
 ('Que procedimiento protege la informacion de la base de datos?', 'bases de datos'),
 ('Como aislar un problema y preservar evidencia?', 'incidentes'),
 ('Que hacer cuando ocurre un incidente?', 'incidentes'),
 ('Como probar una version y preparar un plan de reversa?', 'despliegues'),
 ('Que manual trata de publicar una nueva version?', 'despliegues'),
 ('Como usar TLS y controlar claves?', 'cifrado'),
 ('Que procedimiento protege informacion mediante cifrado?', 'cifrado'),
 ('Como ejecutar el plan de recuperacion del servicio?', 'continuidad'),
 ('Que manual cubre la continuidad operativa?', 'continuidad'),
]
bedrock = session.client('bedrock-runtime')

def embed(text):
    value = json.loads(bedrock.invoke_model(modelId='amazon.titan-embed-text-v2:0',body=json.dumps({'inputText':text,'dimensions':256,'normalize':True}))['body'].read())
    return value['embedding'], value['inputTextTokenCount']

def query(mode, text, vector):
    lexical={'match':{'text':{'query':text,'boost':1.0}}}
    knn={'knn':{'vector':{'vector':vector,'k':50,'boost':1.0}}}
    selection = lexical if mode=='lexical' else knn if mode=='vector' else {'bool':{'should':[lexical,knn], 'minimum_should_match':1}}
    return {'size':5,'_source':['document_id','title','section'],
            'query':{'bool':{'must':[selection], 'filter':[{'prefix':{'document_id':'raw/manual-'}}]}}}

def relevance():
    cases=[]; tokens=0
    for text, topic in QUESTIONS:
        vector, count=embed(text); tokens+=count
        per={}
        for mode in ('lexical','vector','hybrid'):
            start=time.perf_counter()
            try:
                result=call('POST','/'+INDEX+'/_search',query(mode,text,vector))
                hits=result['hits']['hits']
                ranks=[i+1 for i,h in enumerate(hits) if ('de '+topic) in h['_source'].get('title','').lower()]
                per[mode]={'rank':min(ranks) if ranks else None,'latency_ms':round((time.perf_counter()-start)*1000,2),
                    'results':[{'id':h['_source'].get('document_id'),'title':h['_source'].get('title'),'section':h['_source'].get('section')} for h in hits]}
            except Exception as exc:
                per[mode]={'error':str(exc)[:300]}
        cases.append({'question':text,'expected_topic':topic,'modes':per})
    summary={}
    for mode in ('lexical','vector','hybrid'):
        values=[c['modes'][mode] for c in cases]
        good=[v for v in values if 'error' not in v]
        summary[mode]={'questions':len(values),'successful_queries':len(good),'errors':len(values)-len(good),
                       'hit_at_1':sum(v.get('rank')==1 for v in good),'hit_at_5':sum(v.get('rank') is not None for v in good),
                       'mrr_at_5':round(sum(1/v['rank'] for v in good if v.get('rank'))/len(values),4),
                       'median_search_ms':round(statistics.median(v['latency_ms'] for v in good),2) if good else None}
    report={'scope':'20 preguntas creadas para el corpus sintético: 2 por tema; evaluador automático por tema del título del manual; solo raw/manual-*',
            'limitations':'Etiquetas por tema, no juicios humanos por fragmento. No evalúa respuesta RAG. Latencia cliente sin generación de embedding.',
            'index':INDEX,'embedding_calls':len(QUESTIONS),'embedding_tokens':tokens,'summary':summary,'cases':cases}
    save('evaluacion-relevancia-20',report)

def load():
    vector,tokens=embed('Como restaurar una copia de seguridad?')
    payload=query('vector','Como restaurar una copia de seguridad?',vector)
    report={'method':'3 niveles de 10 segundos; 1, 3 y 5 clientes; máximo 2 solicitudes por segundo por cliente; sin calentamiento; latencia cliente sin embedding',
            'embedding_calls':1,'embedding_tokens':tokens,'levels':[]}
    for workers in (1,3,5):
        health=call('GET','/_cluster/health')
        if health['status']=='red':
            report['stopped']='Dominio rojo antes del nivel';break
        stop=threading.Event(); deadline=time.monotonic()+10
        def worker():
            samples=[]; errors=0
            while not stop.is_set() and time.monotonic()<deadline:
                start=time.monotonic()
                try:
                    response=call('POST','/'+INDEX+'/_search',payload)
                    if not response.get('hits',{}).get('hits'): raise RuntimeError('Respuesta vacía')
                    samples.append((time.monotonic()-start)*1000)
                    errors=0
                except Exception as exc:
                    samples.append(None);errors+=1
                    if errors>=3: stop.set()
                delay=.5-(time.monotonic()-start)
                if delay>0: time.sleep(min(delay,max(0,deadline-time.monotonic())))
            return samples
        start=time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            values=[x for group in pool.map(lambda _: worker(),range(workers)) for x in group]
        elapsed=time.monotonic()-start
        good=sorted(x for x in values if x is not None)
        report['levels'].append({'concurrency':workers,'seconds':round(elapsed,2),'requests':len(values),'successful':len(good),'errors_or_empty':len(values)-len(good),
                                 'success_per_second':round(len(good)/elapsed,2),'p50_ms':round(statistics.median(good),2) if good else None,
                                 'p95_ms':round(good[math.ceil(.95*len(good))-1],2) if good else None,'health_before':health['status'],'aborted':stop.is_set()})
        if stop.is_set(): report['stopped']='Tres errores consecutivos de un cliente';break
    report['health_after']=call('GET','/_cluster/health')['status']
    save('carga-controlada-30s',report)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['relevance','load']);args=p.parse_args()
    if call('GET','/_cluster/health')['status']=='red': raise RuntimeError('Dominio rojo; prueba cancelada')
    {'relevance':relevance,'load':load}[args.action]()

