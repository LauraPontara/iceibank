# iceibank
Trabalho Prático do Laboratório de Desenvolvimento de Aplicações Móveis e Distribuídas

## Vídeo da Sprint 4

[![Vídeo de apresentação da Sprint 4](evidencias/video/capa-sprint-4.png)](evidencias/video/apresentacao-sprint-4.mp4)

Clique na imagem para assistir (4min34s, sem áudio). O vídeo usa gravações reais do sistema rodando no Docker Compose. Ele passa pela persistência em volumes, as rotas internas com token, a transferência em duas fases (2PC) com COMMIT e com ABORT, as quedas do participante e da coordenadora, o bloqueio do 2PC, o comprovante na nuvem local (LocalStack), o padrão outbox e o app Flutter usando o 2PC.

## Vídeo das Sprints 2 e 3

[![Vídeo de apresentação das Sprints 2 e 3](evidencias/video/capa.png)](evidencias/video/apresentacao-sprints-2-e-3.mp4)

Clique na imagem para assistir (4min49s, sem áudio). O vídeo usa gravações reais do sistema rodando: as 3 agências conectadas ao RabbitMQ no CloudAMQP, o site e o app Flutter num celular Android. Ele passa pela mensageria com relógio vetorial, a resiliência da fila e a dead-letter queue (Sprint 2), e pela eleição de líder com failover, o app com painel da líder, o tratamento de erros e o modo offline-first com conflito (Sprint 3).

## Docker Compose, 2PC e nuvem local (Sprint 4)

A partir do Sprint 4, as 3 agências, o RabbitMQ e o LocalStack sobem pelo `docker compose`. Cada agência grava o seu estado (contas, reservas e transações do 2PC) em um volume nomeado, então os dados sobrevivem a um `restart` e a um `down` sem `-v`. As portas continuam 4030, 4031 e 4032. As transferências entre agências agora passam pelo 2PC, coordenado pela líder do Bully.

Antes da primeira vez, crie o `.env` a partir do exemplo e troque os valores. O `.env` não é versionado.

```powershell
Copy-Item .env.example .env
```

O `TOKEN_INTERNO` é obrigatório: sem ele as agências não sobem, e as rotas internas (Bully e 2PC) recusam chamadas sem o cabeçalho `x-token-interno`. O `LOCALSTACK_AUTH_TOKEN` é o token da sua conta no LocalStack. Para subir só as agências e o RabbitMQ:

```powershell
docker compose up -d --build
```

Para subir também a nuvem local, empacote as funções Lambda, suba com o perfil `nuvem` e crie os recursos (tópico SNS, fila SQS, bucket S3, tabela DynamoDB, as duas funções e a API). O LocalStack não guarda estado, então o `init.sh` precisa rodar de novo sempre que ele reiniciar:

```powershell
powershell -File serverless/empacotar.ps1
docker compose --profile nuvem up -d --build
docker compose exec localstack sh /scripts/init.sh
```

O `init.sh` termina mostrando a URL da API de comprovantes (`GET /comprovantes/{txId}`). Para ver as transações do 2PC, os eventos pendentes no outbox e o invariante da soma dos saldos:

```powershell
python agencia/transacoes.py
docker compose logs -f agencia-2
```

Para testar as falhas da Parte D, defina o ponto de falha da agência e recrie só ela. Por exemplo, para a coordenadora cair logo depois de decidir:

```powershell
$env:FALHA_2PC_2 = "coordenador-apos-decidir"
docker compose up -d agencia-2
```

Os testes de unidade rodam fora do Docker:

```powershell
cd agencia
python -m pytest tests
```

Para desligar tudo e apagar os volumes (zera as contas):

```powershell
docker compose --profile nuvem down -v
```

## RabbitMQ (Sprint 2)

As agências trocam créditos entre si por mensageria. O broker pode ser uma instância gratuita no CloudAMQP (plano Little Lemur, o caminho principal do roteiro) ou um RabbitMQ local em Docker. A aplicação funciona igual nos dois casos, só muda o valor de `RABBITMQ_URL`.

Com o CloudAMQP, copie a AMQP URL da instância (ela contém a senha, então não a coloque em commits) e defina a variável antes de iniciar cada agência:

```powershell
$env:RABBITMQ_URL = "amqps://usuario:senha@host.cloudamqp.com/vhost"
```

Para rodar local, em Docker:

```powershell
docker run -d --name rabbitmq-iceibank -p 5672:5672 -p 15672:15672 rabbitmq:3-management
```

O painel fica em http://localhost:15672. Antes de iniciar cada agência, defina a URL do broker:

```powershell
$env:RABBITMQ_URL = "amqp://guest:guest@localhost:5672/"
```

Sem `RABBITMQ_URL` a agência não sobe. A exchange `iceibank.eventos` (topic), as filas `fila-agencia-N` e a fila de mensagens mortas `fila-mensagens-mortas` são criadas automaticamente. Se as filas já existirem sem o argumento de dead-letter (criadas por uma versão anterior), apague-as uma vez com `docker exec rabbitmq-iceibank rabbitmqctl delete_queue fila-agencia-0` (e `-1`, `-2`).

Testes do relógio vetorial e linha do tempo causal:

```powershell
cd agencia
python -m unittest discover -s tests
python mesclar_logs.py
```

## Conta de administrador

O administrador faz login em `/admin/entrar` no frontend e pode criar contas com saldo inicial, depositar, sacar e transferir entre quaisquer contas das 3 agências. Serve para testar o sistema sem usar o terminal.

As credenciais vêm de variáveis de ambiente, definidas ao iniciar cada agência. Sem elas, o login de administrador fica desabilitado (resposta 503).

```powershell
cd "C:\faculdade\Lab\iceibank\agencia"
$env:AGENCIA_ID = "0"
$env:RABBITMQ_URL = "amqp://guest:guest@localhost:5672/"
$env:TOKEN_INTERNO = "<o mesmo segredo nas 3 agências>"
$env:ICEIBANK_ADMIN_USUARIO = "admin"
$env:ICEIBANK_ADMIN_SENHA = "<escolha uma senha>"
py src/main.py
```

Use o mesmo usuário e a mesma senha nas 3 agências, porque o token de administrador é aceito por todas.

## Demonstração

O script `demo.ps1` sobe o RabbitMQ, as 3 agências (como processos locais, fora do compose) e o site, cria as contas de teste, instala o app no celular conectado por USB e mostra no final os dados de login e os saldos. O celular precisa estar no mesmo Wi-Fi do computador.

```powershell
powershell -ExecutionPolicy Bypass -File .\demo.ps1
powershell -ExecutionPolicy Bypass -File .\demo.ps1 -Parar
```

## Eleição de líder (Sprint 3)

Ao subir, cada agência dispara uma eleição pelo algoritmo de Bully e passa a verificar a líder a cada 3 segundos. Para consultar quem é a líder e reconstruir o histórico de lideranças a partir dos logs:

```powershell
Invoke-RestMethod -Uri "http://localhost:4030/bully/lider" -Method Get
cd agencia
python historico_lideranca.py
```

## App Flutter (Sprint 3)

O app fica em `app_mobile/` e fala com as agências pela rede Wi-Fi, então celular e computador precisam estar na mesma rede. Com o celular conectado por USB e a depuração ativa:

```powershell
cd app_mobile
flutter pub get
flutter run --dart-define=AGENCIA_HOST=<IP do computador no Wi-Fi>
```

O IP também pode ser trocado na tela de login. Os testes de integração rodam no próprio celular, com as 3 agências no ar:

```powershell
flutter test integration_test --dart-define=AGENCIA_HOST=<IP do computador no Wi-Fi>
```
