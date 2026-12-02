import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import config
from services.armazenamento import EstadoDuravel


class TestEstadoDuravel(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        patcher = patch.object(config, "DATA_DIR", self.pasta.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_estado_sobrevive_a_um_reinicio(self):
        estado = EstadoDuravel(0)
        estado.contas[3] = {"id": 3, "saldo": 100, "reservado": 30}
        estado.participacoes["tx-1:DEBITO"] = {"txId": "tx-1", "estado": "PREPARADO"}
        estado.salvar()

        reiniciado = EstadoDuravel(0)
        self.assertEqual(reiniciado.contas[3]["reservado"], 30)
        self.assertIn(3, reiniciado.contas)  # a chave volta como inteiro, nao como texto
        self.assertEqual(reiniciado.participacoes["tx-1:DEBITO"]["estado"], "PREPARADO")

    def test_nao_deixa_arquivo_temporario(self):
        estado = EstadoDuravel(1)
        estado.salvar()
        self.assertEqual(os.listdir(self.pasta.name), ["estado-agencia-1.json"])

    def test_queda_no_meio_da_escrita_preserva_o_arquivo_anterior(self):
        estado = EstadoDuravel(2)
        estado.contas[2] = {"id": 2, "saldo": 50}
        estado.salvar()

        estado.contas[2]["saldo"] = 999
        with patch("services.armazenamento.json.dump", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                estado.salvar()

        with open(os.path.join(self.pasta.name, "estado-agencia-2.json"), encoding="utf-8") as arquivo:
            self.assertEqual(json.load(arquivo)["contas"], [[2, {"id": 2, "saldo": 50}]])

    def test_sem_id_fica_so_na_memoria(self):
        estado = EstadoDuravel()
        estado.contas[0] = {"id": 0, "saldo": 1}
        estado.salvar()
        self.assertEqual(os.listdir(self.pasta.name), [])


if __name__ == "__main__":
    unittest.main()
