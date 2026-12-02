import json
import os

import boto3
from botocore.config import Config

# Funcao Lambda exposta pelo API Gateway (integracao proxy):
#   GET /comprovantes/{txId}
# Procura o txId no indice do DynamoDB e devolve o comprovante guardado no S3.
# 404 se a transferencia nao tem comprovante.
BUCKET = os.environ.get("BUCKET", "iceibank-comprovantes")
TABELA = os.environ.get("TABELA", "comprovantes")
ENDPOINT = os.environ.get("AWS_ENDPOINT_URL")

s3 = boto3.client("s3", config=Config(s3={"addressing_style": "path"}) if ENDPOINT else None)
tabela = boto3.resource("dynamodb").Table(TABELA)


def resposta(status: int, corpo: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "body": json.dumps(corpo, ensure_ascii=False),
    }


def handler(event, context):
    tx_id = (event.get("pathParameters") or {}).get("txId")
    if not tx_id:
        return resposta(400, {"detail": "Informe o txId."})

    # O indice no DynamoDB e a fonte de verdade de "existe comprovante para este txId"
    item = tabela.get_item(Key={"txId": tx_id}).get("Item")
    if item is None:
        return resposta(404, {"detail": f"Comprovante da transferencia {tx_id} nao encontrado."})

    objeto = s3.get_object(Bucket=BUCKET, Key=f"comprovantes/{tx_id}.json")
    return resposta(200, json.loads(objeto["Body"].read()))
