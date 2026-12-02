import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from services.armazenamento import EstadoDuravel
from services.coordenador import Coordenador
from services.outbox import Outbox
from services.participante import Participante
from services.relogio_vetorial import RelogioVetorial


def cair_apos_decidir(ponto):
    if ponto == "coordenador-apos-decidir":
        raise SystemExit(1)


class TestOutbox(unittest.TestCase):
    def setUp(self):
        self.estado = EstadoDuravel()
        self.estado.contas[3] = {"id": 3, "saldo": 100, "reservado": 0}
        self.estado.contas[6] = {"id": 6, "saldo": 0, "reservado": 0}
        registro = MagicMock()
        relogio = RelogioVetorial(0, 3)
        self.nuvem = MagicMock(ativo=True)
        self.nuvem.publicar.return_value = True
        self.outbox = Outbox(0, relogio, registro, self.estado, self.nuvem)
        # publicar_agora vira sincrono: o teste controla quando a publicacao acontece
        self.outbox.publicar_agora = MagicMock()
        participante = Participante(0, relogio, registro, self.estado)
        self.coordenador = Coordenador(0, relogio, registro, self.estado, participante, outbox=self.outbox)

    def test_decisao_e_evento_sao_gravados_no_mesmo_salvar(self):
        gravacoes = []
        self.estado.salvar = lambda: gravacoes.append(
            (self.estado.coordenacoes["tx"]["decisao"], "tx" in self.estado.outbox)
        )
        self.coordenador.coordenar(3, 6, 40, tx_id="tx")
        # A primeira gravacao com a decisao ja leva o evento junto
        primeira_com_decisao = next(g for g in gravacoes if g[0] is not None)
        self.assertEqual(primeira_com_decisao, ("COMMIT", True))

    def test_evento_publicado_sai_do_outbox(self):
        self.coordenador.coordenar(3, 6, 40, tx_id="tx")
        self.outbox.publicar_pendentes()
        self.assertEqual(self.nuvem.publicar.call_args.args[0]["resultado"], "COMMIT")
        self.assertEqual(self.estado.outbox, {})

    def test_nuvem_fora_do_ar_mantem_o_evento_para_a_proxima_rodada(self):
        self.coordenador.coordenar(3, 6, 500, tx_id="tx")
        self.nuvem.publicar.return_value = False
        self.outbox.publicar_pendentes()
        self.assertEqual(self.estado.outbox["tx"]["resultado"], "ABORT")
        self.nuvem.publicar.return_value = True
        self.outbox.publicar_pendentes()
        self.assertEqual(self.estado.outbox, {})

    @patch("services.coordenador.falhar", side_effect=cair_apos_decidir)
    def test_queda_entre_decidir_e_publicar_nao_perde_o_evento(self, _falhar):
        # Simula a queda logo apos gravar a decisao: nada e publicado nesta execucao
        with self.assertRaises(SystemExit):
            self.coordenador.coordenar(3, 6, 40, tx_id="tx")
        self.nuvem.publicar.assert_not_called()
        # O evento ficou no estado duravel e sai na proxima rodada (apos o reinicio)
        self.outbox.publicar_pendentes()
        self.assertEqual(self.nuvem.publicar.call_args.args[0]["txId"], "tx")

    def test_aborto_presumido_tambem_gera_evento(self):
        self.estado.coordenacoes["tx"] = {
            "txId": "tx", "estado": "PREPARANDO", "decisao": None,
            "participantes": [
                {"agencia": 0, "operacao": {"tipo": "DEBITO", "idConta": 3, "valor": 10}, "voto": None, "motivo": None, "confirmou": False},
                {"agencia": 0, "operacao": {"tipo": "CREDITO", "idConta": 6, "valor": 10}, "voto": None, "motivo": None, "confirmou": False},
            ],
        }
        self.coordenador.recuperar()
        self.assertEqual(self.estado.outbox["tx"]["resultado"], "ABORT")

    def test_sem_nuvem_configurada_nao_acumula_eventos(self):
        self.nuvem.ativo = False
        self.coordenador.coordenar(3, 6, 40, tx_id="tx")
        self.assertEqual(self.estado.outbox, {})


if __name__ == "__main__":
    unittest.main()
