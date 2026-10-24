from fastapi import APIRouter

router = APIRouter()

@router.get("/api/analisis")
def get_analisis():
    return {"status": "success", "mensaje": "Analisis placeholder. Implementar logica especifica."}
