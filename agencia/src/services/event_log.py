import json
import os
import threading
from datetime import datetime, timezone

import config


class RegistroEventos:
    def __init__(self, nome_agencia):
        self.nome_agencia = nome_agencia
        os.makedirs(config.DATA_DIR, exist_ok=True)
        self.caminho_arquivo = os.path.join(config.DATA_DIR, f"eventos-{nome_agencia}.jsonl")
        self._lock = threading.Lock()

    def registrar(self, tipo, timestamp_vetorial, detalhes):
        evento = {
            "agencia": self.nome_agencia,
            "tipo": tipo,
            "timestampVetorial": timestamp_vetorial,
            "horaParede": datetime.now(timezone.utc).isoformat(),
            "detalhes": detalhes,
        }
        with self._lock:
            with open(self.caminho_arquivo, "a", encoding="utf-8") as arquivo:
                arquivo.write(json.dumps(evento, ensure_ascii=False) + "\n")
        print(f"[Vetor {timestamp_vetorial}] {tipo} {detalhes}")
        return evento
