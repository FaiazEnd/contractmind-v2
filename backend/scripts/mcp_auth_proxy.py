"""Local test proxy: forwards to the ContractMind server and adds a bearer token.
Used only to run the MCP conformance suite, which cannot send auth headers."""
import os, httpx
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route
TOKEN, UPSTREAM = os.environ["TOKEN"], os.environ.get("UPSTREAM", "http://127.0.0.1:8765")
async def proxy(request):
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")}
    headers["authorization"] = f"Bearer {TOKEN}"
    if os.environ.get("FORWARD_HOST"): headers["host"] = request.headers.get("host", "")
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.request(request.method, UPSTREAM + request.url.path, content=await request.body(), headers=headers)
    return Response(r.content, status_code=r.status_code, headers={k: v for k, v in r.headers.items() if k.lower() not in ("content-length", "content-encoding", "transfer-encoding")})
app = Starlette(routes=[Route("/{p:path}", proxy, methods=["GET", "POST", "DELETE", "OPTIONS"])])
