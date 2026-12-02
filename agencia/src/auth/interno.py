import hmac

from fastapi import Header, HTTPException

import config


def exigir_token_interno(x_token_interno: str | None = Header(default=None)) -> None:
    """Protege as rotas que so outras agencias deveriam chamar (Bully e 2PC).
    As agencias compartilham um segredo, enviado no cabecalho x-token-interno."""
    if not config.TOKEN_INTERNO or x_token_interno is None:
        raise HTTPException(status_code=401, detail="Token interno ausente ou inválido.")
    # compare_digest leva o mesmo tempo acerte ou erre, para nao vazar o segredo aos poucos
    if not hmac.compare_digest(x_token_interno.encode(), config.TOKEN_INTERNO.encode()):
        raise HTTPException(status_code=401, detail="Token interno ausente ou inválido.")
