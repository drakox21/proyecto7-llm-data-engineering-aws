"""Actualiza únicamente el código de la Lambda incremental, usando un ZIP preparado."""
import argparse
import pathlib
import boto3

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('zipfile', help='ZIP con lambda_function.py, etl.py y pypdf')
args = parser.parse_args()
client = boto3.client('lambda')
result = client.update_function_code(FunctionName='bsg-proyecto7-processor', ZipFile=pathlib.Path(args.zipfile).read_bytes())
client.get_waiter('function_updated').wait(FunctionName='bsg-proyecto7-processor')
print('Función actualizada:', result['FunctionArn'], 'SHA256:', result['CodeSha256'])

