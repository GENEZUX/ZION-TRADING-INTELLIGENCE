from fastapi import APIRouter
from fastapi.responses import FileResponse, JSONResponse
import csv
from pathlib import Path

router = APIRouter()
REPO_ROOT = Path(__file__).resolve().parents[3]
CSV_PATH = REPO_ROOT / "ZProMax_cartera.csv"

@router.get("/api/cartera")
def get_cartera():
    if not CSV_PATH.exists():
        return JSONResponse(status_code=404, content={"error": "Archivo de cartera no encontrado."})
    cartera = []
    with open(CSV_PATH, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            cartera.append({"symbol": row["symbol"], "quantity": float(row["quantity"]), "avg_price": float(row["avg_price"])})
    return cartera

@router.get("/api/cartera/csv")
def get_cartera_csv():
    if not CSV_PATH.exists():
        return JSONResponse(status_code=404, content={"error": "Archivo CSV no encontrado."})
    return FileResponse(CSV_PATH, media_type="text/csv", filename="ZProMax_cartera.csv")
