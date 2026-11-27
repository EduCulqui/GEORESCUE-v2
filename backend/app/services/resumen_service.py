from datetime import datetime, time, timedelta, timezone
from typing import Dict, Optional

from sqlalchemy.orm import Session

from app.repositories.resumen_repository import ResumenRepository
from app.schemas.resumen import ResumenInstitucional


class ResumenService:
    ESTADOS = ("REGISTRADA", "RECIBIDA", "EN_ATENCION", "ATENDIDA", "RESUELTA", "CANCELADA")
    UTC_PERU_OFFSET = timedelta(hours=5)

    def __init__(self, db: Session):
        self.resumen_repo = ResumenRepository(db)

    @staticmethod
    def _utc_sin_zona(valor: Optional[datetime]) -> Optional[datetime]:
        """PostgreSQL devuelve `creado_en` con zona (timestamptz) y `changed_at` sin ella.
        Se normalizan ambas a UTC sin zona para poder compararlas y restarlas."""
        if valor is not None and valor.tzinfo is not None:
            return valor.astimezone(timezone.utc).replace(tzinfo=None)
        return valor

    def obtener_resumen(self, institucion: Optional[str]) -> ResumenInstitucional:
        ahora_utc = datetime.now(timezone.utc)
        por_estado = {estado: 0 for estado in self.ESTADOS}

        if not institucion or institucion == "individual":
            return ResumenInstitucional(
                generado_en=ahora_utc,
                alertas_hoy=0,
                alertas_7_dias=0,
                por_tipo={},
                por_estado=por_estado,
                sin_confirmar=0,
                tiempo_promedio_recepcion_s=None,
            )

        ahora_utc_sin_zona = ahora_utc.replace(tzinfo=None)
        ahora_peru = ahora_utc_sin_zona - self.UTC_PERU_OFFSET
        inicio_hoy_utc = datetime.combine(ahora_peru.date(), time.min) + self.UTC_PERU_OFFSET
        inicio_7_dias_utc = ahora_utc_sin_zona - timedelta(days=7)

        desde_utc = ahora_utc - timedelta(days=7)
        alertas = self.resumen_repo.listar_alertas_recientes(
            institucion=institucion,
            desde=desde_utc,
            hasta=ahora_utc,
        )
        por_tipo: Dict[str, int] = {}
        alertas_hoy = 0
        for _, creado_en, tipo_emergencia, estado in alertas:
            creado_en = self._utc_sin_zona(creado_en)
            por_tipo[tipo_emergencia] = por_tipo.get(tipo_emergencia, 0) + 1
            # El estado es único y compartido por todas las instituciones cubiertas; "recibida" refleja la primera que confirmó.
            if estado in por_estado:
                por_estado[estado] += 1
            if creado_en >= inicio_hoy_utc:
                alertas_hoy += 1

        primeras_recepciones = self.resumen_repo.primeras_recepciones(
            institucion=institucion,
            desde=desde_utc,
            hasta=ahora_utc,
        )
        tiempos_recepcion = []
        creadas_por_id = {alerta_id: self._utc_sin_zona(creado_en) for alerta_id, creado_en, _, _ in alertas}
        for alerta_id, recibida_en in primeras_recepciones:
            creado_en = creadas_por_id.get(alerta_id)
            if creado_en is not None:
                tiempos_recepcion.append((self._utc_sin_zona(recibida_en) - creado_en).total_seconds())

        return ResumenInstitucional(
            generado_en=ahora_utc,
            alertas_hoy=alertas_hoy,
            alertas_7_dias=len(alertas),
            por_tipo=dict(sorted(por_tipo.items())),
            por_estado=por_estado,
            sin_confirmar=self.resumen_repo.contar_sin_confirmar(institucion),
            tiempo_promedio_recepcion_s=(
                sum(tiempos_recepcion) / len(tiempos_recepcion)
                if tiempos_recepcion
                else None
            ),
        )
