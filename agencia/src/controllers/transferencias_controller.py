from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import config
from auth.security import exigir_dono_ou_admin, exigir_usuario_ou_admin
from services import cliente_interno

router = APIRouter()

# A lider pode precisar esperar o prazo do voto (2s) e a entrega da decisao (2s)
TIMEOUT_ENCAMINHAMENTO_S = 15
STATUS_POR_RESULTADO = {"COMMIT": 200, "ABORT": 422, "EM_ANDAMENTO": 409}


class TransferenciaBody(BaseModel):
    idOrigem: int
    idDestino: int
    valor: float = Field(gt=0)
    idempotencyKey: str


def resposta_json(status: int, corpo: dict) -> JSONResponse:
    return JSONResponse(status_code=status, media_type="application/json; charset=utf-8", content=corpo)


def resposta_do_resumo(resumo: dict) -> tuple[int, dict]:
    """200 com COMMIT, 422 com ABORT e os motivos, 409 se a mesma transferencia ja
    esta em andamento. Fora do COMMIT, o detail leva a mensagem para o site e o app."""
    status = STATUS_POR_RESULTADO[resumo["resultado"]]
    if status != 200:
        resumo = {**resumo, "detail": resumo["mensagem"]}
    return status, resumo


def executar_transferencia(id_origem: int, id_destino: int, valor: float, chave: str, request: Request) -> tuple[int, dict]:
    """Qualquer agencia recebe o pedido do cliente, mas quem COORDENA o 2PC e sempre
    a lider eleita pelo Bully. Se esta agencia nao for a lider, encaminha o pedido.
    A chave de idempotencia vira o id da transacao: reenviar o mesmo pedido nao
    transfere duas vezes, nem se a lider mudar no meio (os participantes tambem
    reconhecem o id)."""
    estado_app = request.app.state
    lider = estado_app.bully.obter_lider_atual()
    if lider is None:
        return 503, {"detail": "Sem líder eleito no momento. Tente novamente."}

    if lider == estado_app.id_agencia:
        return resposta_do_resumo(estado_app.coordenador.coordenar(id_origem, id_destino, valor, tx_id=chave))

    url = next(a for a in config.AGENCIAS if a["id"] == lider)["url"]
    try:
        resposta = cliente_interno.post(
            f"{url}/2pc/coordenar",
            json={"idOrigem": id_origem, "idDestino": id_destino, "valor": valor, "txId": chave},
            timeout=TIMEOUT_ENCAMINHAMENTO_S,
        )
        return resposta.status_code, resposta.json()
    except (cliente_interno.exceptions.RequestException, ValueError):
        # Ou nada foi aplicado, ou o 2PC termina sozinho (reentrega e consulta)
        return 503, {"detail": "Coordenador indisponível. Nada foi aplicado ou a transação será concluída; consulte o saldo."}


@router.post("/transferencias")
def transferir(body: TransferenciaBody, request: Request, token: dict = Depends(exigir_usuario_ou_admin)):
    exigir_dono_ou_admin(token, body.idOrigem)
    if body.idOrigem == body.idDestino:
        raise HTTPException(status_code=400, detail="Origem e destino devem ser diferentes.")
    status, corpo = executar_transferencia(body.idOrigem, body.idDestino, body.valor, body.idempotencyKey, request)
    return resposta_json(status, corpo)
