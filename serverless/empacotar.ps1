# Empacota cada funcao Lambda num .zip com o lambda_function.py na raiz, em
# serverless/build (montada em /serverless dentro do LocalStack).
# Uso, na raiz do repositorio:  powershell -File serverless/empacotar.ps1
$pasta = Join-Path $PSScriptRoot 'build'
New-Item -ItemType Directory -Force -Path $pasta | Out-Null
foreach ($funcao in 'gerar-comprovante', 'consultar-comprovante') {
    $origem = Join-Path $PSScriptRoot "$funcao/lambda_function.py"
    $destino = Join-Path $pasta "$funcao.zip"
    Compress-Archive -Path $origem -DestinationPath $destino -Force
    Write-Host "Empacotada: $destino"
}
