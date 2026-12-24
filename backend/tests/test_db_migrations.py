"""``alembic upgrade head`` must work on an empty database (rendered as SQL)."""

import io
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config

import app.models  # noqa: F401 -- registers every table on Base.metadata
from app.models.base import Base

BACKEND = Path(__file__).resolve().parent.parent


class UpgradeFromEmpty(unittest.TestCase):
    def test_upgrade_creates_every_table(self):
        sql = io.StringIO()
        config = Config(output_buffer=sql)
        config.set_main_option("script_location", str(BACKEND / "alembic"))
        command.upgrade(config, "head", sql=True)
        for table in Base.metadata.tables:
            with self.subTest(table):
                self.assertRegex(sql.getvalue(), rf"CREATE TABLE (IF NOT EXISTS )?{table} ")
        self.assertIn("preferences", sql.getvalue())


if __name__ == "__main__":
    unittest.main()
