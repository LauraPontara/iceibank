import threading

from services.armazenamento import EstadoDuravel

_EM_ANDAMENTO = object()


class IdempotenciaRepository:
    """Guarda o resultado de operacoes ja concluidas, indexado pela chave de
    idempotencia enviada pelo cliente. Os resultados concluidos ficam no estado
    duravel, para que um reenvio depois de um reinicio da agencia nao aplique a
    operacao de novo. As chaves em andamento ficam so na memoria: se a agencia
    cair no meio, a operacao nao terminou e pode ser tentada de novo."""

    def __init__(self, estado: EstadoDuravel | None = None):
        self.estado = estado if estado is not None else EstadoDuravel()
        self._concluidas = self.estado.idempotencia
        self._em_andamento = set()
        self._lock = threading.Lock()

    def reservar(self, chave: str) -> tuple[str, dict | None]:
        """Reserva a chave de forma atomica. Devolve ("reservada", None) se esta
        chamada passou a ser a dona da chave, ("em_andamento", None) se outra
        requisicao ja a esta processando, ou ("concluida", resultado)."""
        with self._lock:
            if chave in self._concluidas:
                return "concluida", self._concluidas[chave]
            if chave in self._em_andamento:
                return "em_andamento", None
            self._em_andamento.add(chave)
            return "reservada", None

    def liberar(self, chave: str) -> None:
        with self._lock:
            self._em_andamento.discard(chave)

    def registrar(self, chave: str, resultado: dict) -> None:
        with self._lock:
            self._em_andamento.discard(chave)
            with self.estado.lock:
                self._concluidas[chave] = resultado
                self.estado.salvar()

    def registrar_se_novo(self, chave: str) -> bool:
        """Marca a chave como vista. Devolve False se ja tinha sido marcada."""
        with self._lock:
            if chave in self._concluidas or chave in self._em_andamento:
                return False
            with self.estado.lock:
                self._concluidas[chave] = {}
                self.estado.salvar()
            return True
