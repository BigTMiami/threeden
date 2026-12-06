"""The open live connections in this API process, and passing messages to them.

Each API process has one hub. It listens on Postgres's "live" channel
(changes.py sends there) and passes each message to the connections it
holds for the people the message is for. A "bye" message closes that
sign-in's connections instead.
"""

import asyncio
import json
import logging
from collections import defaultdict
from dataclasses import dataclass

import psycopg
from sqlalchemy.engine import make_url
from starlette.websockets import WebSocket

from app.core.settings import get_settings
from app.live.changes import CHANNEL

log = logging.getLogger("live")

SIGNED_OUT = 4401  # the close code a page sees when its sign-in was signed out


@dataclass(eq=False)
class Connection:
    socket: WebSocket
    account_id: str
    session_id: str


class Hub:
    def __init__(self) -> None:
        self.by_person: dict[str, set[Connection]] = defaultdict(set)

    def add(self, connection: Connection) -> None:
        self.by_person[connection.account_id].add(connection)

    def remove(self, connection: Connection) -> None:
        held = self.by_person.get(connection.account_id)
        if held is not None:
            held.discard(connection)
            if not held:
                del self.by_person[connection.account_id]

    def count(self) -> int:
        return sum(len(held) for held in self.by_person.values())

    async def deliver(self, payload: dict) -> None:
        """One NOTIFY's message, to each of its people's connections here."""
        message = payload["m"]
        for person in payload["to"]:
            for connection in list(self.by_person.get(person, ())):
                if message["t"] == "bye":
                    if connection.session_id == message["session"]:
                        await self._close(connection)
                    continue
                try:
                    await connection.socket.send_json(message)
                except Exception:  # it went away: forget it
                    self.remove(connection)

    async def _close(self, connection: Connection) -> None:
        self.remove(connection)
        try:
            await connection.socket.send_json({"t": "bye"})
            await connection.socket.close(code=SIGNED_OUT)
        except Exception:
            pass

    async def listen(self) -> None:
        """Pass on every message sent on "live", for as long as the process
        runs. If the database connection drops, connect again."""
        url = make_url(get_settings().database_url).set(drivername="postgresql")
        dsn = url.render_as_string(hide_password=False)
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    log.info("listening for live changes")
                    async for note in conn.notifies():
                        try:
                            await self.deliver(json.loads(note.payload))
                        except Exception:
                            log.exception("couldn't pass on a live change")
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("the live listener lost the database; trying again in 5 seconds")
                await asyncio.sleep(5)


hub = Hub()
