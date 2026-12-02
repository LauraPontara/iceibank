import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from services.armazenamento import EstadoDuravel
from services.coordenador import Coordenador
from services.participante import Participante
from services.relogio_vetorial import RelogioVetorial


class TestCoordenador(unittest.TestCase):
    """Agencia 0 e a lider. As contas 3 e 6 sao dela (participante local); a conta
    4 e da agencia 1, alcancada por HTTP (simulado nos testes)."""

    def setUp(self):
        self.estado = EstadoDuravel()
        self.estado.contas[3] = {"id": 3, "saldo": 100, "reservado": 0}
        self.estado.contas[6] = {"id": 6, "saldo": 0, "reservado": 0}
        self.registro = MagicMock()
        relogio = RelogioVetorial(0, 3)
        self.participante = Participante(0, relogio, self.registro, self.estado)
        self.coordenador = Coordenador(0, relogio, self.registro, self.estado, self.participante)

    def tipos_registrados(self):
        return [chamada.args[0] for chamada in self.registro.registrar.call_args_list]

    def test_commit_debita_e_credita(self):
        resumo = self.coordenador.coordenar(3, 6, 40, tx_id="tx")
        self.assertEqual(resumo["resultado"], "COMMIT")
        self.assertEqual(self.estado.contas[3]["saldo"], 60)
        self.assertEqual(self.estado.contas[6]["saldo"], 40)
        self.assertEqual(self.estado.coordenacoes["tx"]["estado"], "CONCLUIDA")

    def test_saldo_insuficiente_aborta_sem_efeito_residual(self):
        resumo = self.coordenador.coordenar(3, 6, 500, tx_id="tx")
        self.assertEqual(resumo["resultado"], "ABORT")
        self.assertEqual(resumo["motivos"], ["Saldo insuficiente."])
        self.assertEqual(self.estado.contas[3], {"id": 3, "saldo": 100, "reservado": 0})
        self.assertEqual(self.estado.contas[6]["saldo"], 0)

    def test_destino_inexistente_nao_deixa_o_debito_aplicado(self):
        resumo = self.coordenador.coordenar(3, 99, 40, tx_id="tx")
        self.assertEqual(resumo["resultado"], "ABORT")
        self.assertEqual(self.estado.contas[3]["saldo"], 100)
        self.assertEqual(self.estado.contas[3]["reservado"], 0)

    def test_mesma_chave_nao_transfere_duas_vezes(self):
        self.coordenador.coordenar(3, 6, 40, tx_id="tx")
        resumo = self.coordenador.coordenar(3, 6, 40, tx_id="tx")
        self.assertEqual(resumo["resultado"], "COMMIT")
        self.assertEqual(self.estado.contas[3]["saldo"], 60)

    @patch("services.coordenador.cliente_interno.post", side_effect=requests.exceptions.Timeout())
    def test_participante_que_nao_responde_conta_como_nao(self, _post):
        resumo = self.coordenador.coordenar(3, 4, 40, tx_id="tx")
        self.assertEqual(resumo["resultado"], "ABORT")
        self.assertIn("Agência não respondeu a tempo.", resumo["motivos"])
        self.assertEqual(self.estado.contas[3]["reservado"], 0)  # o ABORT local ja foi entregue
        self.assertEqual(resumo["pendentesDeConfirmacao"], [1])  # a agencia 1 recebe na reentrega

    def test_recuperar_aplica_aborto_presumido_so_ao_que_nao_foi_decidido(self):
        self.estado.coordenacoes["a"] = {"txId": "a", "estado": "PREPARANDO", "decisao": None, "participantes": []}
        self.estado.coordenacoes["b"] = {"txId": "b", "estado": "DECIDIDA", "decisao": "COMMIT", "participantes": []}
        self.coordenador.recuperar()
        self.assertEqual(self.estado.coordenacoes["a"]["decisao"], "ABORT")
        self.assertEqual(self.estado.coordenacoes["b"]["decisao"], "COMMIT")
        self.assertEqual(self.tipos_registrados(), ["2PC_ABORTO_PRESUMIDO"])

    def test_status_de_transacao_desconhecida_e_abort(self):
        self.assertEqual(self.coordenador.status_de("nunca-vista")["decisao"], "ABORT")

    def test_reentrega_completa_a_transacao_quando_o_participante_volta(self):
        with patch("services.coordenador.cliente_interno.post") as post:
            post.return_value.json.return_value = {"voto": "SIM", "vetorEnvio": [0, 1, 0]}
            # o voto chega, mas a decisao para a agencia 1 se perde na rede
            post.side_effect = [post.return_value, requests.exceptions.ConnectionError()]
            resumo = self.coordenador.coordenar(3, 4, 40, tx_id="tx")
        self.assertEqual(resumo["resultado"], "COMMIT")
        self.assertEqual(self.estado.coordenacoes["tx"]["estado"], "DECIDIDA")

        with patch("services.coordenador.cliente_interno.post") as post:
            post.return_value.json.return_value = {"ok": True, "vetorEnvio": [0, 2, 0]}
            self.coordenador.reentregar_pendentes()
        self.assertEqual(self.estado.coordenacoes["tx"]["estado"], "CONCLUIDA")


if __name__ == "__main__":
    unittest.main()
