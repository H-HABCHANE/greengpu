"""Trois bus derrière la même interface : NATS JetStream, RabbitMQ et Kafka.

`publish` ne rend la main que lorsque le bus a confirmé avoir enregistré le message.
`consume` n'acquitte un message qu'après l'avoir traité : livraison « au moins une fois », doublons possibles."""

import asyncio
import sys
from collections.abc import Callable
from urllib.parse import urlparse

from .model import JobEvent

TOPIC = "slurm-jobs"
TIMEOUT = 5
Handler = Callable[[JobEvent], None]


def deliver(raw: bytes, handler: Handler) -> None:
    """Un message illisible est signalé puis écarté : il ne doit pas bloquer les suivants."""
    try:
        event = JobEvent.from_json(raw)
    except (ValueError, TypeError) as e:
        print(f"[client] message écarté : {e}", file=sys.stderr, flush=True)
        return
    handler(event)


class NatsBus:
    def __init__(self, url: str):
        self.url, self.loop, self.nc = url, asyncio.new_event_loop(), None

    async def _connect(self):
        import nats

        async def quiet(_):
            pass

        self.nc = await nats.connect(self.url, connect_timeout=TIMEOUT, allow_reconnect=False, error_cb=quiet)
        self.js = self.nc.jetstream(timeout=TIMEOUT)
        await self.js.add_stream(name=TOPIC, subjects=[f"{TOPIC}.>"])

    def connect(self):
        self.loop.run_until_complete(self._connect())

    def publish(self, event: JobEvent):
        # Nats-Msg-Id : JetStream écarte lui-même un doublon reçu dans les 2 minutes
        self.loop.run_until_complete(self.js.publish(
            f"{TOPIC}.{event.cluster}.{event.state}", event.to_json(), headers={"Nats-Msg-Id": event.event_id}))

    def consume(self, client: str, handler: Handler, stop: Callable[[], bool]):
        async def run():
            sub = await self.js.pull_subscribe(f"{TOPIC}.>", durable=client)
            import nats.errors

            while not stop():
                try:
                    batch = await sub.fetch(50, timeout=0.5)
                except nats.errors.TimeoutError:
                    if self.nc.is_closed:
                        raise ConnectionError("NATS déconnecté") from None
                    continue
                for m in batch:
                    deliver(m.data, handler)
                    await m.ack()

        self.loop.run_until_complete(run())

    def close(self):
        if self.nc and not self.nc.is_closed:
            self.loop.run_until_complete(self.nc.close())
        self.loop.close()


class RabbitBus:
    def __init__(self, url: str):
        self.url, self.conn = url, None

    def connect(self):
        import pika

        params = pika.URLParameters(self.url)
        params.socket_timeout = params.blocked_connection_timeout = TIMEOUT
        params.heartbeat = 10
        self.conn = pika.BlockingConnection(params)
        self.ch = self.conn.channel()
        self.ch.exchange_declare(TOPIC, "topic", durable=True)
        self.ch.confirm_delivery()

    def declare(self, client: str) -> str:
        """Une file durable par client. Elle doit exister avant la publication, sinon RabbitMQ jette le message."""
        queue = f"{TOPIC}.{client}"
        self.ch.queue_declare(queue, durable=True, arguments={"x-queue-type": "quorum"})
        self.ch.queue_bind(queue, TOPIC, "#")
        return queue

    def publish(self, event: JobEvent):
        import pika

        # mandatory : une erreur est levée si aucune file ne reçoit le message
        self.ch.basic_publish(TOPIC, f"{event.cluster}.{event.state}", event.to_json(), mandatory=True,
                              properties=pika.BasicProperties(delivery_mode=2, message_id=event.event_id))

    def consume(self, client: str, handler: Handler, stop: Callable[[], bool]):
        self.ch.basic_qos(prefetch_count=50)
        for method, _, body in self.ch.consume(self.declare(client), inactivity_timeout=0.5):
            if method:
                deliver(body, handler)
                self.ch.basic_ack(method.delivery_tag)
            if stop():
                return

    def close(self):
        if self.conn and self.conn.is_open:
            self.conn.close()


class KafkaBus:
    def __init__(self, url: str):
        self.servers, self.producer = urlparse(url).netloc, None

    def connect(self):
        from kafka import KafkaProducer

        self.producer = KafkaProducer(bootstrap_servers=self.servers, acks="all", max_block_ms=TIMEOUT * 1000,
                                      request_timeout_ms=TIMEOUT * 1000, delivery_timeout_ms=TIMEOUT * 1000 + 100)

    def publish(self, event: JobEvent):
        # clé = job : les messages d'un même job restent ordonnés dans une partition
        key = f"{event.cluster}.{event.job_id}".encode()
        self.producer.send(TOPIC, event.to_json(), key=key).get(timeout=TIMEOUT)

    def consume(self, client: str, handler: Handler, stop: Callable[[], bool]):
        from kafka import KafkaConsumer

        consumer = KafkaConsumer(TOPIC, bootstrap_servers=self.servers, group_id=client, enable_auto_commit=False,
                                 auto_offset_reset="earliest", metadata_max_age_ms=5000,
                                 session_timeout_ms=10_000)  # délai avant de remplacer un client mort
        try:
            while not stop():
                for records in consumer.poll(timeout_ms=500).values():
                    for r in records:
                        deliver(r.value, handler)
                    consumer.commit()
        finally:
            consumer.close()

    def close(self):
        if self.producer:
            self.producer.close(timeout=1)


BUSES = {"nats": NatsBus, "amqp": RabbitBus, "kafka": KafkaBus}


def open_bus(url: str):
    scheme = urlparse(url).scheme
    if scheme not in BUSES:
        raise ValueError(f"bus inconnu : {url} (attendu : {', '.join(BUSES)})")
    bus = BUSES[scheme](url)
    bus.connect()
    return bus
