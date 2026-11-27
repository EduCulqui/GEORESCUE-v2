import unittest
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from main import app
from app.core.security import create_access_token
from app.db.base import Base
from app.infrastructure.database.session import get_db
from app.models.subscription import InstitutionAccount, InstitutionApplication
from app.models.user import Usuario
from app.services.resumen_service import ResumenService

API = "/api/v1"
TABLAS_SIN_SQLITE = {"alertas_emergencia", "eventos_seguridad"}


class TestResumenInstitucional(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(
            self.engine,
            tables=[tabla for nombre, tabla in Base.metadata.tables.items() if nombre not in TABLAS_SIN_SQLITE],
        )
        self.Session = sessionmaker(bind=self.engine, autoflush=False)
        self.db = self.Session()
        self.db.execute(text("""
            CREATE TABLE alertas_emergencia (
                id INTEGER PRIMARY KEY,
                tipo_emergencia VARCHAR(150) NOT NULL,
                estado VARCHAR(40) NOT NULL,
                es_simulacro BOOLEAN NOT NULL,
                creado_en DATETIME NOT NULL
            )
        """))
        self.db.commit()
        self._crear_usuario("ciudadano_resumen", "ciudadano", "individual")
        self._crear_usuario("operador_a", "operador", "Institucion A")
        self._crear_usuario("operador_b", "operador", "Institucion B")
        self.db.commit()

        def _get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = _get_db
        self.client = TestClient(app)
        self.tokens = {
            nombre: create_access_token({"sub": nombre})
            for nombre in ("ciudadano_resumen", "operador_a", "operador_b")
        }

    def tearDown(self):
        app.dependency_overrides.pop(get_db, None)
        self.db.close()
        self.engine.dispose()

    def _crear_usuario(self, nombre, rol, institucion):
        self.db.add(Usuario(
            usuario=nombre,
            password="hash-no-usado",
            rol=rol,
            institucion=institucion,
            codigo_enlace=f"GEO-{uuid4().hex[:12]}",
        ))
        if rol != "ciudadano":
            self.db.add(InstitutionAccount(institution_name=institucion, is_active=True))
            self.db.add(InstitutionApplication(
                institution_name=institucion,
                ruc=f"{uuid4().int % 10**11:011d}",
                institution_type="Respuesta",
                region="Cajamarca",
                official_email=f"{nombre}@example.gob.pe",
                contact_name="Contacto",
                contact_phone="999999999",
                evidence_url="https://example.gob.pe",
                applicant_username=nombre,
                status="approved",
            ))

    def _headers(self, nombre):
        return {"Authorization": f"Bearer {self.tokens[nombre]}"}

    def _agregar_alerta(
        self,
        alerta_id,
        instituciones,
        tipo,
        estado,
        creado_en,
        simulacro=False,
        recepciones=None,
    ):
        self.db.execute(text("""
            INSERT INTO alertas_emergencia (id, tipo_emergencia, estado, es_simulacro, creado_en)
            VALUES (:id, :tipo, :estado, :simulacro, :creado_en)
        """), {
            "id": alerta_id,
            "tipo": tipo,
            "estado": estado,
            "simulacro": simulacro,
            "creado_en": creado_en.isoformat(sep=" "),
        })
        for institucion in instituciones:
            self.db.execute(text("""
                INSERT INTO alert_recipients (alert_id, recipient_type, recipient_username, available_at)
                VALUES (:alert_id, 'INSTITUTION', :institucion, :available_at)
            """), {
                "alert_id": alerta_id,
                "institucion": institucion,
                "available_at": creado_en.isoformat(sep=" "),
            })
        for recibida_en in recepciones or []:
            self.db.execute(text("""
                INSERT INTO alert_state_history (alert_id, actor, from_state, to_state, changed_at)
                VALUES (:alert_id, 'operador', 'REGISTRADA', 'RECIBIDA', :changed_at)
            """), {
                "alert_id": alerta_id,
                "changed_at": recibida_en.isoformat(sep=" "),
            })
        self.db.commit()

    def test_sin_token_y_rol_ciudadano_son_rechazados(self):
        sin_token = self.client.get(f"{API}/resumen/")
        ciudadano = self.client.get(
            f"{API}/resumen/",
            headers=self._headers("ciudadano_resumen"),
        )
        self.assertEqual(sin_token.status_code, 401)
        self.assertEqual(ciudadano.status_code, 403)

    def test_resumen_vacio_devuelve_ceros_y_promedio_nulo(self):
        response = self.client.get(f"{API}/resumen/", headers=self._headers("operador_a"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["alertas_hoy"], 0)
        self.assertEqual(response.json()["alertas_7_dias"], 0)
        self.assertEqual(response.json()["por_tipo"], {})
        self.assertEqual(response.json()["sin_confirmar"], 0)
        self.assertIsNone(response.json()["tiempo_promedio_recepcion_s"])
        self.assertEqual(
            response.json()["por_estado"],
            {
                "REGISTRADA": 0,
                "RECIBIDA": 0,
                "EN_ATENCION": 0,
                "ATENDIDA": 0,
                "RESUELTA": 0,
                "CANCELADA": 0,
            },
        )

    def test_aislamiento_por_institucion_y_simulacros_excluidos(self):
        ahora = datetime.utcnow()
        self._agregar_alerta(
            1, ["Institucion A"], "INCENDIO", "RECIBIDA", ahora - timedelta(hours=1),
            recepciones=[ahora - timedelta(hours=1) + timedelta(seconds=120)],
        )
        self._agregar_alerta(
            2, ["Institucion B"], "MEDICA", "REGISTRADA", ahora - timedelta(hours=2),
        )
        self._agregar_alerta(
            3, ["Institucion A", "Institucion B"], "SIMULACRO", "RECIBIDA",
            ahora - timedelta(minutes=30), simulacro=True,
        )

        resumen_a = self.client.get(f"{API}/resumen/", headers=self._headers("operador_a")).json()
        resumen_b = self.client.get(f"{API}/resumen/", headers=self._headers("operador_b")).json()

        self.assertEqual(resumen_a["alertas_7_dias"], 1)
        self.assertEqual(resumen_a["por_tipo"], {"INCENDIO": 1})
        self.assertEqual(resumen_a["por_estado"]["RECIBIDA"], 1)
        self.assertEqual(resumen_a["por_estado"]["REGISTRADA"], 0)
        self.assertEqual(resumen_a["por_estado"]["EN_ATENCION"], 0)
        self.assertEqual(resumen_a["por_estado"]["ATENDIDA"], 0)
        self.assertEqual(resumen_a["por_estado"]["RESUELTA"], 0)
        self.assertEqual(resumen_a["por_estado"]["CANCELADA"], 0)
        self.assertEqual(resumen_a["sin_confirmar"], 0)
        self.assertEqual(resumen_a["tiempo_promedio_recepcion_s"], 120.0)
        self.assertEqual(resumen_b["alertas_7_dias"], 1)
        self.assertEqual(resumen_b["por_tipo"], {"MEDICA": 1})
        self.assertEqual(resumen_b["por_estado"]["REGISTRADA"], 1)
        self.assertEqual(resumen_b["sin_confirmar"], 1)
        self.assertIsNone(resumen_b["tiempo_promedio_recepcion_s"])

    def test_promedio_usa_primera_transicion_recibida_en_alertas_recientes(self):
        ahora = datetime.utcnow()
        creada_a = ahora - timedelta(minutes=8)
        creada_b = ahora - timedelta(minutes=6)
        self._agregar_alerta(
            1, ["Institucion A"], "INCENDIO", "RECIBIDA", creada_a,
            recepciones=[
                creada_a + timedelta(seconds=60),
                creada_a + timedelta(seconds=600),
            ],
        )
        self._agregar_alerta(
            2, ["Institucion A"], "INUNDACION", "RECIBIDA", creada_b,
            recepciones=[creada_b + timedelta(seconds=120)],
        )

        response = self.client.get(f"{API}/resumen/", headers=self._headers("operador_a"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["tiempo_promedio_recepcion_s"], 90.0)
        self.assertEqual(response.json()["alertas_hoy"], 2)

    def test_institucion_individual_recibe_resumen_vacio(self):
        resumen = ResumenService(self.db).obtener_resumen("individual")
        self.assertEqual(resumen.alertas_hoy, 0)
        self.assertEqual(resumen.alertas_7_dias, 0)
        self.assertEqual(resumen.sin_confirmar, 0)
        self.assertIsNone(resumen.tiempo_promedio_recepcion_s)

