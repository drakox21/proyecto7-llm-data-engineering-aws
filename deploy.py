import os
import boto3,json,time,io,zipfile
import pypdf
A=os.environ['AWS_ACCOUNT_ID'];R='us-east-2';B=os.environ['PROJECT_BUCKET'];iam=boto3.client('iam');lm=boto3.client('lambda',region_name=R);sf=boto3.client('stepfunctions',region_name=R)
from pathlib import Path
code=Path(__file__).with_name('processor_lambda.py').read_text(encoding='utf-8')

def role(name,service,pol):
 trust={'Version':'2012-10-17','Statement':[{'Effect':'Allow','Principal':{'Service':service},'Action':'sts:AssumeRole'}]}
 try: arn=iam.create_role(RoleName=name,AssumeRolePolicyDocument=json.dumps(trust))['Role']['Arn']
 except iam.exceptions.EntityAlreadyExistsException: arn=iam.get_role(RoleName=name)['Role']['Arn']
 iam.put_role_policy(RoleName=name,PolicyName='bsg-proyecto7-scoped',PolicyDocument=json.dumps({'Version':'2012-10-17','Statement':pol}));return arn
lr=role('bsg-proyecto7-lambda','lambda.amazonaws.com',[{'Effect':'Allow','Action':['s3:GetObject'],'Resource':'arn:aws:s3:::'+B+'/raw/*'},{'Effect':'Allow','Action':['s3:PutObject'],'Resource':['arn:aws:s3:::'+B+'/processed/incremental/*','arn:aws:s3:::'+B+'/processed/media/*']},{'Effect':'Allow','Action':['textract:StartDocumentTextDetection','textract:GetDocumentTextDetection','textract:DetectDocumentText'],'Resource':'*'},{'Effect':'Allow','Action':['bedrock:InvokeModel'],'Resource':'arn:aws:bedrock:'+R+'::foundation-model/amazon.titan-embed-text-v2:0'},{'Effect':'Allow','Action':['logs:CreateLogGroup','logs:CreateLogStream','logs:PutLogEvents'],'Resource':'arn:aws:logs:'+R+':'+A+':log-group:/aws/lambda/bsg-proyecto7-processor:*'}])
buf=io.BytesIO()
with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
 z.writestr('lambda_function.py',code)
 z.write(Path(__file__).with_name('etl.py'), 'etl.py')
 z.write(Path(__file__).with_name('token_chunking.py'), 'token_chunking.py')
 root=Path(pypdf.__file__).parent
 for p in root.rglob('*'):
  if p.is_file() and '__pycache__' not in p.parts: z.write(p,'pypdf/'+str(p.relative_to(root)))
for attempt in range(10):
 try:
  f=lm.create_function(FunctionName='bsg-proyecto7-processor',Runtime='python3.12',Role=lr,Handler='lambda_function.handler',Code={'ZipFile':buf.getvalue()},Timeout=120,MemorySize=256,Environment={'Variables':{'BUCKET':B}});break
 except lm.exceptions.ResourceConflictException: f=lm.update_function_code(FunctionName='bsg-proyecto7-processor',ZipFile=buf.getvalue());break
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

