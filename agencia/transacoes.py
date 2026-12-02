"""Mostra, para cada agencia, as transacoes 2PC que ela conhece e em que estado
estao, mais o saldo e a reserva de cada conta. No fim, confere o invariante da
Parte D: a soma dos saldos de todas as contas.

Uso (PowerShell, com as agencias no ar):
    python transacoes.py

O token interno vem da variavel TOKEN_INTERNO ou, se ela nao existir, do arquivo
.env da raiz do projeto (o mesmo que o docker compose le)."""

import os
import sys

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

import config  # noqa: E402

# Windows: o console padrao nao e UTF-8 e corromperia os acentos
sys.stdout.reconfigure(encoding="utf-8")


def ler_token_interno() -> str:
    if os.environ.get("TOKEN_INTERNO"):
        return os.environ["TOKEN_INTERNO"]
    caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as arquivo:
            for linha in arquivo:
                if linha.startswith("TOKEN_INTERNO="):
                    return linha.strip().split("=", 1)[1]
    return ""


def formatar(valor: float) -> str:
    return f"{valor:.2f}"


def main() -> None:
    token = ler_token_interno()
    soma_saldos = 0.0
    soma_reservas = 0.0
    alguma_fora = False

    for agencia in config.AGENCIAS:
        print(f"\n=== Agência {agencia['id']} ({agencia['url']}) ===")
        try:
            resposta = requests.get(f"{agencia['url']}/2pc/transacoes", headers={"x-token-interno": token}, timeout=2)
        except requests.exceptions.RequestException:
            print("  fora do ar")
            alguma_fora = True
            continue
        if not resposta.ok:
            print(f"  resposta {resposta.status_code} (token interno correto?)")
            alguma_fora = True
            continue

        dados = resposta.json()
        for c in dados["coordenacoes"]:
            print(f"  [coordenador]  {c['txId'][:8]}  estado={c['estado']:<10} decisao={c['decisao']}")
        for p in dados["participacoes"]:
            op = p["operacao"]
            print(
                f"  [participante] {p['txId'][:8]}  {op['tipo']:<7} conta {op['idConta']} "
                f"valor {formatar(op['valor'])}  estado={p['estado']}"
            )
        if dados.get("outbox"):
            print(f"  [outbox]       {len(dados['outbox'])} evento(s) aguardando a nuvem: {', '.join(t[:8] for t in dados['outbox'])}")
        if not dados["coordenacoes"] and not dados["participacoes"]:
            print("  (nenhuma transação)")
        for conta in dados["contas"]:
            print(f"  [conta]        {conta['id']}  saldo {formatar(conta['saldo'])}  reservado {formatar(conta['reservado'])}")
            soma_saldos += conta["saldo"]
            soma_reservas += conta["reservado"]

    print("\n=== Invariante ===")
    aviso = " (parcial: alguma agência não respondeu)" if alguma_fora else ""
    print(f"  soma dos saldos: {formatar(soma_saldos)}{aviso}")
    print(f"  total reservado: {formatar(soma_reservas)}")


if __name__ == "__main__":
    main()
