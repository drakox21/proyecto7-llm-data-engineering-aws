import os
import boto3,json,time,hashlib,urllib3,sys
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
R='us-east-2';B=os.environ['PROJECT_BUCKET'];D='bsg-llm-demo';M='amazon.titan-embed-text-v2:0'; session=boto3.Session(region_name=R);s=session.client('s3');o=session.client('opensearch');b=session.client('bedrock-runtime');http=urllib3.PoolManager()
def req(method,path,body=None):
 url='https://'+endpoint+path; data=None if body is None else (body if isinstance(body,str) else json.dumps(body)); h={'Content-Type':'application/json'}; r=AWSRequest(method=method,url=url,data=data,headers=h);SigV4Auth(session.get_credentials().get_frozen_credentials(),'es',R).add_auth(r);p=r.prepare();resp=http.request(method,url,body=p.body,headers=dict(p.headers));
 if resp.status>=300: raise Exception('HTTP %d: %s'%(resp.status,resp.data.decode()[:500]))
 return json.loads(resp.data)
for attempt in range(120):
 status=o.describe_domain(DomainName=D)['DomainStatus']; endpoint=status.get('Endpoint')
 try: s.head_object(Bucket=B,Key='processed/v1/chunks.json'); ready=True
 except Exception: ready=False
 if endpoint and not status['Processing'] and ready: break
 print('WAIT domain_processing=',status['Processing'],'data_ready=',ready,flush=True);time.sleep(15)
else: raise RuntimeError('Timeout esperando dominio o datos')
print('ENDPOINT',endpoint,flush=True)
index='bsg-manuales-v1'; mapping={'settings':{'index':{'knn':True,'number_of_shards':1,'number_of_replicas':0}},'mappings':{'properties':{'vector':{'type':'knn_vector','dimension':256},'document_id':{'type':'keyword'},'section':{'type':'keyword'},'title':{'type':'text'},'text':{'type':'text'},'source_sha256':{'type':'keyword'},'model':{'type':'keyword'}}}}
try: print('INDEX',req('PUT','/'+index,mapping),flush=True)
except Exception as e:
 if 'resource_already_exists_exception' not in str(e): raise
chunks=json.loads(s.get_object(Bucket=B,Key='processed/v1/chunks.json')['Body'].read())
for start in range(0,len(chunks),100):
 lines=[]
 for item in chunks[start:start+100]:
  id=hashlib.sha256((item['document_id']+'|'+item['section']).encode()).hexdigest();lines.extend([json.dumps({'index':{'_index':index,'_id':id}}),json.dumps(item)])
 out=req('POST','/_bulk','\n'.join(lines)+'\n')
 if out.get('errors'): raise RuntimeError(str(out)[:800])
 print('INDEXADOS',min(start+100,len(chunks)),flush=True)
req('POST','/'+index+'/_refresh'); count=req('GET','/'+index+'/_count')['count']; q='Como recuperar informacion usando copias de seguridad?'; d=json.loads(b.invoke_model(modelId=M,body=json.dumps({'inputText':q,'dimensions':256,'normalize':True}))['body'].read()); result=req('POST','/'+index+'/_search',{'size':3,'_source':['title','section','text','document_id'],'query':{'knn':{'vector':{'vector':d['embedding'],'k':3}}}}); result={'query':q,'count':count,'hits':result['hits']['hits']};s.put_object(Bucket=B,Key='reports/v1/demo-search.json',Body=json.dumps(result,indent=2).encode());print('DEMO',json.dumps(result,ensure_ascii=False),flush=True)

