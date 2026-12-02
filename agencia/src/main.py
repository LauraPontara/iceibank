import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import config
from repositories.conta_repository import ContaRepository
from repositories.idempotencia_repository import IdempotenciaRepository
from services.armazenamento import EstadoDuravel
from routes import router
from services.bully_service import ServicoBully
from services.coordenador import Coordenador
from services.credito_remoto import aplicar_credito_remoto
from services.event_log import RegistroEventos
from services.eventos_nuvem import EventosNuvem
from services.mensageria import assinar, exigir_configuracao
from services.outbox import Outbox
from services.participante import Participante
from services.relogio_vetorial import RelogioVetorial

id_agencia = int(os.environ.get("AGENCIA_ID", "0"))
agencia_config = next((a for a in config.AGENCIAS if a["id"] == id_agencia), None)

if agencia_config is None:
    raise SystemExit(f"Agência {id_agencia} não configurada em config.py")

if not config.TOKEN_INTERNO:
    raise SystemExit("Defina TOKEN_INTERNO (segredo compartilhado entre as agências) antes de iniciar.")

ATRASO_ELEICAO_INICIAL_S = 1


class RespostaJsonUtf8(JSONResponse):
    # O Invoke-RestMethod do Windows PowerShell 5.1 le a resposta como
    # Latin-1 quando o Content-Type nao declara charset explicitamente,
    # corrompendo acentos. Declarar utf-8 aqui corrige isso.
    media_type = "application/json; charset=utf-8"


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    # O uvicorn so abre a porta depois deste ponto: o atraso garante que a agencia
    # ja consiga receber respostas e anuncios quando a eleicao comecar.
    threading.Timer(ATRASO_ELEICAO_INICIAL_S, app.state.bully.iniciar_eleicao).start()
    app.state.bully.iniciar_heartbeat()
    app.state.participante.iniciar_resolucao()
    app.state.coordenador.iniciar_reentrega()
    app.state.outbox.iniciar()
    yield


app = FastAPI(title=f"ICEIBank - Agência {id_agencia}", default_response_class=RespostaJsonUtf8, lifespan=ciclo_de_vida)


@app.exception_handler(HTTPException)
async def tratar_http_exception(request, exc: HTTPException):
    return RespostaJsonUtf8(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)

# Libera qualquer origem para simplificar o consumo pelo frontend estatico
# da Parte G (uso academico local - nao usar allow_origins=["*"] em producao).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.state.id_agencia = id_agencia
app.state.relogio = RelogioVetorial(id_agencia, config.NUMERO_AGENCIAS)
app.state.registro = RegistroEventos(f"agencia-{id_agencia}")
# Contas e chaves de idempotencia vivem no estado duravel, gravado em DATA_DIR
app.state.estado = EstadoDuravel(id_agencia)
app.state.contas = ContaRepository(app.state.estado)
app.state.idempotencia = IdempotenciaRepository(app.state.estado)
app.state.bully = ServicoBully(id_agencia, app.state.relogio, app.state.registro)
app.state.participante = Participante(id_agencia, app.state.relogio, app.state.registro, app.state.estado)
# Parte F: publica cada decisao num topico SNS (so com SNS_TOPIC_ARN definido),
# passando pelo outbox gravado no estado duravel
app.state.eventos_nuvem = EventosNuvem(id_agencia, app.state.relogio, app.state.registro)
app.state.outbox = Outbox(id_agencia, app.state.relogio, app.state.registro, app.state.estado, app.state.eventos_nuvem)
app.state.coordenador = Coordenador(
    id_agencia, app.state.relogio, app.state.registro, app.state.estado, app.state.participante,
    outbox=app.state.outbox,
)

# Recuperacao ANTES de aceitar requisicoes: decide o destino das transacoes que
# esta agencia coordenava quando caiu (aborto presumido para as nao decididas).
app.state.coordenador.recuperar()

app.include_router(router)

exigir_configuracao()

# Consumidor: aplica creditos publicados por outras agencias no RabbitMQ
assinar(id_agencia, aplicar_credito_remoto(app.state.contas, app.state.relogio, app.state.registro, app.state.idempotencia))

if __name__ == "__main__":
    import uvicorn

    porta = int(agencia_config["url"].rsplit(":", 1)[1])
    print(f"[Agência {id_agencia}] ouvindo na porta {porta}")
    uvicorn.run(app, host="0.0.0.0", port=porta)
