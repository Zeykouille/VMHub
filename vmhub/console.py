"""Console des VM : relais du flux VNC (protocole RFB) jusqu'au navigateur, qui l'affiche avec noVNC.

    navigateur (noVNC) ⇄ WebSocket ⇄ Server ⇄ WebSocket en TLS mutuel (WireGuard) ⇄ Agent ⇄ TCP 127.0.0.1 ⇄ VNC

Le VNC de la VM n'écoute que sur 127.0.0.1 du nœud : il n'est jamais exposé. Les octets sont copiés
tels quels dans les deux sens ; le relais s'arrête dès qu'un des deux côtés ferme.
"""

from __future__ import annotations

import asyncio

from starlette.websockets import WebSocket, WebSocketDisconnect

# codes de fermeture WebSocket propres à VMHub (plage 4000-4999 réservée aux applications)
CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_NOT_FOUND = 4404
CLOSE_REFUSED = 4409
CLOSE_UNAVAILABLE = 4503


def close_reason(message: str) -> str:
    """Raison de fermeture : 123 octets UTF-8 au plus (limite du protocole WebSocket)."""
    data = message.encode()[:123]
    return data.decode("utf-8", errors="ignore")


async def first_done(*tasks: asyncio.Task) -> None:
    """Attend la fin d'une des tâches, puis annule les autres."""
    _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)


async def relay_tcp(ws: WebSocket, host: str, port: int) -> None:
    """Agent : relie la WebSocket (déjà acceptée) au VNC local de la VM."""
    try:
        reader, writer = await asyncio.open_connection(host, port)
    except OSError:
        await ws.close(code=CLOSE_UNAVAILABLE, reason="écran VNC de la VM injoignable")
        return

    async def to_vnc() -> None:
        try:
            while True:
                writer.write(await ws.receive_bytes())
                await writer.drain()
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass

    async def to_browser() -> None:
        try:
            while chunk := await reader.read(65536):
                await ws.send_bytes(chunk)
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass

    try:
        await first_done(asyncio.create_task(to_vnc()), asyncio.create_task(to_browser()))
    finally:
        writer.close()
        try:
            await ws.close()
        except RuntimeError:
            pass
