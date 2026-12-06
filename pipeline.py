import os
import boto3,json,time,hashlib,concurrent.futures,datetime,math,re,sys
from botocore.config import Config
B=os.environ['PROJECT_BUCKET']; R='us-east-2'; M='amazon.titan-embed-text-v2:0'
s=boto3.client('s3',region_name=R); bed=boto3.client('bedrock-runtime',region_name=R,config=Config(retries={'max_attempts':8,'mode':'standard'}))
T=[('redes','Verificar rutas DNS y reglas del firewall'),('copias de seguridad','Restaurar la copia cifrada y validar la integridad'),('identidad','Revisar permisos y activar autenticacion multifactor'),('almacenamiento','Activar versionamiento y cifrar los archivos'),('monitoreo','Revisar alertas metricas y registros'),('bases de datos','Comprobar respaldos e integridad'),('incidentes','Aislar el problema y preservar evidencia'),('despliegues','Probar la version y preparar un plan de reversa'),('cifrado','Usar TLS y controlar el acceso a las claves'),('continuidad','Ejecutar el plan de recuperacion del servicio')]
def gen(i):
 topic,action=T[i%len(T)]; title='Manual %03d de %s'%(i+1,topic)
 sections=[('Contexto','Este documento describe la gestion de %s en la organizacion.'%topic),('Procedimiento',action+'. Registrar los resultados de la practica %d.'%(i//10+1)),('Cierre','Documentar el resultado de %s y comunicarlo al responsable.'%topic)]
 body='<html><body><h1>'+title+'</h1>'+''.join('<h2>'+h+'</h2><p>'+v+'</p>' for h,v in sections)+'</body></html>'
 s.put_object(Bucket=B,Key='raw/manual-%03d.html'%(i+1),Body=body.encode(),ContentType='text/html')
def work(i):
 key='raw/manual-%03d.html'%i; raw=s.get_object(Bucket=B,Key=key)['Body'].read(); text=raw.decode(); title=re.search('<h1>(.*?)</h1>',text).group(1); chunks=[]; tokens=0
 for heading,content in re.findall('<h2>(.*?)</h2><p>(.*?)</p>',text):
  inp=heading+'. '+content; d=json.loads(bed.invoke_model(modelId=M,body=json.dumps({'inputText':inp,'dimensions':256,'normalize':True}))['body'].read()); tokens+=d['inputTextTokenCount']
  item={'document_id':key,'title':title,'section':heading,'text':content,'vector':d['embedding'],'source_sha256':hashlib.sha256(raw).hexdigest(),'model':M}
  if chunks and sum(a*b for a,b in zip(chunks[-1]['vector'],item['vector']))>0.93:
   prev=chunks[-1]; prev['text']+=' '+content; prev['section']+=' + '+heading; v=[(a+b)/2 for a,b in zip(prev['vector'],item['vector'])]; n=math.sqrt(sum(x*x for x in v)); prev['vector']=[x/n for x in v]
  else: chunks.append(item)
 return chunks,tokens
if sys.argv[1]=='generate':
 with concurrent.futures.ThreadPoolExecutor(max_workers=8) as p: list(p.map(gen,range(300)))
 print('DOCUMENTOS=300',flush=True)
else:
 start=time.time(); chunks=[]; errors=[]; tokens=0; done=0
 with concurrent.futures.ThreadPoolExecutor(max_workers=5) as p:
  fs={p.submit(work,i):i for i in range(1,301)}
  for f in concurrent.futures.as_completed(fs):
   done+=1
   try: c,n=f.result();chunks.extend(c);tokens+=n
   except Exception as e: errors.append({'id':fs[f],'error':str(e)})
   if done%50==0: print('PROCESADOS',done,'ERRORES',len(errors),flush=True)
 chunks.sort(key=lambda a:(a['document_id'],a['section']))
 h=hashlib.sha256(''.join(x['source_sha256'] for x in chunks).encode()).hexdigest()
 manifest={'version':'v1','documents_processed':300-len(errors),'chunks':len(chunks),'embeddings':len(chunks),'tokens':tokens,'seconds':round(time.time()-start,1),'errors':errors,'dataset_hash':h,'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'estimated_embedding_usd':round(tokens*0.02/1000000,6)}
 s.put_object(Bucket=B,Key='processed/v1/chunks.json',Body=json.dumps(chunks).encode());s.put_object(Bucket=B,Key='manifests/v1.json',Body=json.dumps(manifest,indent=2).encode());print('MANIFEST',json.dumps(manifest),flush=True)

