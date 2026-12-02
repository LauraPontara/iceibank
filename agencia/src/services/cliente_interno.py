"""Cliente HTTP para falar com as OUTRAS agencias nas rotas internas (Bully e 2PC).
Tem a mesma interface do requests (post, get e exceptions), mas ja anexa o token
compartilhado em todas as requisicoes."""

import requests

import config

exceptions = requests.exceptions


def _com_token(kwargs: dict) -> dict:
    cabecalhos = dict(kwargs.pop("headers", None) or {})
    cabecalhos["x-token-interno"] = config.TOKEN_INTERNO
    kwargs["headers"] = cabecalhos
    return kwargs


def post(url: str, **kwargs) -> requests.Response:
    return requests.post(url, **_com_token(kwargs))


def get(url: str, **kwargs) -> requests.Response:
    return requests.get(url, **_com_token(kwargs))
