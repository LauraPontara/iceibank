from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import config
from auth.interno import exigir_token_interno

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


@router.get("/transacoes")
def transacoes(request: Request):
    estado = request.app.state.estado
    with estado.lock:
        return {
            "coordenacoes": list(estado.coordenacoes.values()),
            "participacoes": list(estado.participacoes.values()),
            "vetor": request.app.state.relogio.atual(),
        }
