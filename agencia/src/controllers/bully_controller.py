from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

import config
from auth.interno import exigir_token_interno

router = APIRouter()


class EleicaoBody(BaseModel):
    origemId: int = Field(ge=0, lt=config.NUMERO_AGENCIAS)
    vetorEnvio: list[int] = Field(min_length=config.NUMERO_AGENCIAS, max_length=config.NUMERO_AGENCIAS)


class CoordenadorBody(BaseModel):
    liderId: int = Field(ge=0, lt=config.NUMERO_AGENCIAS)
    vetorEnvio: list[int] = Field(min_length=config.NUMERO_AGENCIAS, max_length=config.NUMERO_AGENCIAS)


# Eleicao e anuncio de coordenador sao rotas internas: so outras agencias, com o token
@router.post("/bully/eleicao", dependencies=[Depends(exigir_token_interno)])
def receber_eleicao(body: EleicaoBody, request: Request):
    request.app.state.bully.receber_eleicao(body.origemId, body.vetorEnvio)
    return {"ok": True}


@router.post("/bully/coordenador", dependencies=[Depends(exigir_token_interno)])
def receber_coordenador(body: CoordenadorBody, request: Request):
    request.app.state.bully.receber_coordenador(body.liderId, body.vetorEnvio)
    return {"ok": True}


# Continua publica: o app Flutter e o site consultam a lider sem conhecer o segredo
@router.get("/bully/lider")
def obter_lider(request: Request):
    return {"idAgencia": request.app.state.id_agencia, "liderAtual": request.app.state.bully.obter_lider_atual()}
