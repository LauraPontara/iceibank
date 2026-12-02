import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import config
from services import cliente_interno
from services.falhas import falhar

TIMEOUT_S = 2
INTERVALO_REENTREGA_S = 3


class Coordenador:
    """Papel de COORDENADOR no 2PC: quem conduz a transacao e DECIDE. No ICEIBank,
    e a agencia que o Bully elegeu como lider.

    Ordem dos locks: sempre o relogio primeiro e depois o estado (a mesma do
    participante e dos controllers de conta). Nenhuma chamada de rede acontece com
    um lock seguro."""

    def __init__(self, id_agencia, relogio, registro, estado, participante_local, outbox=None):
        self.id_agencia = id_agencia
        self.relogio = relogio
        self.registro = registro
        self.estado = estado
        # Quando a conta esta nesta propria agencia, o voto e a decisao vao direto ao
        # participante local, sem uma chamada HTTP para si mesma.
        self.participante_local = participante_local
        # Parte F: o evento de cada decisao vai para a nuvem pelo outbox
        self.outbox = outbox
        self._reentregando = threading.Lock()

    def _url_de(self, id_agencia):
        return next(a for a in config.AGENCIAS if a["id"] == id_agencia)["url"]

    def _pedir_voto(self, coord, p):
        tx_id = coord["txId"]
        try:
            if p["agencia"] == self.id_agencia:
                self.registro.registrar("2PC_PREPARAR_ENVIADO", self.relogio.evento_local(), {
                    "txId": tx_id, "para": p["agencia"], "operacao": p["operacao"],
                })
                resposta = self.participante_local.preparar(tx_id, p["operacao"], self.id_agencia)
            else:
                vetor_envio = self.relogio.ao_enviar()
                self.registro.registrar("2PC_PREPARAR_ENVIADO", vetor_envio, {
                    "txId": tx_id, "para": p["agencia"], "operacao": p["operacao"],
                })
                http = cliente_interno.post(
                    f"{self._url_de(p['agencia'])}/2pc/preparar",
                    json={"txId": tx_id, "operacao": p["operacao"], "coordenador": self.id_agencia, "vetorEnvio": vetor_envio},
                    timeout=TIMEOUT_S,
                )
                http.raise_for_status()
                resposta = http.json()
                self.relogio.ao_receber(resposta["vetorEnvio"])
            voto, motivo = resposta["voto"], resposta.get("motivo")
        except cliente_interno.exceptions.RequestException:
            # Sem resposta dentro do prazo conta como voto NAO
            voto, motivo = "NAO", "Agência não respondeu a tempo."
            self.registro.registrar("2PC_VOTO_TIMEOUT", self.relogio.evento_local(), {"txId": tx_id, "agencia": p["agencia"]})
        with self.estado.lock:
            p["voto"], p["motivo"] = voto, motivo

    def _entregar_decisao(self, coord, p):
        if p["confirmou"]:
            return
        tx_id, decisao = coord["txId"], coord["decisao"]
        try:
            if p["agencia"] == self.id_agencia:
                self.registro.registrar("2PC_DECISAO_ENVIADA", self.relogio.evento_local(), {
                    "txId": tx_id, "para": p["agencia"], "decisao": decisao,
                })
                resposta = self.participante_local.decidir(tx_id, decisao)
                if "erro" in resposta:
                    return
            else:
                vetor_envio = self.relogio.ao_enviar()
                self.registro.registrar("2PC_DECISAO_ENVIADA", vetor_envio, {
                    "txId": tx_id, "para": p["agencia"], "decisao": decisao,
                })
                http = cliente_interno.post(
                    f"{self._url_de(p['agencia'])}/2pc/decidir",
                    json={"txId": tx_id, "decisao": decisao, "vetorEnvio": vetor_envio},
                    timeout=TIMEOUT_S,
                )
                http.raise_for_status()
                self.relogio.ao_receber(http.json()["vetorEnvio"])
        except cliente_interno.exceptions.RequestException:
            return  # participante fora do ar: a reentrega periodica tenta de novo
        with self.estado.lock:
            p["confirmou"] = True

    def _concluir_se_tudo_confirmado(self, coord):
        with self.relogio.exclusivo(), self.estado.lock:
            if coord["estado"] == "DECIDIDA" and all(p["confirmou"] for p in coord["participantes"]):
                coord["estado"] = "CONCLUIDA"
                self.estado.salvar()
                self.registro.registrar("2PC_CONCLUIDA", self.relogio.evento_local(), {
                    "txId": coord["txId"], "decisao": coord["decisao"],
                })

    def _em_paralelo(self, funcao, coord, participantes):
        with ThreadPoolExecutor(max_workers=len(participantes) or 1) as executor:
            list(executor.map(lambda p: funcao(coord, p), participantes))

    @staticmethod
    def resumo(coord) -> dict:
        motivos = [p["motivo"] for p in coord["participantes"] if p["voto"] != "SIM" and p["motivo"]]
        if coord["decisao"] is None:
            resultado, mensagem = "EM_ANDAMENTO", "Esta transferência ainda está em andamento."
        elif coord["decisao"] == "COMMIT":
            resultado, mensagem = "COMMIT", "Transferência concluída."
        else:
            resultado = "ABORT"
            mensagem = "Transferência não realizada: " + (" ".join(motivos) or "abortada pelo coordenador.")
        return {
            "txId": coord["txId"],
            "resultado": resultado,
            "mensagem": mensagem,
            "motivos": motivos,
            "pendentesDeConfirmacao": [p["agencia"] for p in coord["participantes"] if not p["confirmou"]],
        }

    def coordenar(self, id_origem, id_destino, valor, tx_id=None) -> dict:
        tx_id = tx_id or str(uuid.uuid4())
        with self.relogio.exclusivo(), self.estado.lock:
            existente = self.estado.coordenacoes.get(tx_id)
            if existente is not None:
                # Idempotencia: o cliente reenviou a mesma transferencia (mesma chave)
                return self.resumo(existente)
            coord = {
                "txId": tx_id,
                "estado": "PREPARANDO",
                "decisao": None,
                "participantes": [
                    {
                        "agencia": config.agencia_responsavel(id_origem),
                        "operacao": {"tipo": "DEBITO", "idConta": id_origem, "valor": valor},
                        "voto": None, "motivo": None, "confirmou": False,
                    },
                    {
                        "agencia": config.agencia_responsavel(id_destino),
                        "operacao": {"tipo": "CREDITO", "idConta": id_destino, "valor": valor},
                        "voto": None, "motivo": None, "confirmou": False,
                    },
                ],
            }
            self.estado.coordenacoes[tx_id] = coord
            self.estado.salvar()
            self.registro.registrar("2PC_INICIO", self.relogio.evento_local(), {
                "txId": tx_id, "idOrigem": id_origem, "idDestino": id_destino, "valor": valor,
            })

        # FASE 1: pergunta a todos os participantes se podem se comprometer
        self._em_paralelo(self._pedir_voto, coord, coord["participantes"])
        falhar("coordenador-antes-de-decidir")

        # DECISAO: commit so se TODOS votaram SIM; qualquer outra coisa e abort.
        # Gravar a decisao em disco e o ponto sem volta da transacao.
        with self.relogio.exclusivo(), self.estado.lock:
            coord["decisao"] = "COMMIT" if all(p["voto"] == "SIM" for p in coord["participantes"]) else "ABORT"
            coord["estado"] = "DECIDIDA"
            if self.outbox is not None:
                self.outbox.registrar(coord)  # o evento e gravado junto com a decisao
            self.estado.salvar()
            self.registro.registrar(f"2PC_DECISAO_{coord['decisao']}", self.relogio.evento_local(), {"txId": tx_id})
        falhar("coordenador-apos-decidir")
        if self.outbox is not None:
            self.outbox.publicar_agora()  # notificacao opcional, fora do caminho critico

        # FASE 2: comunica a decisao a todos
        self._em_paralelo(self._entregar_decisao, coord, coord["participantes"])
        self._concluir_se_tudo_confirmado(coord)
        with self.estado.lock:
            return self.resumo(coord)

    def reentregar_pendentes(self) -> None:
        """Reenvia as decisoes que algum participante ainda nao confirmou."""
        if not self._reentregando.acquire(blocking=False):
            return
        try:
            with self.estado.lock:
                decididas = [c for c in self.estado.coordenacoes.values() if c["estado"] == "DECIDIDA"]
            for coord in decididas:
                pendentes = [p for p in coord["participantes"] if not p["confirmou"]]
                self._em_paralelo(self._entregar_decisao, coord, pendentes)
                self._concluir_se_tudo_confirmado(coord)
        finally:
            self._reentregando.release()

    def recuperar(self) -> None:
        """Chamado UMA vez, ao subir, antes de aceitar requisicoes. Transacoes que
        estavam na fase 1 quando a agencia caiu nunca chegaram a uma decisao: por
        seguranca, sao abortadas ("aborto presumido")."""
        with self.relogio.exclusivo(), self.estado.lock:
            mudou = False
            for coord in self.estado.coordenacoes.values():
                if coord["estado"] == "PREPARANDO":
                    coord["decisao"] = "ABORT"
                    coord["estado"] = "DECIDIDA"
                    if self.outbox is not None:
                        self.outbox.registrar(coord)
                    mudou = True
                    self.registro.registrar("2PC_ABORTO_PRESUMIDO", self.relogio.evento_local(), {"txId": coord["txId"]})
            if mudou:
                self.estado.salvar()

    def status_de(self, tx_id) -> dict:
        """Resposta a um participante em duvida: "qual foi a decisao?" """
        with self.estado.lock:
            coord = self.estado.coordenacoes.get(tx_id)
            if coord is None:
                return {"decisao": "ABORT", "observacao": "transação desconhecida (aborto presumido)"}
            if coord["decisao"]:
                return {"decisao": coord["decisao"]}
            return {"decisao": "EM_ANDAMENTO"}

    def iniciar_reentrega(self, intervalo_s=INTERVALO_REENTREGA_S) -> None:
        def laco():
            while True:
                time.sleep(intervalo_s)
                try:
                    self.reentregar_pendentes()
                except Exception as erro:
                    print(f"[2pc] falha na reentrega de decisoes: {erro!r}")

        threading.Thread(target=laco, name=f"reentrega-2pc-agencia-{self.id_agencia}", daemon=True).start()
