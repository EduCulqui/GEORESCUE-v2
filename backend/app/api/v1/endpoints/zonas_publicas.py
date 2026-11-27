from typing import List

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user, get_rescue_service
from app.schemas.zonas_publicas import ZonaBloqueadaPublica
from app.services.rescue_service import RescueService

router = APIRouter(prefix="/mapa-publico", tags=["Mapa público"])


@router.get("/zonas-bloqueadas/", response_model=List[ZonaBloqueadaPublica])
def listar_zonas_publicas(
    _: dict = Depends(get_current_user),
    rescue_service: RescueService = Depends(get_rescue_service),
):
    return rescue_service.zonas_activas()
