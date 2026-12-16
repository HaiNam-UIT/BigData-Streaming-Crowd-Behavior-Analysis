"""Broadcast the latest fused Kafka frame pair to connected browsers."""

import asyncio
import json
import logging
from threading import Event

from confluent_kafka import Consumer, KafkaException, TopicPartition
from fastapi import WebSocket, WebSocketDisconnect


TOPIC = "camera-demo-01-03-pairs"
log = logging.getLogger(__name__)


class LatestPair:
    def __init__(self) -> None:
        self.changed = asyncio.Condition()
        self.slot = -1
        self.message = ""

    async def publish(self, slot: int, message: str) -> None:
        async with self.changed:
            if slot > self.slot:
                self.slot = slot
                self.message = message
                self.changed.notify_all()

    async def next(self, slot: int) -> tuple[int, str]:
        async with self.changed:
            await self.changed.wait_for(lambda: self.slot > slot)
            return self.slot, self.message


def relay_pairs(brokers: str, latest: LatestPair, loop: asyncio.AbstractEventLoop, stopped: Event) -> None:
    while not stopped.is_set():
        consumer = Consumer({
            "bootstrap.servers": brokers,
            "group.id": "plaza-fastapi-live",
            "enable.auto.commit": False,
            "auto.offset.reset": "latest",
        })
        try:
            partition = TopicPartition(TOPIC, 0)
            low, high = consumer.get_watermark_offsets(partition, timeout=3)
            partition.offset = max(low, high - 1)
            consumer.assign([partition])
            while not stopped.is_set():
                record = consumer.poll(0.25)
                if record is None:
                    continue
                if record.error():
                    raise KafkaException(record.error())
                try:
                    message = record.value().decode()
                    pair = json.loads(message)
                    slot = pair.get("slot_start_ms")
                    if isinstance(slot, int) and "ground_people" in pair:
                        asyncio.run_coroutine_threadsafe(latest.publish(slot, message), loop).result()
                except (UnicodeError, ValueError, AttributeError):
                    log.warning("Skipping invalid camera pair")
        except KafkaException as error:
            log.warning("Waiting for paired Kafka frames: %s", error)
            stopped.wait(1)
        finally:
            consumer.close()


async def stream_pairs(socket: WebSocket, latest: LatestPair) -> None:
    async def send() -> None:
        slot = -1
        while True:
            slot, message = await latest.next(slot)
            await socket.send_text(message)

    async def wait_for_disconnect() -> None:
        async for _ in socket.iter_text():
            pass

    tasks = (asyncio.create_task(send()), asyncio.create_task(wait_for_disconnect()))
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    except WebSocketDisconnect:
        pass
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
