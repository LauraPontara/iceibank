from services.armazenamento import EstadoDuravel


class SaldoInsuficiente(Exception):
    pass


def saldo_disponivel(conta: dict) -> float:
    """Saldo que realmente pode ser gasto agora: o saldo menos o que esta reservado
    por transacoes distribuidas (2PC) que ainda nao terminaram."""
    return conta["saldo"] - conta.get("reservado", 0)


class ContaRepository:
    """Contas da agencia. Toda leitura e escrita de contas passa por aqui, e toda
    mudanca e gravada no estado duravel antes de devolver, para sobreviver a uma
    queda. Sem estado informado, as contas ficam so na memoria (usado nos testes)."""

    def __init__(self, estado: EstadoDuravel | None = None):
        self.estado = estado if estado is not None else EstadoDuravel()
        self._contas = self.estado.contas
        self._lock = self.estado.lock

    def existe(self, id_conta: int) -> bool:
        return id_conta in self._contas

    def obter(self, id_conta: int) -> dict | None:
        with self._lock:
            conta = self._contas.get(id_conta)
            return dict(conta) if conta is not None else None

    def listar(self) -> list[dict]:
        with self._lock:
            return [dict(c) for c in sorted(self._contas.values(), key=lambda c: c["id"])]

    def contar(self) -> int:
        return len(self._contas)

    def criar(self, id_conta: int, nome_aluno: str, senha_hash: str, saldo: float) -> dict:
        with self._lock:
            self._contas[id_conta] = {
                "id": id_conta,
                "nomeAluno": nome_aluno,
                "senhaHash": senha_hash,
                "saldo": saldo,
                "reservado": 0,
            }
            self.estado.salvar()
            return dict(self._contas[id_conta])

    def creditar(self, id_conta: int, valor: float) -> dict:
        with self._lock:
            conta = self._contas[id_conta]
            conta["saldo"] += valor
            self.estado.salvar()
            return dict(conta)

    def debitar(self, id_conta: int, valor: float) -> dict:
        with self._lock:
            conta = self._contas[id_conta]
            # O dinheiro reservado por um 2PC em andamento nao pode ser sacado
            if saldo_disponivel(conta) < valor:
                raise SaldoInsuficiente()
            conta["saldo"] -= valor
            self.estado.salvar()
            return dict(conta)
