"""Tests para la API unificada (main.py + routers)."""
import sys
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.api.main import app

client = TestClient(app)


def test_status_200():
    r = client.get("/api/status")
    assert r.status_code == 200
    data = r.json()
    assert "sistema" in data
    assert data["base_de_datos"] == "conectada"


def test_metricas_200():
    r = client.get("/api/metricas")
    assert r.status_code == 200
    data = r.json()
    assert "total_velas" in data
    assert data["total_velas"] >= 0
    assert "total_runs" in data


def test_cartera_200_o_404():
    r = client.get("/api/cartera")
    assert r.status_code in (200, 404)


def test_analisis_200():
    r = client.get("/api/analisis")
    assert r.status_code == 200

    data = r.json()
    assert data["status"] in ("success", "stale")
    assert data["fuente"]
    assert data["event_time_utc"]
    assert data["edad_datos_segundos"] >= 0
    assert data["precio"] > 0

    if data["status"] == "stale":
        assert data["datos_frescos"] is False
        assert data["senal"] == "NO_DISPONIBLE"


def test_mercado_200():
    r = client.get("/api/mercado")
    assert r.status_code == 200
    assert r.json()["status"] == "success"


def test_riesgo_200():
    r = client.get("/api/riesgo")
    assert r.status_code == 200
    data = r.json()
    assert "metricas" in data
    assert "correlaciones" in data


def test_voltex_200():
    r = client.get("/api/voltex/BTC-USD")
    assert r.status_code == 200
