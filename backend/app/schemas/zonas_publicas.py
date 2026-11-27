from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ZonaBloqueadaPublica(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    latitud: float
    longitud: float
    radio_m: float
    motivo: str
    expira_en: datetime
