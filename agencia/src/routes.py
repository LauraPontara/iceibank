from fastapi import APIRouter

from controllers import (
    admin_controller,
    auth_controller,
    bully_controller,
    contas_controller,
    protocolo_controller,
    transferencias_controller,
)

router = APIRouter()
router.include_router(auth_controller.router)
router.include_router(admin_controller.router)
router.include_router(contas_controller.router)
router.include_router(transferencias_controller.router)
router.include_router(bully_controller.router)
router.include_router(protocolo_controller.router)
