import json
import os
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

# Funcao Lambda acionada por uma fila SQS. Cada mensagem e o resultado de uma
# transferencia (publicado pela agencia coordenadora via SNS). Para cada uma:
#   1. grava o comprovante (JSON) num bucket S3;
#   2. registra um indice no DynamoDB, com chave txId.
# SQS entrega "pelo menos uma vez", entao a funcao precisa ser IDEMPOTENTE.
BUCKET = os.environ.get("BUCKET", "iceibank-comprovantes")
TABELA = os.environ.get("TABELA", "comprovantes")
ENDPOINT = os.environ.get("AWS_ENDPOINT_URL")  # definido no LocalStack; ausente na AWS real

# Contra um endpoint local, o S3 precisa de enderecos no estilo caminho (host/bucket/chave)
s3 = boto3.client("s3", config=Config(s3={"addressing_style": "path"}) if ENDPOINT else None)
tabela = boto3.resource("dynamodb").Table(TABELA)


def ler_evento(corpo: str) -> dict:
    externo = json.loads(corpo)
    # Sem "raw message delivery", o SNS embrulha o evento num envelope com o campo Message
    return json.loads(externo["Message"]) if "Message" in externo else externo


def processar(ev: dict) -> None:
    comprovante = {
        **ev,
        "emitidoEm": datetime.now(timezone.utc).isoformat(),
        "mensagem": "Transferencia concluida." if ev["resultado"] == "COMMIT" else "Transferencia nao realizada.",
    }
    # Regravar o mesmo objeto numa reentrega e inofensivo: a chave e o txId
    s3.put_object(
        Bucket=BUCKET,
        Key=f"comprovantes/{ev['txId']}.json",
        Body=json.dumps(comprovante, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )
    try:
        tabela.put_item(
            Item={
                "txId": ev["txId"],
                "resultado": ev["resultado"],
                "valor": Decimal(str(ev["valor"])),  # o DynamoDB nao aceita float
                "idOrigem": ev["idOrigem"],
                "idDestino": ev["idDestino"],
                "emitidoEm": comprovante["emitidoEm"],
            },
            ConditionExpression="attribute_not_exists(txId)",  # reentrega da mesma mensagem: ignora
        )
    except ClientError as erro:
        if erro.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def handler(event, context):
    falhas = []
    for registro in event["Records"]:
        try:
            processar(ler_evento(registro["body"]))
        except Exception as erro:
            print(f"falha ao processar {registro['messageId']}: {erro!r}")
            falhas.append({"itemIdentifier": registro["messageId"]})  # so esta mensagem volta para a fila
    return {"batchItemFailures": falhas}
