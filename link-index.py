import os
import boto3,json,io,zipfile,time
R='us-east-2';A=os.environ['AWS_ACCOUNT_ID'];B=os.environ['PROJECT_BUCKET'];D='bsg-llm-demo';iam=boto3.client('iam');lm=boto3.client('lambda',region_name=R);sf=boto3.client('stepfunctions',region_name=R);os=boto3.client('opensearch',region_name=R);endpoint=os.describe_domain(DomainName=D)['DomainStatus']['Endpoint']
code=r'''import boto3,json,hashlib,os,urllib3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
s=boto3.client("s3");session=boto3.Session();http=urllib3.PoolManager();B=os.environ["BUCKET"];E=os.environ["ENDPOINT"]
def req(method,path,data=None):
 url="https://"+E+path;r=AWSRequest(method=method,url=url,data=data,headers={"Content-Type":"application/json"});SigV4Auth(session.get_credentials().get_frozen_credentials(),"es","us-east-2").add_auth(r);p=r.prepare();response=http.request(method,url,body=p.body,headers=dict(p.headers));
 if response.status>=300:raise RuntimeError("OpenSearch error %s %s"%(response.status,response.data.decode()[:500]))
 return json.loads(response.data)
def handler(event,context):
 chunks=[]
 for item in event:
  chunks.extend(json.loads(s.get_object(Bucket=B,Key=item["output"])["Body"].read()))
 for start in range(0,len(chunks),100):
  lines=[]
  for item in chunks[start:start+100]:
   ident=hashlib.sha256((item["document_id"]+"|"+item["section"]).encode()).hexdigest(); lines.extend([json.dumps({"index":{"_index":"bsg-manuales-v1","_id":ident}}),json.dumps(item)])
  result=req("POST","/_bulk","\n".join(lines)+"\n")
  if result.get("errors"):raise RuntimeError("bulk indexing errors")
 req("POST","/bsg-manuales-v1/_refresh");print(json.dumps({"documents":len(event),"chunks_indexed":len(chunks)}));return {"documents":len(event),"chunks_indexed":len(chunks)}
'''
role='bsg-proyecto7-lambda'; pol=iam.get_role_policy(RoleName=role,PolicyName='bsg-proyecto7-scoped')['PolicyDocument'];pol['Statement'].extend([{'Effect':'Allow','Action':['s3:GetObject'],'Resource':'arn:aws:s3:::'+B+'/processed/incremental/*'},{'Effect':'Allow','Action':['es:ESHttpPost'],'Resource':'arn:aws:es:'+R+':'+A+':domain/'+D+'/*'}]);iam.put_role_policy(RoleName=role,PolicyName='bsg-proyecto7-scoped',PolicyDocument=json.dumps(pol))
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('lambda_function.py',code)
try: fn=lm.create_function(FunctionName='bsg-proyecto7-indexer',Runtime='python3.12',Role='arn:aws:iam::'+A+':role/'+role,Handler='lambda_function.handler',Code={'ZipFile':buf.getvalue()},Timeout=300,MemorySize=512,Environment={'Variables':{'BUCKET':B,'ENDPOINT':endpoint}})['FunctionArn']
except lm.exceptions.ResourceConflictException:fn=lm.get_function(FunctionName='bsg-proyecto7-indexer')['Configuration']['FunctionArn'];lm.update_function_code(FunctionName=fn,ZipFile=buf.getvalue())
iam.put_role_policy(RoleName='bsg-proyecto7-stepfunctions',PolicyName='bsg-proyecto7-scoped',PolicyDocument=json.dumps({'Version':'2012-10-17','Statement':[{'Effect':'Allow','Action':'lambda:InvokeFunction','Resource':['arn:aws:lambda:'+R+':'+A+':function:bsg-proyecto7-processor',fn]}]}))
a='arn:aws:states:'+R+':'+A+':stateMachine:bsg-proyecto7-pipeline';d=json.loads(sf.describe_state_machine(stateMachineArn=a)['definition']);d['States']['ProcesarDocumentos'].pop('End',None);d['States']['ProcesarDocumentos']['Next']='Indexar';d['States']['Indexar']={'Type':'Task','Resource':fn,'Retry':[{'ErrorEquals':['States.TaskFailed'],'IntervalSeconds':2,'BackoffRate':2,'MaxAttempts':3}],'End':True};sf.update_state_machine(stateMachineArn=a,definition=json.dumps(d));print('FLUJO_ACTUALIZADO',fn,flush=True)

