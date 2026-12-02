import json
import os
import threading

import config


class EstadoDuravel:
    """Tudo que precisa sobreviver a uma queda (contas, reservas, o estado das
    transacoes distribuidas e as chaves de idempotencia) vive em UM unico arquivo
    por agencia. Assim, uma mudanca de saldo e a mudanca do estado da transacao sao
    gravadas juntas, ou nenhuma das duas e.

    A gravacao e atomica: escreve num arquivo temporario, forca a gravacao em disco
    (fsync) e so entao troca o nome para o definitivo (os.replace e atomico). Se a
    agencia cair no meio, o arquivo antigo continua inteiro.

    Sem id_agencia o estado fica so na memoria (usado nos testes)."""

    def __init__(self, id_agencia: int | None = None):
        # RLock: quem ja segura o lock (ex.: o participante do 2PC) pode chamar
        # metodos que tambem o pegam, como salvar().
        self.lock = threading.RLock()
        self.contas: dict[int, dict] = {}
        self.coordenacoes: dict[str, dict] = {}
        self.participacoes: dict[str, dict] = {}
        self.idempotencia: dict[str, dict] = {}
        # Outbox: eventos de decisao ainda nao publicados na nuvem, por txId
        self.outbox: dict[str, dict] = {}
        self.caminho = None
        if id_agencia is not None:
            os.makedirs(config.DATA_DIR, exist_ok=True)
            self.caminho = os.path.join(config.DATA_DIR, f"estado-agencia-{id_agencia}.json")
            self.carregar()

    def carregar(self) -> None:
        if not os.path.exists(self.caminho):
            return
        with open(self.caminho, encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        # JSON so tem chaves de texto: as contas sao gravadas como pares [id, conta]
        self.contas = {int(id_conta): conta for id_conta, conta in dados.get("contas", [])}
        self.coordenacoes = dados.get("coordenacoes", {})
        self.participacoes = dados.get("participacoes", {})
        self.idempotencia = dados.get("idempotencia", {})
        self.outbox = dados.get("outbox", {})

    def salvar(self) -> None:
        if self.caminho is None:
            return
        with self.lock:
            dados = {
                "contas": [[id_conta, conta] for id_conta, conta in self.contas.items()],
                "coordenacoes": self.coordenacoes,
                "participacoes": self.participacoes,
                "idempotencia": self.idempotencia,
                "outbox": self.outbox,
            }
            temporario = self.caminho + ".tmp"
            with open(temporario, "w", encoding="utf-8") as arquivo:
                json.dump(dados, arquivo, ensure_ascii=False)
                arquivo.flush()
                os.fsync(arquivo.fileno())
            os.replace(temporario, self.caminho)
            self._sincronizar_pasta()

    def _sincronizar_pasta(self) -> None:
        # No Linux (containers), o rename so fica duravel depois do fsync da pasta.
        # No Windows nao da para abrir uma pasta assim, e o passo e ignorado.
        try:
            fd = os.open(os.path.dirname(self.caminho), os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)
