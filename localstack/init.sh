#!/bin/sh
# Cria, dentro do LocalStack, os recursos "AWS" do ICEIBank.
# Rode UMA vez a cada vez que o LocalStack subir (ele nao guarda estado entre
# reinicios):  docker compose exec localstack sh /scripts/init.sh
# Antes, empacote as funcoes:  powershell -File serverless/empacotar.ps1
set -e
CONTA=000000000000
REGIAO=us-east-1
PAPEL=arn:aws:iam::$CONTA:role/lambda-role
AMBIENTE="Variables={BUCKET=iceibank-comprovantes,TABELA=comprovantes}"

echo "Criando topico SNS, fila SQS e a inscricao entre eles..."
awslocal sns create-topic --name iceibank-transferencias-concluidas
awslocal sqs create-queue --queue-name comprovantes
awslocal sns subscribe \
  --topic-arn arn:aws:sns:$REGIAO:$CONTA:iceibank-transferencias-concluidas \
  --protocol sqs \
  --notification-endpoint arn:aws:sqs:$REGIAO:$CONTA:comprovantes \
  --attributes RawMessageDelivery=true

echo "Criando bucket S3 e tabela DynamoDB..."
awslocal s3 mb s3://iceibank-comprovantes
awslocal dynamodb create-table \
  --table-name comprovantes \
  --attribute-definitions AttributeName=txId,AttributeType=S \
  --key-schema AttributeName=txId,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST

echo "Criando o papel (IAM) e a funcao gerar-comprovante, e ligando a fila a ela..."
awslocal iam create-role \
  --role-name lambda-role \
  --assume-role-policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
awslocal lambda create-function \
  --function-name gerar-comprovante \
  --runtime python3.12 \
  --handler lambda_function.handler \
  --role $PAPEL \
  --zip-file fileb:///serverless/gerar-comprovante.zip \
  --environment "$AMBIENTE"
awslocal lambda wait function-active-v2 --function-name gerar-comprovante
awslocal lambda create-event-source-mapping \
  --function-name gerar-comprovante \
  --event-source-arn arn:aws:sqs:$REGIAO:$CONTA:comprovantes \
  --batch-size 5 \
  --function-response-types ReportBatchItemFailures

echo "Criando a funcao consultar-comprovante e a API (API Gateway) que a expoe..."
awslocal lambda create-function \
  --function-name consultar-comprovante \
  --runtime python3.12 \
  --handler lambda_function.handler \
  --role $PAPEL \
  --zip-file fileb:///serverless/consultar-comprovante.zip \
  --environment "$AMBIENTE"
awslocal lambda wait function-active-v2 --function-name consultar-comprovante

API=$(awslocal apigateway create-rest-api --name iceibank-comprovantes --query id --output text)
RAIZ=$(awslocal apigateway get-resources --rest-api-id $API --query 'items[?path==`/`].id' --output text)
COLECAO=$(awslocal apigateway create-resource --rest-api-id $API --parent-id $RAIZ --path-part comprovantes --query id --output text)
ITEM=$(awslocal apigateway create-resource --rest-api-id $API --parent-id $COLECAO --path-part '{txId}' --query id --output text)
awslocal apigateway put-method --rest-api-id $API --resource-id $ITEM \
  --http-method GET --authorization-type NONE --request-parameters method.request.path.txId=true
# Integracao proxy: o API Gateway repassa a requisicao inteira para a Lambda
awslocal apigateway put-integration --rest-api-id $API --resource-id $ITEM \
  --http-method GET --type AWS_PROXY --integration-http-method POST \
  --uri arn:aws:apigateway:$REGIAO:lambda:path/2015-03-31/functions/arn:aws:lambda:$REGIAO:$CONTA:function:consultar-comprovante/invocations
awslocal lambda add-permission --function-name consultar-comprovante \
  --statement-id apigateway-get --action lambda:InvokeFunction --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:$REGIAO:$CONTA:$API/*/GET/comprovantes/*"
awslocal apigateway create-deployment --rest-api-id $API --stage-name dev

echo "Pronto. Consulte um comprovante em:"
echo "  http://localhost:4566/restapis/$API/dev/_user_request_/comprovantes/<txId>"
