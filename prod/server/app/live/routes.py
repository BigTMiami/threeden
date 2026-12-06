"""The live connection: GET /api/v1/live as a WebSocket (Cycle 10).

The website opens one after signing in (its cookie signs it in, and the
Origin check makes sure it's the 3den site); the app opens one while it's
open (its token signs it in). The server then sends small messages saying
what changed (changes.py). The page sends nothing.

    → {"t": "hello"}                          connected
    → {"t": "event", "event": …, "space": …}  …and so on (changes.py)
    → {"t": "bye"}, then closed with 4401     not signed in, or signed out
    ✕ closed with 4403                        another site tried to open it
"""

from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.sessions import find_session, token_from
from app.core.db import get_db
from app.core.origin import origin_problem
from app.live.hub import SIGNED_OUT, Connection, hub

router = APIRouter(prefix="/api/v1", tags=["live"])

OTHER_SITE = 4403


def _who(socket: WebSocket, db: Session) -> tuple[str, str] | None:
    token = token_from(socket)  # type: ignore[arg-type]  (a WebSocket has the same headers and cookies)
    session = find_session(db, token) if token else None
    if session is None:
        return None
    who = (str(session.account_id), str(session.id))
    db.commit()  # let go of the database: the connection may stay open for hours
    return who


@router.websocket("/live")
async def live(socket: WebSocket, db: Annotated[Session, Depends(get_db)]) -> None:
    await socket.accept()
    if origin_problem(dict(socket.headers)):
        await socket.close(code=OTHER_SITE)
        return
    who = await run_in_threadpool(_who, socket, db)
    if who is None:
        # "bye" first: the iPhone app can't read a close code like 4401.
        await socket.send_json({"t": "bye"})
        await socket.close(code=SIGNED_OUT)
        return
    connection = Connection(socket, *who)
    hub.add(connection)
    try:
        await socket.send_json({"t": "hello"})
        while True:
            await socket.receive_text()  # nothing is expected; this notices it close
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(connection)
