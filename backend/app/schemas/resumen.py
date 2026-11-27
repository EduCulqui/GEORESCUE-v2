from datetime import datetime
from typing import Dict, Optional

from pydantic import BaseModel


class ResumenInstitucional(BaseModel):
    generado_en: datetime
    alertas_hoy: int
    alertas_7_dias: int
    por_tipo: Dict[str, int]
    por_estado: Dict[str, int]
    sin_confirmar: int
    tiempo_promedio_recepcion_s: Optional[float]
