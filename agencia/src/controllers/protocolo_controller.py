import copy
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import config
from auth.interno import exigir_token_interno
from controllers.transferencias_controller import resposta_do_resumo, resposta_json

# Rotas internas do 2PC: so outras agencias chamam, sempre com o token compartilhado
router = APIRouter(prefix="/2pc", dependencies=[Depends(exigir_token_interno)])


class OperacaoBody(BaseModel):
    tipo: Literal["DEBITO", "CREDITO"]
    idConta: int
    valor: float = Field(gt=0)


class PrepararBody(BaseModel):
    txId: str
    operacao: OperacaoBody
    coordenador: int = Field(ge=0, lt=config.NUMERO_AGENCIAS)
    vetorEnvio: list[int] | None = None


class CoordenarBody(BaseModel):
    idOrigem: int
    idDestino: int
    valor: float = Field(gt=0)
    txId: str | None = None


class DecidirBody(BaseModel):
    txId: str
    decisao: Literal["COMMIT", "ABORT"]
    vetorEnvio: list[int] | None = None


@router.post("/preparar")
def preparar(body: PrepararBody, request: Request):
    return request.app.state.participante.preparar(body.txId, body.operacao.model_dump(), body.coordenador, body.vetorEnvio)


@router.post("/decidir")
def decidir(body: DecidirBody, request: Request):
    resultado = request.app.state.participante.decidir(body.txId, body.decisao, body.vetorEnvio)
    if "erro" in resultado:
        return JSONResponse(status_code=409, media_type="application/json; charset=utf-8", content=resultado)
    return resultado


@router.post("/coordenar")
def coordenar(body: CoordenarBody, request: Request):
    """Outra agencia recebeu a transferencia e pede para esta lider coordenar."""
    estado_app = request.app.state
    if estado_app.bully.obter_lider_atual() != estado_app.id_agencia:
        return resposta_json(409, {"detail": "Esta agência não é a líder."})
    resumo = estado_app.coordenador.coordenar(body.idOrigem, body.idDestino, body.valor, tx_id=body.txId)
    return resposta_json(*resposta_do_resumo(resumo))


@router.get("/status/{tx_id}")
def status(tx_id: str, request: Request):
    """Um participante em duvida pergunta qual foi a decisao."""
    return request.app.state.coordenador.status_de(tx_id)


@router.get("/transacoes")
def transacoes(request: Request):
    # O vetor e lido antes de pegar o lock do estado: a ordem dos locks e sempre
    # relogio e depois estado, nunca o contrario.
    vetor = request.app.state.relogio.atual()
    estado = request.app.state.estado
    with estado.lock:
        # Copia dentro do lock: a resposta e serializada depois, com o lock ja solto
        return {
            "coordenacoes": copy.deepcopy(list(estado.coordenacoes.values())),
            "participacoes": copy.deepcopy(list(estado.participacoes.values())),
            # So saldo e reserva (sem nome nem hash de senha), para conferir o invariante
            "contas": [
                {"id": c["id"], "saldo": c["saldo"], "reservado": c.get("reservado", 0)}
                for c in sorted(estado.contas.values(), key=lambda c: c["id"])
            ],
            # Eventos de decisao gravados e ainda nao publicados na nuvem (outbox)
            "outbox": sorted(estado.outbox),
            "vetor": vetor,
        }
