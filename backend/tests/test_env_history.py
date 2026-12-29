import os
import sqlite3
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.env_info_impl import EnvironmentHistoryStore, EnvironmentInfoImpl
from src.esp32_subscriber import Esp32Subscriber


class EnvironmentHistoryStoreTest(unittest.TestCase):

    def _build_env_info(self, status = "online", timestamp = "29-12-2026 10:00:00"):
        environment_info = EnvironmentInfoImpl(status)
        environment_info.set_timestamp(timestamp)
        environment_info.temperature.value = 21.5
        environment_info.temperature.unit = "°C"
        environment_info.humidity.value = 40
        environment_info.humidity.unit = "%"
        return environment_info

    def _fetch_rows(self, database_path):
        with sqlite3.connect(database_path) as connection:
            return connection.execute(
                "SELECT recorded_at, timestamp, status, temperature_value, temperature_unit, "
                "humidity_value, humidity_unit FROM environment_history ORDER BY id"
            ).fetchall()

    def testSaveStoresEnvironmentInfo(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = os.path.join(temp_dir, "nested", "environment_history.db")
            store = EnvironmentHistoryStore(database_path, retention_days = 7)

            store.save(self._build_env_info(), recorded_at = 1000.0)

            self.assertEqual(
                self._fetch_rows(database_path),
                [(1000.0, "29-12-2026 10:00:00", "online", "21.5", "°C", "40", "%")],
            )

    def testSaveStoresUnavailableValues(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = os.path.join(temp_dir, "environment_history.db")
            store = EnvironmentHistoryStore(database_path, retention_days = 7)

            store.save(EnvironmentInfoImpl(), recorded_at = 1000.0)

            self.assertEqual(
                self._fetch_rows(database_path),
                [(1000.0, "n/a", "n/a", "n/a", "°C", "n/a", "%")],
            )

    def testSavePrunesRecordsOlderThanRetention(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = os.path.join(temp_dir, "environment_history.db")
            store = EnvironmentHistoryStore(database_path, retention_days = 2)
            day = 24 * 60 * 60

            store.save(self._build_env_info(timestamp = "first"), recorded_at = 0.0)
            store.save(self._build_env_info(timestamp = "second"), recorded_at = 2 * day)
            self.assertEqual(
                [row[1] for row in self._fetch_rows(database_path)],
                ["first", "second"],
            )

            store.save(self._build_env_info(timestamp = "third"), recorded_at = 2 * day + 1)
            self.assertEqual(
                [row[1] for row in self._fetch_rows(database_path)],
                ["second", "third"],
            )

    def testInitPrunesExpiredRecords(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = os.path.join(temp_dir, "environment_history.db")
            store = EnvironmentHistoryStore(database_path, retention_days = 30)
            store.save(self._build_env_info(timestamp = "expired"), recorded_at = time.time() - 8 * 24 * 60 * 60)
            store.save(self._build_env_info(timestamp = "valid"), recorded_at = time.time())
            self.assertEqual(len(self._fetch_rows(database_path)), 2)

            EnvironmentHistoryStore(database_path, retention_days = 7)

            self.assertEqual([row[1] for row in self._fetch_rows(database_path)], ["valid"])

    def testSubscriberStoresReceivedEnvironmentInfo(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = os.path.join(temp_dir, "environment_history.db")
            store = EnvironmentHistoryStore(database_path, retention_days = 7)
            automation = MagicMock()

            with patch("src.esp32_subscriber.mqtt.Client"):
                subscriber = Esp32Subscriber(automation, store)

            payload = '{"temperature":{"value":22,"unit":"°C"},"humidity":{"value":45,"unit":"%"}}'
            message = SimpleNamespace(payload = payload.encode("utf-8"))
            with patch("src.env_info_impl.DatetimeStringBuilder") as datetime_builder:
                datetime_builder.return_value.now.return_value = "29-12-2026 10:00:00"
                subscriber._Esp32Subscriber__on_message(None, None, message)

            rows = self._fetch_rows(database_path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][1], "29-12-2026 10:00:00")
            self.assertEqual(rows[0][2], "online")
            self.assertEqual(rows[0][3], "22")
            self.assertEqual(rows[0][4], "°C")
            self.assertEqual(rows[0][5], "45")
            self.assertEqual(rows[0][6], "%")
            automation.set_environment_info.assert_called_once()


if __name__ == "__main__":
    unittest.main()
