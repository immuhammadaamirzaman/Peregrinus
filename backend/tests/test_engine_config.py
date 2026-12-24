"""The generated engine config must address the right table and must terminate."""

import unittest
from unittest import mock

from app.core.exceptions import ConnectionTestError
from app.models.enums import DBType
from app.services import ddl_generator, schema_discovery
from app.services.ddl_generator import Canonical, TargetColumnDef
from app.services.schema_discovery import ResolvedConnection
from app.services.yaml_generator import TablePlan, build_config


def make_plan(source=DBType.POSTGRES, target=DBType.POSTGRES, **overrides) -> TablePlan:
    values = {
        "source_db_type": source,
        "target_db_type": target,
        "source_table": "Users",
        "target_table": "Users",
        "source_database": "src",
        "target_database": "dst",
        "field_pairs": [("userId", "order")],
        "filters": None,
        "batch_size": 1000,
        "max_in_flight": 64,
        **overrides,
    }
    return TablePlan(**values)


def write_output(config: dict) -> dict:
    """The real output, inside the retry-then-stop wrapper."""
    return config["output"]["fallback"][0]["retry"]["output"]


def postgres(**extra_params) -> ResolvedConnection:
    return ResolvedConnection(DBType.POSTGRES, "db", host="h", extra_params=extra_params)


class TableAddressing(unittest.TestCase):
    def test_postgres_names_are_quoted_and_schema_qualified(self):
        config = build_config(make_plan(source_schema="sales", target_schema="archive"))
        select, insert = config["input"]["sql_select"], write_output(config)["sql_insert"]
        self.assertEqual(select["table"], '"sales"."Users"')
        self.assertEqual(select["columns"], ['"userId"'])
        self.assertEqual(insert["table"], '"archive"."Users"')
        self.assertEqual(insert["columns"], ['"order"'])

    def test_already_qualified_table_keeps_its_schema(self):
        config = build_config(make_plan(source_table="hr.staff", source_schema="public"))
        self.assertEqual(config["input"]["sql_select"]["table"], '"hr"."staff"')

    def test_other_engines_use_their_own_quoting(self):
        for db_type, expected in (
            (DBType.MYSQL, "`Users`"),
            (DBType.SQLITE, "`Users`"),
            (DBType.SNOWFLAKE, "Users"),  # unquoted: Snowflake folds the case
        ):
            with self.subTest(db_type):
                config = build_config(make_plan(source=db_type))
                self.assertEqual(config["input"]["sql_select"]["table"], expected)

    def test_unsafe_names_are_rejected(self):
        for name in ('a"; drop table x', "${DM_SOURCE_DSN}", "a b", ""):
            with self.subTest(name), self.assertRaises(ValueError):
                build_config(make_plan(source_table=name, source_schema="public"))

    def test_schema_defaults_to_public_and_is_validated(self):
        self.assertEqual(schema_discovery.table_schema(postgres()), "public")
        self.assertEqual(schema_discovery.table_schema(postgres(schema="sales")), "sales")
        self.assertIsNone(schema_discovery.table_schema(ResolvedConnection(DBType.MYSQL, "db")))
        with self.assertRaises(ConnectionTestError):
            schema_discovery.table_schema(postgres(schema='x"; drop'))

    def test_row_count_reads_the_selected_schema(self):
        with mock.patch.object(schema_discovery, "_connect_postgres") as connect:
            cursor = connect.return_value.cursor.return_value
            cursor.fetchone.return_value = (5,)
            self.assertEqual(schema_discovery.count_rows(postgres(schema="sales"), "items"), 5)
        self.assertIn('FROM "sales"."items"', cursor.execute.call_args.args[0])

    def test_created_table_goes_into_the_selected_schema(self):
        columns = [TargetColumnDef("id", Canonical.INTEGER, False, True)]
        ddl = ddl_generator.build_create_table_sql(
            DBType.POSTGRES, "items", columns, schema="sales"
        )
        self.assertIn('"sales"."items"', ddl)


class Termination(unittest.TestCase):
    def test_rejected_writes_stop_the_engine(self):
        for target in (DBType.POSTGRES, DBType.MONGODB):
            with self.subTest(target):
                attempt, give_up = build_config(make_plan(target=target))["output"]["fallback"]
                self.assertTrue(attempt["retry"]["backoff"]["max_elapsed_time"])
                self.assertIn("crash", give_up["processors"][0])

    def test_sqlite_target_writes_one_batch_at_a_time(self):
        config = build_config(make_plan(target=DBType.SQLITE))
        self.assertEqual(write_output(config)["sql_insert"]["max_in_flight"], 1)


if __name__ == "__main__":
    unittest.main()
