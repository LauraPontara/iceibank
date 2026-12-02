import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from services.armazenamento import EstadoDuravel
from services.participante import Participante
from services.relogio_vetorial import RelogioVetorial


def debito(valor, id_conta=3):
    return {"tipo": "DEBITO", "idConta": id_conta, "valor": valor}


def credito(valor, id_conta=6):
    return {"tipo": "CREDITO", "idConta": id_conta, "valor": valor}


class TestParticipante(unittest.TestCase):
    def setUp(self):
        self.estado = EstadoDuravel()
        self.estado.contas[3] = {"id": 3, "saldo": 100, "reservado": 0}
        self.estado.contas[6] = {"id": 6, "saldo": 0, "reservado": 0}
        self.registro = MagicMock()
        self.participante = Participante(0, RelogioVetorial(0, 3), self.registro, self.estado)

    def tipos_registrados(self):
        return [chamada.args[0] for chamada in self.registro.registrar.call_args_list]

    def test_voto_sim_reserva_sem_debitar(self):
        resposta = self.participante.preparar("tx", debito(40), coordenador=2)
        self.assertEqual(resposta["voto"], "SIM")
        self.assertEqual(self.estado.contas[3]["saldo"], 100)
        self.assertEqual(self.estado.contas[3]["reservado"], 40)

    def test_reserva_impede_gastar_o_mesmo_dinheiro_duas_vezes(self):
        self.participante.preparar("tx-1", debito(70), coordenador=2)
        resposta = self.participante.preparar("tx-2", debito(70), coordenador=2)
        self.assertEqual(resposta["voto"], "NAO")
        self.assertEqual(resposta["motivo"], "Saldo insuficiente.")

    def test_conta_inexistente_vota_nao(self):
        resposta = self.participante.preparar("tx", credito(10, id_conta=99), coordenador=2)
        self.assertEqual(resposta["voto"], "NAO")
        self.assertEqual(self.estado.participacoes["tx:CREDITO"]["estado"], "ABORTADO")

    def test_pergunta_repetida_devolve_o_mesmo_voto_sem_reservar_de_novo(self):
        self.participante.preparar("tx", debito(40), coordenador=2)
        resposta = self.participante.preparar("tx", debito(40), coordenador=2)
        self.assertEqual(resposta["voto"], "SIM")
        self.assertEqual(self.estado.contas[3]["reservado"], 40)

    def test_commit_repetido_debita_uma_vez_so(self):
        self.participante.preparar("tx", debito(40), coordenador=2)
        self.participante.decidir("tx", "COMMIT")
        self.participante.decidir("tx", "COMMIT")
        self.assertEqual(self.estado.contas[3]["saldo"], 60)
        self.assertEqual(self.estado.contas[3]["reservado"], 0)
        self.assertEqual(self.tipos_registrados().count("2PC_COMMIT_APLICADO"), 1)

    def test_abort_libera_a_reserva_sem_mudar_o_saldo(self):
        self.participante.preparar("tx", debito(40), coordenador=2)
        self.participante.decidir("tx", "ABORT")
        self.assertEqual(self.estado.contas[3]["saldo"], 100)
        self.assertEqual(self.estado.contas[3]["reservado"], 0)

    def test_mesma_agencia_participa_com_debito_e_credito(self):
        self.participante.preparar("tx", debito(30), coordenador=2)
        self.participante.preparar("tx", credito(30), coordenador=2)
        self.participante.decidir("tx", "COMMIT")
        self.assertEqual(self.estado.contas[3]["saldo"], 70)
        self.assertEqual(self.estado.contas[6]["saldo"], 30)

    def test_abort_de_transacao_desconhecida_e_aceito_e_commit_nao(self):
        self.assertTrue(self.participante.decidir("nunca-vista", "ABORT")["ok"])
        self.assertIn("erro", self.participante.decidir("nunca-vista", "COMMIT"))

    @patch("services.participante.cliente_interno.get")
    def test_em_duvida_pergunta_ao_coordenador_e_aplica_a_decisao(self, get):
        get.return_value.json.return_value = {"decisao": "ABORT"}
        self.participante.preparar("tx", debito(40), coordenador=2)
        self.participante.resolver_em_duvida()
        self.assertEqual(self.estado.contas[3]["reservado"], 0)
        self.assertIn("2PC_RESOLVIDA_POR_CONSULTA", self.tipos_registrados())

    @patch("services.participante.cliente_interno.get", side_effect=requests.exceptions.ConnectionError())
    def test_sem_coordenador_fica_bloqueado_e_avisa_uma_vez(self, _get):
        self.participante.preparar("tx", debito(40), coordenador=2)
        self.participante.resolver_em_duvida()
        self.participante.resolver_em_duvida()
        self.assertEqual(self.estado.contas[3]["reservado"], 40)
        self.assertEqual(self.tipos_registrados().count("2PC_BLOQUEADA_AGUARDANDO_COORDENADOR"), 1)


if __name__ == "__main__":
    unittest.main()
