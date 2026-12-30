"""Gateway do homelab para o backend GPU (Bazzite).

Endpoints:
  GET  /api/status       -> status do backend GPU (ou gpu_online=false)
  POST /api/wol          -> envia Wake-on-LAN para o Bazzite
  *    /api/<resto>      -> faz proxy para o backend GPU (Bazzite)

Variaveis de ambiente:
  GPU_BACKEND_URL  ex.: http://192.168.1.50:8000
  WOL_MAC          MAC da placa de rede do Bazzite (AA:BB:CC:DD:EE:FF)
  WOL_BROADCAST    broadcast da rede (ex.: 192.168.1.255)
  WOL_PORT         porta WoL (padrao 9)
"""

import os
import socket

import httpx
from fastapi import FastAPI, HTTPException, Request, Response

GPU = os.environ.get("GPU_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
WOL_MAC = os.environ.get("WOL_MAC", "").strip()
WOL_BROADCAST = os.environ.get("WOL_BROADCAST", "255.255.255.255").strip()
WOL_PORT = int(os.environ.get("WOL_PORT", "9"))

OFFLINE_STATUS = {
    "ok": False,
    "gpu_online": False,
    "ai": {"torch": None, "cuda": False, "transformers": None},
    "colmap": False,
    "dense": False,
    "videoMode": None,
    "gpu": False,
    "boardMode": None,
    "layoutPath": None,
    "samModel": None,
    "depthModel": None,
}

app = FastAPI(title="Scan3D gateway")


async def _remote_status():
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(2.0, connect=1.5)) as c:
            r = await c.get(f"{GPU}/api/status")
            if r.status_code == 200:
                data = r.json()
                data["gpu_online"] = True
                return data
    except Exception:
        pass
    return None


@app.get("/api/status")
async def status():
    data = await _remote_status()
    if data is not None:
        return data
    return dict(OFFLINE_STATUS)


@app.post("/api/wol")
async def wol():
    if not WOL_MAC:
        raise HTTPException(status_code=400, detail="WOL_MAC nao configurado no gateway.")
    try:
        mac = bytes.fromhex(WOL_MAC.replace(":", "").replace("-", ""))
        if len(mac) != 6:
            raise ValueError
    except Exception:
        raise HTTPException(status_code=400, detail="WOL_MAC invalido.")
    pkt = b"\xff" * 6 + mac * 16
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        for dst in {WOL_BROADCAST, "255.255.255.255"}:
            for port in {WOL_PORT, 9, 7}:
                try:
                    s.sendto(pkt, (dst, port))
                except OSError:
                    pass
    finally:
        s.close()
    return {"sent": True, "mac": WOL_MAC}


@app.api_route("/api/{path:path}", methods=["GET", "POST"])
async def proxy(path: str, request: Request):
    url = f"{GPU}/api/{path}"
    headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in ("host", "content-length", "connection")
    }
    body = await request.body()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=3.0)) as c:
            r = await c.request(
                request.method, url, content=body, headers=headers,
                params=dict(request.query_params),
            )
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Backend GPU (Bazzite) offline. Use o Wake-on-LAN para ligar.",
        )
    out_headers = {}
    for h in ("content-type", "content-disposition"):
        if h in r.headers:
            out_headers[h] = r.headers[h]
    return Response(content=r.content, status_code=r.status_code, headers=out_headers)
