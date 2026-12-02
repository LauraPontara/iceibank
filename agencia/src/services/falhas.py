import os
from datetime import datetime, timezone

import config


def falhar(ponto: str) -> None:
    """Injecao de falhas para os testes da Parte D: derruba o processo em um ponto
    exato do protocolo 2PC, UMA unica vez. Um arquivo marcador no volume impede que
    a agencia caia de novo toda vez que o Docker a reinicia (o que viraria um loop
    de quedas).

    Uso: defina FALHA_2PC com o nome do ponto (ex.: participante-apos-votar).
    Para repetir um cenario, apague o arquivo falha-*.consumida em DATA_DIR."""
    if os.environ.get("FALHA_2PC") != ponto:
        return
    id_agencia = os.environ.get("AGENCIA_ID", "0")
    marcador = os.path.join(config.DATA_DIR, f"falha-{id_agencia}-{ponto}.consumida")
    if os.path.exists(marcador):
        return
    with open(marcador, "w", encoding="utf-8") as arquivo:
        arquivo.write(datetime.now(timezone.utc).isoformat())
    # stdout, como o resto do log: no stderr o docker compose logs pode mostrar esta
    # linha fora de ordem em relacao aos eventos do protocolo
    print(f"[FALHA INJETADA] {ponto}: derrubando a agência {id_agencia} agora", flush=True)
    # os._exit encerra na hora, sem finally nem handlers: e o mais perto de um crash real
    os._exit(1)
