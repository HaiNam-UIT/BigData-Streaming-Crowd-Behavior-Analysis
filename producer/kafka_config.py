"""Kafka connection settings shared by the camera producer and dashboard relay."""

import os


def kafka_connection(brokers: str) -> dict[str, str | int | bool]:
    protocol = os.getenv("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT")
    config: dict[str, str | int | bool] = {"bootstrap.servers": brokers, "security.protocol": protocol}
    if protocol == "SASL_SSL":
        config.update({
            "sasl.mechanism": os.getenv("KAFKA_SASL_MECHANISM", "PLAIN"),
            "sasl.username": os.getenv("KAFKA_SASL_USERNAME", "$ConnectionString"),
            "sasl.password": os.environ["KAFKA_SASL_PASSWORD"],
            "metadata.max.age.ms": 180_000,
            "socket.keepalive.enable": True,
        })
    return config
