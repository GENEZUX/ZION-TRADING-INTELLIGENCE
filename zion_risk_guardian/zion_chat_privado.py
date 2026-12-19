"""CICI SOFIA - BEAST PRIVATE CHAT V1."""

import os
import requests
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(
    title="BEAST Private Chat",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = os.getenv("BEAST_MODEL", "llama3.2:latest")

SYSTEM_PROMPT = (
    "Eres Cici Sofia, asistente virtual de SAION "
    "Systems LLC. Respondes en espanol claro, "
    "con precision y amabilidad. No afirmes "
    "tener conciencia humana. No ejecutas "
    "operaciones financieras ni acciones "
    "externas. Reconoce la incertidumbre."
)

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)

@app.get("/health")
def health():
    try:
        response = requests.get(
            OLLAMA_URL + "/api/tags", timeout=3
        )
        return {
            "chat": "online",
            "ollama_http": response.status_code,
            "model": MODEL,
            "trading": "disabled",
        }
    except requests.RequestException:
        return {
            "chat": "online",
            "ollama_http": "unavailable",
            "trading": "disabled",
        }

@app.post("/chat")
def chat(request: ChatRequest):
    try:
        response = requests.post(
            OLLAMA_URL + "/api/chat",
            json={
                "model": MODEL,
                "stream": False,
                "messages": [
                    {
                        "role": "system",
                        "content": SYSTEM_PROMPT,
                    },
                    {
                        "role": "user",
                        "content": request.message,
                    },
                ],
            },
            timeout=60,
        )
        response.raise_for_status()
        data = response.json()
        answer = data.get("message", {}).get(
            "content", ""
        )
        return {"answer": answer or "Sin respuesta."}
    except (requests.RequestException, ValueError):
        return {
            "answer": "Ollama no esta disponible. "
                      "Verifica el servicio y modelo."
        }

@app.get("/", response_class=HTMLResponse)
def home():
    return """
<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport"
 content="width=device-width,initial-scale=1">
<title>CICI SOFIA | BEAST</title>
<style>
body {
 background:#08111f;color:#e8f4ff;
 font-family:Arial,sans-serif;
 max-width:760px;margin:40px auto;padding:20px;
}
h1 {color:#22d3ee}
textarea {
 width:100%;box-sizing:border-box;
 background:#15263a;color:white;
 border:1px solid #31516b;
 border-radius:10px;padding:12px;
}
button {
 background:#22d3ee;color:#06101c;
 border:0;border-radius:10px;
 padding:12px 22px;margin-top:12px;
 cursor:pointer;font-weight:bold;
}
pre {
 white-space:pre-wrap;overflow-wrap:anywhere;
 background:#14243a;padding:20px;
 border-radius:12px;min-height:80px;
}
small {color:#9bb3c9}
</style>
</head>
<body>
<h1>CICI SOFIA - BEAST PRIVATE CHAT</h1>
<p>Inteligencia local de SAION Systems LLC</p>
<small>Solo lectura | Sin trading real</small>
<p><textarea id="msg" rows="4"
 placeholder="Escribe tu pregunta..."></textarea></p>
<button onclick="send()">Enviar</button>
<pre id="answer">Lista para conversar.</pre>
<script>
async function send(){
 const box=document.getElementById('answer');
 box.textContent='Procesando...';
 try{
  const response=await fetch('/chat',{
   method:'POST',
   headers:{'Content-Type':'application/json'},
   body:JSON.stringify({
    message:document.getElementById('msg').value
   })
  });
  const data=await response.json();
  box.textContent=data.answer||'Sin respuesta';
 }catch(e){
  box.textContent='Error de conexion local.';
 }
}
</script>
</body>
</html>
"""

if __name__ == "__main__":
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8082,
    )
