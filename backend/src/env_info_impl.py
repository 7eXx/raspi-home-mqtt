import json
import os
import sqlite3
import time

from raspi_home_texx.environment_info import EnvironmentInfo
from raspi_home_texx.datetime_builder import DatetimeStringBuilder


class TemperatureInfo():
    def __init__(self):
        self.value = "n/a"
        self.unit = "°C"

    def serialize(self):
        return json.dumps(self.__dict__, ensure_ascii=False)

    def format_pretty(self) -> str:
        return f'"temperature" : {self.value} {self.unit}'

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "unit": self.unit
        }


class HumidityInfo():
    def __init__(self):
        self.value = "n/a"
        self.unit = "%"

    def serialize(self):
        return json.dumps(self.__dict__, ensure_ascii=False)

    def format_pretty(self) -> str:
        return f'"humidity" : {self.value} {self.unit}'

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "unit": self.unit
        }


class EnvironmentInfoImpl(EnvironmentInfo):
    def __init__(self, status: str = "n/a"):
        super().__init__(status)
        self.temperature = TemperatureInfo()
        self.humidity = HumidityInfo()

    def serialize(self) -> str:
        output = f'{{"status": "{self._status}"'
        output += f', "timestamp": "{self._timestamp}"'
        output += f', "temperature": {self.temperature.serialize()}'
        output += f', "humidity": {self.humidity.serialize()}}}'

        return output

    def format_pretty(self) -> str:
        output = "Environment Info: \n"
        output += f'"timestamp" : "{self._timestamp}"' + "\n"
        output += f'"status" : "{self._status}"' + "\n"
        output += "--------------------------------------------\n"
        output += self.temperature.format_pretty() + "\n"
        output += self.humidity.format_pretty()

        return output

    def to_dict(self) -> dict:
        return {
            "status": self._status,
            "timestamp": self._timestamp,
            "temperature": self.temperature.to_dict(),
            "humidity": self.humidity.to_dict()
        }

class EnvironmentInfoUnmarshaller:
    def __init__(self, json_string: bytes):
        self.json_string = json_string.decode("utf-8")

    def unmarshall(self) -> EnvironmentInfo:
        try:
            env_data = json.loads(self.json_string)
        except json.JSONDecodeError:
            # Payload was received from the device but cannot be converted (e.g. bare `nan`).
            return self.__create_online_env_info()
        # check if temperature and humidity fields exist
        if "temperature" not in env_data or "humidity" not in env_data:
            # Device data received, but one of the sensor sections is missing.
            return self.__create_online_env_info()

        temperature = self.__extract_temperature(env_data["temperature"])
        hum_data = self.__extract_humidity(env_data["humidity"])

        environment_info = self.__create_online_env_info()
        environment_info.temperature = temperature
        environment_info.humidity = hum_data

        return environment_info

    @staticmethod
    def __create_online_env_info() -> EnvironmentInfo:
        environment_info = EnvironmentInfoImpl("online")
        environment_info._timestamp = DatetimeStringBuilder().now()

        return environment_info

    def __extract_temperature(self, data: dict) -> TemperatureInfo:
        if "value" not in data or "unit" not in data:
            return TemperatureInfo()

        temperature = TemperatureInfo()
        temperature.value = data["value"]
        temperature.unit = data["unit"]

        return temperature

    def __extract_humidity(self, data: dict) -> HumidityInfo:
        if "value" not in data or "unit" not in data:
            return HumidityInfo()

        humidity = HumidityInfo()
        humidity.value = data["value"]
        humidity.unit = data["unit"]

        return humidity


class EnvironmentHistoryStore():
    def __init__(self, database_path: str, retention_days: int):
        self.database_path = database_path
        self.retention_days = retention_days
        self.__init_schema()

    def __init_schema(self):
        directory = os.path.dirname(self.database_path)
        if directory:
            os.makedirs(directory, exist_ok = True)

        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS environment_history ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "recorded_at REAL NOT NULL, "
                "timestamp TEXT NOT NULL, "
                "status TEXT NOT NULL, "
                "temperature_value TEXT NOT NULL, "
                "temperature_unit TEXT NOT NULL, "
                "humidity_value TEXT NOT NULL, "
                "humidity_unit TEXT NOT NULL)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS environment_history_recorded_at "
                "ON environment_history (recorded_at)"
            )
            self.__prune(connection, time.time())

    def save(self, environment_info: EnvironmentInfo, recorded_at: float = None) -> None:
        if recorded_at is None:
            recorded_at = time.time()

        info = environment_info.to_dict()
        temperature = info.get("temperature", {})
        humidity = info.get("humidity", {})

        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "INSERT INTO environment_history "
                "(recorded_at, timestamp, status, temperature_value, temperature_unit, humidity_value, humidity_unit) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    recorded_at,
                    str(info.get("timestamp", "n/a")),
                    str(info.get("status", "n/a")),
                    str(temperature.get("value", "n/a")),
                    str(temperature.get("unit", "")),
                    str(humidity.get("value", "n/a")),
                    str(humidity.get("unit", "")),
                ),
            )
            self.__prune(connection, recorded_at)

    def __prune(self, connection: sqlite3.Connection, now: float) -> None:
        cutoff = now - self.retention_days * 24 * 60 * 60
        connection.execute("DELETE FROM environment_history WHERE recorded_at < ?", (cutoff,))

