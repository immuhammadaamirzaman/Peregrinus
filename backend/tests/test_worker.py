"""The worker must end a job whose engine cannot make progress."""

import contextlib
import os
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app.core.exceptions import ConnectionTestError
from app.models.enums import MigrationStatus
from app.services.yaml_generator import WRITE_GAVE_UP_MESSAGE
from app.worker import tasks

PRELUDE = """
import json, sys, time
def log(level, msg, path="root.input"):
    line = json.dumps({"level": level, "msg": msg, "path": path}, ensure_ascii=False)
    sys.stdout.buffer.write(line.encode("utf-8") + b"\\n")
    sys.stdout.buffer.flush()
"""


class StreamEngine(unittest.TestCase):
    """Runs ``_stream_engine`` against a stand-in engine script."""

    def run_engine(self, body: str) -> tuple[int, str | None]:
        # The worker runs ``<binary> run <config>``: with Python as the binary,
        # a file called "run" in the working directory plays the engine.
        with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder):
            Path("run").write_text(PRELUDE + body, encoding="utf-8")
            with (
                mock.patch.object(tasks, "_log"),
                mock.patch.object(tasks, "_is_cancelled", return_value=False),
                mock.patch.object(tasks, "CANCEL_CHECK_SECONDS", 0.1),
                mock.patch.object(tasks, "CONNECT_GRACE_SECONDS", 0.6),
            ):
                return tasks._stream_engine(
                    None, uuid.uuid4(), Path(sys.executable), "config.yaml", dict(os.environ)
                )

    def test_connection_that_keeps_failing_is_stopped(self):
        started = time.monotonic()
        code, error = self.run_engine(
            "for _ in range(200):\n"
            "    log('error', 'Failed to connect to sql_select: no such table')\n"
            "    time.sleep(0.1)\n"
        )
        self.assertNotEqual(code, 0)
        self.assertEqual(error, "Failed to connect to sql_select: no such table")
        self.assertLess(time.monotonic() - started, 10)

    def test_connection_that_recovers_is_left_running(self):
        code, _ = self.run_engine(
            "log('error', 'Failed to connect to sql_select: starting up')\n"
            "log('info', 'Input type sql_select is now active')\n"
            "time.sleep(1.5)\n"
        )
        self.assertEqual(code, 0)

    def test_database_error_is_reported_not_the_generic_one(self):
        code, error = self.run_engine(
            "log('error', 'duplicate key', 'root.output')\n"
            f"log('fatal', {WRITE_GAVE_UP_MESSAGE!r}, 'root.output')\n"
            "sys.exit(1)\n"
        )
        self.assertEqual((code, error), (1, "duplicate key"))

    def test_non_ascii_log_lines_are_read(self):
        _, error = self.run_engine("log('error', 'value \u201dx\u201d rejected')\nsys.exit(1)\n")
        self.assertEqual(error, "value \u201dx\u201d rejected")


class Setup(unittest.TestCase):
    def test_unresolvable_host_fails_the_job(self):
        migration = SimpleNamespace(
            status=MigrationStatus.PENDING, started_at=None, options={}, tables=[],
            source_connection=None, target_connection=None,
        )
        db = mock.Mock(get=mock.Mock(return_value=migration))
        with (
            mock.patch.object(tasks, "_job_lock", return_value=contextlib.nullcontext(True)),
            mock.patch.object(tasks, "SyncSessionLocal", return_value=db),
            mock.patch.object(tasks, "_authorize_execution"),
            mock.patch.object(tasks, "_resolve_binary"),
            mock.patch.object(tasks.connection_service, "resolve_connection"),
            mock.patch.object(tasks, "build_dsn", side_effect=ConnectionTestError("no host")),
        ):
            tasks.run_migration.run(str(uuid.uuid4()))
        self.assertEqual(migration.status, MigrationStatus.FAILED)
        self.assertEqual(migration.error_message, "no host")


if __name__ == "__main__":
    unittest.main()
