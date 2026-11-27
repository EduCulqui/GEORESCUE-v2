from datetime import datetime
from typing import List, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.alert import AlertRecipient, AlertStateHistory, AlertaEmergencia


class ResumenRepository:
    def __init__(self, db: Session):
        self.db = db

    def listar_alertas_recientes(
        self,
        institucion: str,
        desde: datetime,
        hasta: datetime,
    ) -> List[Tuple[int, datetime, str, str]]:
        return self.db.query(
            AlertaEmergencia.id,
            AlertaEmergencia.creado_en,
            AlertaEmergencia.tipo_emergencia,
            AlertaEmergencia.estado,
        ).join(
            AlertRecipient,
            AlertRecipient.alert_id == AlertaEmergencia.id,
        ).filter(
            AlertRecipient.recipient_type == "INSTITUTION",
            AlertRecipient.recipient_username == institucion,
            AlertaEmergencia.es_simulacro.is_(False),
            AlertaEmergencia.creado_en >= desde,
            AlertaEmergencia.creado_en <= hasta,
        ).all()

    def contar_sin_confirmar(self, institucion: str) -> int:
        return self.db.query(func.count(AlertaEmergencia.id)).join(
            AlertRecipient,
            AlertRecipient.alert_id == AlertaEmergencia.id,
        ).filter(
            AlertRecipient.recipient_type == "INSTITUTION",
            AlertRecipient.recipient_username == institucion,
            AlertaEmergencia.es_simulacro.is_(False),
            AlertaEmergencia.estado == "REGISTRADA",
        ).scalar() or 0

    def primeras_recepciones(
        self,
        institucion: str,
        desde: datetime,
        hasta: datetime,
    ) -> List[Tuple[int, datetime]]:
        return self.db.query(
            AlertStateHistory.alert_id,
            func.min(AlertStateHistory.changed_at),
        ).join(
            AlertaEmergencia,
            AlertaEmergencia.id == AlertStateHistory.alert_id,
        ).join(
            AlertRecipient,
            AlertRecipient.alert_id == AlertaEmergencia.id,
        ).filter(
            AlertRecipient.recipient_type == "INSTITUTION",
            AlertRecipient.recipient_username == institucion,
            AlertaEmergencia.es_simulacro.is_(False),
            AlertaEmergencia.creado_en >= desde,
            AlertaEmergencia.creado_en <= hasta,
            AlertStateHistory.to_state == "RECIBIDA",
        ).group_by(AlertStateHistory.alert_id).all()
