import json
import os
import threading
from datetime import datetime, timezone

# Publica, num topico SNS (na nuvem local, o LocalStack), o resultado de cada
# transferencia decidida. E uma notificacao "melhor esforco": acontece FORA do
# caminho critico do 2PC. Se a nuvem estiver fora do ar, a transferencia nao e
# afetada (so o comprovante deixa de ser gerado).
#
# So fica ativo se SNS_TOPIC_ARN estiver definido. O endpoint vem de
# AWS_ENDPOINT_URL (ex.: http://localstack:4566), lido pelo proprio boto3.
TOPICO = os.environ.get("SNS_TOPIC_ARN", "")
TIMEOUT_S = 2


def criar_cliente_sns():
    import boto3
    from botocore.config import Config

    # Timeout curto e nenhuma nova tentativa: quem insiste, se precisar, e quem chama
    config = Config(connect_timeout=TIMEOUT_S, read_timeout=TIMEOUT_S, retries={"max_attempts": 0})
    # O botocore so le AWS_DEFAULT_REGION; o compose (como no roteiro) define AWS_REGION
    regiao = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    return boto3.client("sns", region_name=regiao, config=config)


def montar_evento(coord: dict, id_agencia: int) -> dict:
    debito = next(p["operacao"] for p in coord["participantes"] if p["operacao"]["tipo"] == "DEBITO")
    credito = next(p["operacao"] for p in coord["participantes"] if p["operacao"]["tipo"] == "CREDITO")
    return {
        "txId": coord["txId"],
        "resultado": coord["decisao"],  # COMMIT ou ABORT
        "idOrigem": debito["idConta"],
        "idDestino": credito["idConta"],
        "valor": debito["valor"],
        "coordenador": id_agencia,
        "decididaEm": datetime.now(timezone.utc).isoformat(),
    }


class EventosNuvem:
    def __init__(self, id_agencia, relogio, registro, topico=TOPICO, cliente=None):
        self.id_agencia = id_agencia
        self.relogio = relogio
        self.registro = registro
        self.topico = topico
        self.cliente = cliente
        if topico and cliente is None:
            try:
                self.cliente = criar_cliente_sns()
            except Exception as erro:
                # Configuracao da nuvem errada nao pode impedir a agencia de subir
                print(f"[nuvem] publicacao desativada: {erro!r}", flush=True)
                self.topico = ""

    @property
    def ativo(self) -> bool:
        return bool(self.topico)

    def publicar(self, evento: dict) -> bool:
        """Publica e devolve se deu certo. Nunca lanca excecao para quem chamou."""
        try:
            self.cliente.publish(TopicArn=self.topico, Message=json.dumps(evento, ensure_ascii=False))
        except Exception as erro:
            self.registro.registrar("NUVEM_PUBLICACAO_FALHOU", self.relogio.evento_local(), {
                "txId": evento["txId"], "erro": type(erro).__name__,
            })
            return False
        self.registro.registrar("NUVEM_EVENTO_PUBLICADO", self.relogio.evento_local(), {"txId": evento["txId"]})
        return True

    def publicar_decisao(self, coord: dict) -> None:
        # O boto3 e sincrono: a publicacao roda numa thread propria para que nem o
        # timeout da nuvem atrase a fase 2 do 2PC
        if not self.ativo:
            return
        evento = montar_evento(coord, self.id_agencia)
        threading.Thread(target=self.publicar, args=(evento,), name=f"sns-{coord['txId']}", daemon=True).start()
