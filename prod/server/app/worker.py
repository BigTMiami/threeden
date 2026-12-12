"""The worker: sends notification emails and pushes, and task reminders
(once a minute), and deletes files from storage once they're deleted here
(app/files/tidy.py). For the admin site (docs/dev_plan_admin.md) it notes
that it's alive (each minute), sends warning emails (every 15 minutes) and
the Monday summary, and tidies old activity and errors (hourly).
`python -m app.worker`.

It runs in its own container, with the API's code. The API adds jobs to the
`jobs` table and sends a Postgres NOTIFY when it does, so the worker wakes
straight away. It also looks every 10 seconds, in case it missed one, and
tidies old rows once an hour. See app/notifications/delivery.py.

The container's health check: /tmp/worker-alive changed in the last minute.
"""

import logging
import signal
import sys
import time
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

from app.admin import activity, alerts, infra, watch
from app.auth import password_links
from app.core.db import SessionLocal
from app.core.settings import get_settings
from app.files import tidy as files
from app.notifications import delivery
from app.notifications.notify import WAKE_WORKER
from app.tasks import reminders

LOOK_EVERY = 10  # seconds
REMIND_EVERY = 60  # task reminders (Remind me), and "the worker is alive"
ADMIN_EVERY = 15 * 60  # the admin site's warnings (app/admin/alerts.py)
TIDY_EVERY = 60 * 60
# Touched on every pass, so the container's health check can tell it's alive.
ALIVE = Path("/tmp/worker-alive")

log = logging.getLogger("worker")


class Stop(Exception):
    pass


def _listen_url() -> str:
    """DATABASE_URL in the form psycopg takes (no "+psycopg")."""
    url = make_url(get_settings().database_url).set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    waiting = False

    def stop(signum: int, frame: object) -> None:
        # Docker stops containers with SIGTERM. Between jobs, stop at once;
        # in the middle of one, finish it first.
        nonlocal stopping
        stopping = True
        if waiting:
            raise Stop

    stopping = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    channel = WAKE_WORKER.split()[-1]
    log.info("worker started; listening on %r", channel)
    last_tidy = 0.0
    last_remind = 0.0
    last_admin = 0.0
    try:
        with psycopg.connect(_listen_url(), autocommit=True) as listener:
            listener.execute(f"LISTEN {channel}")
            while not stopping:
                ALIVE.touch()
                try:
                    with SessionLocal() as db:
                        if time.monotonic() - last_remind > REMIND_EVERY:
                            sent = reminders.send_due(db)
                            if sent:
                                log.info("sent %d task reminder(s)", sent)
                            infra.note_worker_alive(db)
                            last_remind = time.monotonic()
                        if time.monotonic() - last_admin > ADMIN_EVERY:
                            last_admin = time.monotonic()
                            emailed = alerts.check(db) + alerts.weekly(db)
                            if emailed:
                                log.info("sent %d admin email(s)", emailed)
                        ran = delivery.run_due(db)
                        if ran:
                            log.info("ran %d job(s)", ran)
                        deleted = files.delete_stored(db)
                        if deleted:
                            log.info("deleted %d file(s) from storage", deleted)
                        if time.monotonic() - last_tidy > TIDY_EVERY:
                            delivery.tidy(db)
                            files.tidy(db)
                            activity.summarize_old(db)
                            watch.tidy(db)
                            password_links.tidy(db)
                            last_tidy = time.monotonic()
                except Exception:
                    # For example, the tables aren't made yet (the worker can
                    # start before the migrations), or the database is
                    # restarting. Say so, and try again on the next pass.
                    log.exception("this pass failed; trying again in %d seconds", LOOK_EVERY)
                if stopping:
                    break
                waiting = True
                try:
                    # Returns on the first NOTIFY, or after LOOK_EVERY seconds.
                    for _ in listener.notifies(timeout=LOOK_EVERY, stop_after=1):
                        pass
                finally:
                    waiting = False
    except Stop:
        pass
    log.info("worker stopped")
    sys.exit(0)


if __name__ == "__main__":
    main()
