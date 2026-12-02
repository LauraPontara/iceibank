import threading
import time

import config
from repositories.conta_repository import saldo_disponivel
from services import cliente_interno
from services.falhas import falhar

TIMEOUT_S = 2
INTERVALO_RESOLUCAO_S = 3


class Participante:
    """Papel de PARTICIPANTE no 2PC: cada agencia envolvida na transferencia (a do
    debito e a do credito) responde a "preparar" e "decidir".

    Ordem dos locks: sempre o relogio primeiro e depois o estado, a mesma ordem dos
    controllers de conta, para nao haver deadlock entre threads."""

    def __init__(self, id_agencia, relogio, registro, estado):
        self.id_agencia = id_agencia
        self.relogio = relogio
        self.registro = registro
        self.estado = estado
        self._avisou_bloqueio = set()
        self._resolvendo = threading.Lock()

    def preparar(self, tx_id, operacao, coordenador, vetor_envio=None) -> dict:
        """FASE 1: vota. So vota SIM se tem certeza de que conseguira aplicar a
        operacao quando o coordenador mandar. E, ao votar SIM, se COMPROMETE: grava a
        promessa em disco ANTES de responder."""
        with self.relogio.exclusivo(), self.estado.lock:
            if vetor_envio:
                self.relogio.ao_receber(vetor_envio)

            # A chave inclui o tipo porque, numa transferencia entre contas da MESMA
            # agencia, ela participa duas vezes da mesma transacao (debito e credito).
            chave = f"{tx_id}:{operacao['tipo']}"
            existente = self.estado.participacoes.get(chave)
            if existente is not None:
                # Idempotencia: o coordenador pode repetir a pergunta
                voto = "NAO" if existente["estado"] == "ABORTADO" else "SIM"
                return {"voto": voto, "motivo": existente.get("motivo"), "vetorEnvio": self.relogio.ao_enviar()}

            conta = self.estado.contas.get(operacao["idConta"])
            motivo = None
            if conta is None:
                motivo = "Conta não encontrada nesta agência."
            elif operacao["tipo"] == "DEBITO" and saldo_disponivel(conta) < operacao["valor"]:
                motivo = "Saldo insuficiente."

            if motivo:
                self.estado.participacoes[chave] = {
                    "txId": tx_id, "coordenador": coordenador, "operacao": operacao, "estado": "ABORTADO", "motivo": motivo,
                }
                self.estado.salvar()
                self.registro.registrar("2PC_VOTO_NAO", self.relogio.evento_local(), {"txId": tx_id, "motivo": motivo})
                return {"voto": "NAO", "motivo": motivo, "vetorEnvio": self.relogio.ao_enviar()}

            if operacao["tipo"] == "DEBITO":
                # O dinheiro continua na conta, mas fica travado ate a decisao
                conta["reservado"] = conta.get("reservado", 0) + operacao["valor"]
            self.estado.participacoes[chave] = {
                "txId": tx_id, "coordenador": coordenador, "operacao": operacao, "estado": "PREPARADO",
            }
            self.estado.salvar()  # promessa duravel ANTES de responder SIM
            self.registro.registrar("2PC_VOTO_SIM", self.relogio.evento_local(), {"txId": tx_id, "operacao": operacao})
            falhar("participante-apos-votar")  # caiu depois de se comprometer, antes de responder
            return {"voto": "SIM", "vetorEnvio": self.relogio.ao_enviar()}

    def decidir(self, tx_id, decisao, vetor_envio=None) -> dict:
        """FASE 2: aplica (COMMIT) ou descarta (ABORT) a operacao preparada.
        Idempotente: receber a mesma decisao duas vezes e seguro."""
        with self.relogio.exclusivo(), self.estado.lock:
            if vetor_envio:
                self.relogio.ao_receber(vetor_envio)

            minhas = [p for p in self.estado.participacoes.values() if p["txId"] == tx_id]
            if not minhas:
                if decisao == "ABORT":
                    return {"ok": True, "vetorEnvio": self.relogio.ao_enviar()}
                return {"erro": "Transação desconhecida por este participante."}

            falhar("participante-antes-de-aplicar")  # caiu com a decisao em maos, sem aplica-la
            for p in minhas:
                if p["estado"] != "PREPARADO":
                    continue
                conta = self.estado.contas[p["operacao"]["idConta"]]
                tipo, valor = p["operacao"]["tipo"], p["operacao"]["valor"]
                if decisao == "COMMIT":
                    if tipo == "DEBITO":
                        conta["saldo"] -= valor
                        conta["reservado"] -= valor
                    else:
                        conta["saldo"] += valor
                    p["estado"] = "COMMITADO"
                else:
                    if tipo == "DEBITO":
                        conta["reservado"] -= valor
                    p["estado"] = "ABORTADO"
                self.registro.registrar(f"2PC_{decisao}_APLICADO", self.relogio.evento_local(), {
                    "txId": tx_id, "tipo": tipo, "valor": valor,
                })
            # saldo, reserva e estado da transacao mudam juntos, de forma atomica
            self.estado.salvar()
            return {"ok": True, "vetorEnvio": self.relogio.ao_enviar()}

    def resolver_em_duvida(self) -> None:
        """Quem votou SIM e nunca recebeu a decisao (o coordenador caiu, a rede
        falhou...) esta "em duvida": nao pode decidir sozinho. So resta perguntar ao
        coordenador, repetidamente, ate conseguir resposta."""
        if not self._resolvendo.acquire(blocking=False):
            return
        try:
            with self.estado.lock:
                em_duvida = [dict(p) for p in self.estado.participacoes.values() if p["estado"] == "PREPARADO"]
            for p in em_duvida:
                coordenador = next(a for a in config.AGENCIAS if a["id"] == p["coordenador"])
                try:
                    resposta = cliente_interno.get(f"{coordenador['url']}/2pc/status/{p['txId']}", timeout=TIMEOUT_S)
                    resposta.raise_for_status()
                    decisao = resposta.json().get("decisao")
                except cliente_interno.exceptions.RequestException:
                    if p["txId"] not in self._avisou_bloqueio:
                        self._avisou_bloqueio.add(p["txId"])
                        self.registro.registrar("2PC_BLOQUEADA_AGUARDANDO_COORDENADOR", self.relogio.evento_local(), {
                            "txId": p["txId"], "coordenador": p["coordenador"],
                        })
                    continue
                if decisao in ("COMMIT", "ABORT"):
                    self.registro.registrar("2PC_RESOLVIDA_POR_CONSULTA", self.relogio.evento_local(), {
                        "txId": p["txId"], "decisao": decisao,
                    })
                    self.decidir(p["txId"], decisao)
                    self._avisou_bloqueio.discard(p["txId"])
        finally:
            self._resolvendo.release()

    def iniciar_resolucao(self, intervalo_s=INTERVALO_RESOLUCAO_S) -> None:
        def laco():
            while True:
                try:
                    self.resolver_em_duvida()
                except Exception as erro:
                    print(f"[2pc] falha ao resolver transacoes em duvida: {erro!r}")
                time.sleep(intervalo_s)

        threading.Thread(target=laco, name=f"resolucao-2pc-agencia-{self.id_agencia}", daemon=True).start()
