import os
import boto3,json,concurrent.futures
s=boto3.client('s3');b=boto3.client('bedrock-runtime',region_name='us-east-2');B=os.environ['PROJECT_BUCKET'];C=json.loads(s.get_object(Bucket=B,Key='processed/v1/chunks.json')['Body'].read())[:90]
def emb(t):return json.loads(b.invoke_model(modelId='amazon.titan-embed-text-v2:0',body=json.dumps({'inputText':t,'dimensions':256,'normalize':True}))['body'].read())['embedding']
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as p: vs=list(p.map(lambda x:emb(x['title']+'. '+x['section']+'. '+x['text']),C))
for q in ['Como recuperar datos con respaldo?','Como proteger accesos de usuario?','Que hacer ante fallas de conectividad?']:
 v=emb(q); idx=max(range(len(C)),key=lambda i:sum(a*b for a,b in zip(v,vs[i])));print(q,'=>',C[idx]['title'],C[idx]['text'],flush=True)

