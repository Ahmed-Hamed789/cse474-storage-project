import os
import threading
import time

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


def start(schema_sql: str):
    global pool, applied, stopped
    url = os.environ["DATABASE_URL"]
    pool = ConnectionPool(
        url,
        kwargs={"row_factory": dict_row, "connect_timeout": 2},
        open=True,
        min_size=1,
        max_size=10,
        timeout=2,
        check=ConnectionPool.check_connection,
    )
    applied = threading.Event()
    stopped = threading.Event()
    threading.Thread(
        target=initialize, args=(url, schema_sql, applied, stopped), daemon=True
    ).start()


def initialize(url, schema, done, stop):
    while not stop.is_set():
        try:
            # Closing this dedicated connection releases the lock after commit or rollback.
            with psycopg.connect(url, connect_timeout=2) as connection:
                connection.execute("SELECT pg_advisory_lock(474)")
                connection.execute(schema)
            done.set()
            return
        except psycopg.Error:
            stop.wait(2)


def close():
    stopped.set()
    pool.close()


def conn():
    return pool.connection()


def ready():
    if not applied.is_set():
        raise RuntimeError("Schema pending")
    deadline = time.monotonic() + 2
    with conn() as connection:
        remaining = int((deadline - time.monotonic()) * 1000)
        if remaining <= 0:
            raise TimeoutError
        connection.execute(f"SET LOCAL statement_timeout = {remaining}")
        connection.execute("SELECT 1")
    if time.monotonic() > deadline:
        raise TimeoutError
