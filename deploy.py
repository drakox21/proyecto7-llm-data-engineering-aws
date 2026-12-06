import os
import boto3,json,time,io,zipfile
A=os.environ['AWS_ACCOUNT_ID'];R='us-east-2';B=os.environ['PROJECT_BUCKET'];iam=boto3.client('iam');lm=boto3.client('lambda',region_name=R);sf=boto3.client('stepfunctions',region_name=R)
code='''import boto3,json,re,hashlib,math,os
s=boto3.client("s3"); b=boto3.client("bedrock-runtime"); B=os.environ["BUCKET"]
def handler(event,context):
 key=event["key"]
 if not key.startswith("raw/"): raise ValueError("Invalid source")
 raw=s.get_object(Bucket=B,Key=key)["Body"].read(); text=raw.decode("utf-8"); title=re.search("<h1>(.*?)</h1>",text).group(1); chunks=[]
 for h,t in re.findall("<h2>(.*?)</h2><p>(.*?)</p>",text):
  data=json.loads(b.invoke_model(modelId="amazon.titan-embed-text-v2:0",body=json.dumps({"inputText":h+". "+t,"dimensions":256,"normalize":True}))["body"].read())
  chunks.append({"document_id":key,"title":title,"section":h,"text":t,"vector":data["embedding"],"source_sha256":hashlib.sha256(raw).hexdigest()})
 result="processed/incremental/"+key.split("/")[-1]+".json"; s.put_object(Bucket=B,Key=result,Body=json.dumps(chunks).encode()); print(json.dumps({"source":key,"output":result,"chunks":len(chunks)}));return {"source":key,"output":result,"chunks":len(chunks)}
'''
def role(name,service,pol):
 trust={'Version':'2012-10-17','Statement':[{'Effect':'Allow','Principal':{'Service':service},'Action':'sts:AssumeRole'}]}
 try: arn=iam.create_role(RoleName=name,AssumeRolePolicyDocument=json.dumps(trust))['Role']['Arn']
 except iam.exceptions.EntityAlreadyExistsException: arn=iam.get_role(RoleName=name)['Role']['Arn']
 iam.put_role_policy(RoleName=name,PolicyName='bsg-proyecto7-scoped',PolicyDocument=json.dumps({'Version':'2012-10-17','Statement':pol}));return arn
lr=role('bsg-proyecto7-lambda','lambda.amazonaws.com',[{'Effect':'Allow','Action':['s3:GetObject'],'Resource':'arn:aws:s3:::'+B+'/raw/*'},{'Effect':'Allow','Action':['s3:PutObject'],'Resource':'arn:aws:s3:::'+B+'/processed/incremental/*'},{'Effect':'Allow','Action':['bedrock:InvokeModel'],'Resource':'arn:aws:bedrock:'+R+'::foundation-model/amazon.titan-embed-text-v2:0'},{'Effect':'Allow','Action':['logs:CreateLogGroup','logs:CreateLogStream','logs:PutLogEvents'],'Resource':'arn:aws:logs:'+R+':'+A+':log-group:/aws/lambda/bsg-proyecto7-processor:*'}])
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('lambda_function.py',code)
for attempt in range(10):
 try:
  f=lm.create_function(FunctionName='bsg-proyecto7-processor',Runtime='python3.12',Role=lr,Handler='lambda_function.handler',Code={'ZipFile':buf.getvalue()},Timeout=120,MemorySize=256,Environment={'Variables':{'BUCKET':B}});break
 except lm.exceptions.ResourceConflictException: f=lm.get_function(FunctionName='bsg-proyecto7-processor')['Configuration'];break
 except lm.exceptions.InvalidParameterValueException:
  if attempt==9:raise
  time.sleep(10)
fn=f['FunctionArn']; sr=role('bsg-proyecto7-stepfunctions','states.amazonaws.com',[{'Effect':'Allow','Action':'lambda:InvokeFunction','Resource':fn}]); definition={'Comment':'Procesamiento por documento con reintentos','StartAt':'ProcesarDocumentos','States':{'ProcesarDocumentos':{'Type':'Map','ItemsPath':'$.documents','MaxConcurrency':5,'ItemProcessor':{'ProcessorConfig':{'Mode':'INLINE'},'StartAt':'Procesar','States':{'Procesar':{'Type':'Task','Resource':fn,'Retry':[{'ErrorEquals':['States.TaskFailed'],'IntervalSeconds':2,'BackoffRate':2,'MaxAttempts':3}],'End':True}}},'End':True}}}
for attempt in range(10):
 try:r=sf.create_state_machine(name='bsg-proyecto7-pipeline',definition=json.dumps(definition),roleArn=sr,type='STANDARD');break
 except sf.exceptions.StateMachineAlreadyExists:r={'stateMachineArn':'arn:aws:states:'+R+':'+A+':stateMachine:bsg-proyecto7-pipeline'};break
 except sf.exceptions.InvalidArn:
  if attempt==9:raise
  time.sleep(10)
print('LAMBDA',fn,'STEPFUNCTIONS',r['stateMachineArn'],flush=True)

