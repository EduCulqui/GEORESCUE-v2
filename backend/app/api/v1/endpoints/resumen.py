from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.infrastructure.database.session import get_db
from app.schemas.resumen import ResumenInstitucional
from app.services.resumen_service import ResumenService

router = APIRouter(prefix="/resumen", tags=["Resumen institucional"])


@router.get("/", response_model=ResumenInstitucional)
def obtener_resumen(
    user: dict = Depends(require_permission("map:view")),
    db: Session = Depends(get_db),
):
    return ResumenService(db).obtener_resumen(user.get("institucion"))
