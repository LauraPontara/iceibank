import os

# OFFSET pessoal (2 ultimos digitos da matricula/RA), necessario apenas
# se for rodar em uma maquina compartilhada do laboratorio.
OFFSET = 30

NUMERO_AGENCIAS = 3
PORTA_BASE = int(os.environ.get("PORTA_BASE", str(4000 + OFFSET)))

# Em containers, as agencias se enxergam pelo nome do servico (agencia-0, agencia-1...).
# Fora deles, 127.0.0.1 em vez de localhost: no Windows o localhost tenta IPv6 antes
# e perde cerca de 1s em cada chamada, o mesmo valor do timeout da eleicao de lider.
HOSTS = os.environ.get("AGENCIAS_HOSTS", "127.0.0.1,127.0.0.1,127.0.0.1").split(",")

# AGENCIA_URL_<id> sobrescreve a URL completa de uma agencia, se for preciso.
AGENCIAS = [
    {"id": i, "url": os.environ.get(f"AGENCIA_URL_{i}", f"http://{HOSTS[i]}:{PORTA_BASE + i}")}
    for i in range(NUMERO_AGENCIAS)
]

# Onde ficam os arquivos que precisam sobreviver a um reinicio (estado e logs).
# Em containers, aponta para o volume montado em /dados.
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data"))

# Segredo compartilhado entre as agencias para as rotas internas (Bully e 2PC).
TOKEN_INTERNO = os.environ.get("TOKEN_INTERNO", "")


def agencia_responsavel(id_conta: int) -> int:
    return id_conta % NUMERO_AGENCIAS


# Chave usada para assinar os JWT. Em producao isso viria de uma variavel de
# ambiente/segredo gerenciado - aqui fica um valor fixo de desenvolvimento.
JWT_SECRET = "iceibank-dev-secret-troque-em-producao"
JWT_ALGORITMO = "HS256"
JWT_EXPIRA_MINUTOS = 15


# Credenciais do administrador, lidas do ambiente. Sem as duas variaveis o
# login de administrador fica desabilitado.
ADMIN_USUARIO = os.environ.get("ICEIBANK_ADMIN_USUARIO")
ADMIN_SENHA = os.environ.get("ICEIBANK_ADMIN_SENHA")
