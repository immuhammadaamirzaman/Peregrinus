"""The one migration file must build a new database and be safe to run again
(rendered as SQL)."""

import io
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import CheckConstraint

import app.models  # noqa: F401 -- registers every table on Base.metadata
from app.models.base import Base

BACKEND = Path(__file__).resolve().parent.parent


class SchemaFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = io.StringIO()
        config = Config(output_buffer=output)
        config.set_main_option("script_location", str(BACKEND / "alembic"))
        command.upgrade(config, "head", sql=True)
        cls.sql = output.getvalue().replace("CREATE TABLE alembic_version", "")

    def test_creates_everything_the_models_need(self):
        for table in Base.metadata.sorted_tables:
            with self.subTest(table.name):
                self.assertIn(f"CREATE TABLE IF NOT EXISTS {table.name} ", self.sql)
                for index in table.indexes:
                    self.assertRegex(self.sql, rf"INDEX IF NOT EXISTS {index.name} ON {table.name} ")
                for check in table.constraints:
                    if isinstance(check, CheckConstraint):
                        self.assertIn(f"ADD CONSTRAINT {check.name} CHECK", self.sql)

    def test_every_statement_can_be_repeated(self):
        self.assertNotRegex(self.sql, r"CREATE (UNIQUE )?(TABLE|INDEX) (?!IF NOT EXISTS)")
        self.assertNotRegex(self.sql, r"ADD COLUMN (?!IF NOT EXISTS)")
        self.assertNotRegex(self.sql, r"DROP \w+ (?!IF EXISTS)")


if __name__ == "__main__":
    unittest.main()
