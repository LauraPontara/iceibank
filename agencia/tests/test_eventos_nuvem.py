import json
import os
import sys
import unittest
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from services.eventos_nuvem import EventosNuvem, montar_evento
from services.relogio_vetorial import RelogioVetorial

COORD = {
    "txId": "t1",
    "decisao": "COMMIT",
    "participantes": [
        {"agencia": 0, "operacao": {"tipo": "DEBITO", "idConta": 3, "valor": 50.0}},
        {"agencia": 1, "operacao": {"tipo": "CREDITO", "idConta": 4, "valor": 50.0}},
    ],
}


class TestEventosNuvem(unittest.TestCase):
    def setUp(self):
        self.registro = MagicMock()
        self.cliente = MagicMock()
        self.eventos = EventosNuvem(2, RelogioVetorial(2, 3), self.registro, topico="arn:topico", cliente=self.cliente)

    def eventos_registrados(self):
        return [chamada.args[0] for chamada in self.registro.registrar.call_args_list]

    def test_evento_tem_origem_destino_e_resultado(self):
        evento = montar_evento(COORD, 2)
        self.assertEqual((evento["idOrigem"], evento["idDestino"], evento["valor"]), (3, 4, 50.0))
        self.assertEqual((evento["resultado"], evento["coordenador"]), ("COMMIT", 2))

    def test_publica_no_topico_e_registra(self):
        self.assertTrue(self.eventos.publicar(montar_evento(COORD, 2)))
        argumentos = self.cliente.publish.call_args.kwargs
        self.assertEqual(argumentos["TopicArn"], "arn:topico")
        self.assertEqual(json.loads(argumentos["Message"])["txId"], "t1")
        self.assertEqual(self.eventos_registrados(), ["NUVEM_EVENTO_PUBLICADO"])

    def test_nuvem_fora_do_ar_nao_lanca_excecao(self):
        self.cliente.publish.side_effect = ConnectionError("sem rede")
        self.assertFalse(self.eventos.publicar(montar_evento(COORD, 2)))
        self.assertEqual(self.eventos_registrados(), ["NUVEM_PUBLICACAO_FALHOU"])

    def test_sem_topico_nao_publica(self):
        eventos = EventosNuvem(2, RelogioVetorial(2, 3), self.registro, topico="", cliente=self.cliente)
        eventos.publicar_decisao(COORD)
        self.cliente.publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
