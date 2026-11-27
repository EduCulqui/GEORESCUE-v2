from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.db.base import Base
from app.infrastructure.database.session import get_db
from app.models.rescue import ZonaBloqueada
from main import app


@pytest.fixture
def client_y_db():
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides.clear()
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine, tables=[ZonaBloqueada.__table__])
    SessionLocal = sessionmaker(bind=engine, autoflush=False)

    def _get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _get_db
    db = SessionLocal()
    try:
        yield TestClient(app), db
    finally:
        db.close()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        engine.dispose()


def test_mapa_publico_requiere_sesion(client_y_db):
    client, _ = client_y_db
    response = client.get("/api/v1/mapa-publico/zonas-bloqueadas/")
    assert response.status_code == 401


def test_ciudadano_recibe_solo_zonas_vigentes_y_campos_publicos(client_y_db):
    client, db = client_y_db
    ahora = datetime.utcnow()
    db.add_all([
        ZonaBloqueada(
            latitud=-7.16,
            longitud=-78.5,
            radio_m=120,
            motivo="INUNDACION",
            nota="No divulgar esta nota",
            creada_por="operador-privado",
            institucion="Institucion reservada",
            creado_en=ahora,
            expira_en=ahora + timedelta(hours=2),
            activa=True,
            levantada_por=None,
        ),
        ZonaBloqueada(
            latitud=-7.17,
            longitud=-78.51,
            radio_m=150,
            motivo="DERRUMBE",
            creada_por="operador",
            creado_en=ahora,
            expira_en=ahora + timedelta(hours=2),
            activa=False,
            levantada_por="supervisor",
        ),
        ZonaBloqueada(
            latitud=-7.18,
            longitud=-78.52,
            radio_m=180,
            motivo="CIERRE_VIAL",
            creada_por="operador",
            creado_en=ahora - timedelta(days=1),
            expira_en=ahora - timedelta(seconds=1),
            activa=True,
        ),
    ])
    db.commit()
    app.dependency_overrides[get_current_user] = lambda: {
        "sub": "ciudadano-prueba",
        "rol": "ciudadano",
        "institucion": "individual",
    }

    response = client.get("/api/v1/mapa-publico/zonas-bloqueadas/")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["motivo"] == "INUNDACION"
    assert set(body[0]) == {"id", "latitud", "longitud", "radio_m", "motivo", "expira_en"}
    assert body[0]["latitud"] == -7.16
