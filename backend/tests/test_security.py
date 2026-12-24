"""User input must not re-address a connection, reach local files or leak secrets."""

import json
import ssl
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from app import main
from app.config import settings
from app.core import netguard
from app.core.exceptions import ConnectionTestError
from app.core.security import hash_password, verify_password
from app.models.enums import DBType, SSLMode
from app.services import schema_discovery
from app.services.filters import SAFE_IDENT
from app.services.schema_discovery import ResolvedConnection
from app.services.yaml_generator import build_dsn, engine_env_value, render_yaml
from tests.test_engine_config import make_plan


def connection(db_type: DBType, **overrides) -> ResolvedConnection:
    values = {"database": "app", "host": "db.example.com", "username": "u", "password": "p"}
    return ResolvedConnection(db_type, **{**values, **overrides})


class NoLookups(unittest.TestCase):
    """Records which hosts are checked instead of resolving them."""

    def setUp(self):
        patcher = mock.patch.object(netguard, "validate_outbound_host")
        self.checked = patcher.start()
        self.addCleanup(patcher.stop)

    def checked_hosts(self) -> list[str]:
        return [call.args[0] for call in self.checked.call_args_list]


class Dsn(NoLookups):
    def test_postgres_database_cannot_add_settings(self):
        name = "app?host=10.0.0.5&sslmode=disable"
        dsn = build_dsn(connection(DBType.POSTGRES, database=name, ssl_mode=SSLMode.REQUIRE))
        self.assertEqual(urlsplit(dsn).hostname, "db.example.com")
        self.assertEqual(parse_qs(urlsplit(dsn).query), {"sslmode": ["require"]})

    def test_mysql_database_cannot_add_settings_or_a_new_address(self):
        for name in ("app?allowAllFiles=true", "x@tcp(10.0.0.5:3306)/app"):
            with self.subTest(name):
                dsn = build_dsn(connection(DBType.MYSQL, database=name))
                # The driver splits the address from the database at the last "/".
                address, _, rest = dsn.rpartition("/")
                self.assertEqual(address, "u:p@tcp(db.example.com:3306)")
                self.assertEqual(rest.partition("?")[2], "parseTime=true")

    def test_mysql_password_is_passed_as_is(self):
        dsn = build_dsn(connection(DBType.MYSQL, password="p@s/s:#1"))
        self.assertTrue(dsn.startswith("u:p@s/s:#1@tcp("))
        with self.assertRaises(ValueError):
            build_dsn(connection(DBType.MYSQL, username="a:b"))

    def test_mongo_auth_source_cannot_add_settings(self):
        rc = connection(DBType.MONGODB, extra_params={"authSource": "admin&tls=false"})
        self.assertEqual(
            parse_qs(urlsplit(build_dsn(rc)).query), {"authSource": ["admin&tls=false"]}
        )

    def test_postgres_verification_uses_the_configured_certificate(self):
        rc = connection(
            DBType.POSTGRES, ssl_mode=SSLMode.VERIFY_CA, extra_params={"sslrootcert": "ca.pem"}
        )
        with mock.patch.object(netguard, "safe_cert_path", return_value="/certs/ca.pem"):
            query = parse_qs(urlsplit(build_dsn(rc)).query)
        self.assertEqual(query, {"sslmode": ["verify-ca"], "sslrootcert": ["/certs/ca.pem"]})


class MongoUri(NoLookups):
    def test_every_host_is_checked(self):
        netguard.validate_mongo_uri("mongodb://a.example:1,b.example,[::1]:2/db?replicaSet=rs0")
        self.assertEqual(self.checked_hosts(), ["a.example", "b.example", "::1"])
        netguard.validate_mongo_uri("mongodb://a.example")
        netguard.validate_mongo_uri("mongodb://a.example?tls=true")

    def test_ambiguous_uris_are_refused(self):
        for tail in ("#@10.0.0.5", ":x#@10.0.0.5", "?@10.0.0.5", "\\@10.0.0.5", "/?a=b@c", " ", ",", "/ x"):
            with self.subTest(tail), self.assertRaises(ConnectionTestError):
                netguard.validate_mongo_uri(f"mongodb://good.example{tail}")

    def test_options_that_open_local_files_are_refused(self):
        for option in ("tlsCAFile=/x", "tls=true;tlsCertificateKeyFile=/x", "%74lsCAFile=/x"):
            with self.subTest(option), self.assertRaises(ConnectionTestError):
                netguard.validate_mongo_uri(f"mongodb://good.example/?{option}")


class ConfigText(unittest.TestCase):
    def test_user_text_is_never_expanded(self):
        value = "${DM_SOURCE_DSN} ${HOME:x} \U0001f600 \u2028 \"dsn\": \"${DM_TARGET_DSN}\""
        condition = {"column": "a", "op": "eq", "value": value}
        for source in (DBType.POSTGRES, DBType.MONGODB):
            with self.subTest(source):
                text = render_yaml(
                    make_plan(source=source, filters=[condition], source_database=value)
                )
                # Exactly our own two placeholders remain, one per connection.
                self.assertEqual(text.count("$"), 2)
                self.assertEqual(text.count('"${DM_SOURCE_DSN}"'), 1)
                self.assertEqual(text.count('"${DM_TARGET_DSN}"'), 1)
                self.assertTrue(text.isascii())

    def test_dsn_cannot_break_out_of_its_string(self):
        dsn = 'u:p"\\ #x: y\n@tcp(h)/d'
        self.assertEqual(json.loads(f'"{engine_env_value(dsn)}"'), dsn)


class MysqlTls(unittest.TestCase):
    def context(self, mode: SSLMode, **extra_params) -> ssl.SSLContext | None:
        return schema_discovery._mysql_ssl_context(
            connection(DBType.MYSQL, ssl_mode=mode, extra_params=extra_params)
        )

    def test_tls_modes_always_pass_real_settings(self):
        self.assertIsNone(self.context(SSLMode.DISABLE))
        for mode, verify, hostname in (
            (SSLMode.REQUIRE, ssl.CERT_NONE, False),
            (SSLMode.VERIFY_CA, ssl.CERT_REQUIRED, False),
            (SSLMode.VERIFY_FULL, ssl.CERT_REQUIRED, True),
        ):
            with self.subTest(mode):
                context = self.context(mode)
                self.assertEqual((context.verify_mode, context.check_hostname), (verify, hostname))


class Identifiers(unittest.TestCase):
    def test_a_trailing_line_break_is_refused(self):
        self.assertTrue(SAFE_IDENT.match("public.users"))
        self.assertFalse(SAFE_IDENT.match("users\n"))


class Secrets(unittest.TestCase):
    def test_placeholder_signing_keys_are_refused(self):
        for key in ("", "short", "CHANGE_ME_GENERATE_A_LONG_RANDOM_STRING", "change_me" * 5):
            with self.subTest(key), mock.patch.object(settings, "jwt_secret_key", key):
                self.assertRaises(RuntimeError, main._assert_secure_config)
        with mock.patch.object(settings, "jwt_secret_key", "k" * 48):
            main._assert_secure_config()

    def test_unknown_account_takes_as_long_as_a_wrong_password(self):
        def seconds(hashed: str | None) -> float:
            started = time.perf_counter()
            self.assertFalse(verify_password("wrong", hashed))
            return time.perf_counter() - started

        stored = hash_password("right")
        known, unknown = min(seconds(stored) for _ in range(3)), min(seconds(None) for _ in range(3))
        self.assertGreater(unknown, known / 2)


if __name__ == "__main__":
    unittest.main()
