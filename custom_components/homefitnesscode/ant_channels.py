"""One USB node, dedicated receive channels, serialized explicit FE-C writes."""
import asyncio
import threading
import time
from .ant_hr import HeartRateReceiver
from .ant_fec import FecCounters, extended_identity
from .ant_receiver import AntReceiver


class AntChannels(AntReceiver):
    def __init__(self, loop, on_sample, identities):
        super().__init__(loop, on_sample)
        self.identities = tuple(identities)
        self.channels = {}
        self.write_lock = asyncio.Lock()

    def _receive(self, identity, data):
        if self.stop_event.is_set():
            return
        packet = bytes(data)
        # Exact channel filters, plus verify extended identity when supplied.
        if len(packet) >= 13 and extended_identity(packet) != identity:
            return
        if len(packet) < 8:
            return
        payload = packet[:8]
        sample = (self.decoders.setdefault(identity, HeartRateReceiver()).decode(payload, time.monotonic())
                  if identity[1] == 120 else self.decoders.setdefault(identity, FecCounters()).update(payload, time.monotonic()))
        if sample is not None:
            self.loop.call_soon_threadsafe(self.on_sample, identity, sample)

    def _run(self):
        import logging
        node = None
        try:
            from openant.easy.node import Node
            from openant.easy.channel import Channel
            from openant.devices import ANTPLUS_NETWORK_KEY
            self.status = "opening"
            node = Node()
            self.node = node
            node.set_network_key(0, ANTPLUS_NETWORK_KEY)
            for identity in self.identities:
                if self.stop_event.is_set():
                    break
                device, profile, transmission = identity
                channel = node.new_channel(Channel.Type.UNIDIRECTIONAL_RECEIVE_ONLY if profile == 120 else Channel.Type.BIDIRECTIONAL_RECEIVE, 0)
                channel.on_broadcast_data = lambda data, key=identity: self._receive(key, data)
                channel.on_acknowledge_data = lambda data, key=identity: self._receive(key, data)
                channel.set_id(device, profile, transmission)
                channel.set_period(8070 if profile == 120 else 8192)
                channel.set_rf_freq(57)
                channel.set_search_timeout(255)
                channel.enable_extended_messages(1)
                channel.open()
                self.channels[identity] = channel
            self._ready.set()
            self.status = "receiving"
            if not self.stop_event.is_set():
                node.start()
        except Exception as err:
            self.status = f"error: {type(err).__name__}: {err}"
            logging.getLogger(__name__).exception("ANT+ channel setup failed")
        finally:
            if node is not None:
                try:
                    self._stop_node(node)
                except Exception:
                    logging.getLogger(__name__).exception("ANT+ cleanup failed")
            self.channels.clear()
            self.node = None
            if not self.status.startswith("error:"):
                self.status = "stopped"

    async def send(self, identity, payload, guard):
        async with self.write_lock:
            if identity[1] != 17 or len(payload) != 8 or self.stop_event.is_set() or not self._ready.is_set():
                raise ConnectionError("FE-C channel unavailable")
            channel = self.channels.get(identity)
            if channel is None or not guard():
                raise PermissionError("FE-C send not authorized")
            # OpenANT's high-level helper retries recursively. Use a single
            # transport attempt and let the coordinator handle the outcome.
            def send_once():
                if self.stop_event.is_set():
                    raise ConnectionError("ANT+ stopping")
                from openant.base.message import Message
                codes = (Message.Code.EVENT_TRANSFER_TX_COMPLETED, Message.Code.EVENT_TRANSFER_TX_FAILED)
                node = channel._node
                with node._event_cond:
                    for event in list(node._events):
                        if event[0] == channel.id and event[2] and event[2][0] in codes:
                            node._events.remove(event)
                if not guard():
                    raise PermissionError("FE-C authorization expired")
                channel._ant.send_acknowledged_data(channel.id, list(payload))
                deadline = time.monotonic() + 5
                with node._event_cond:
                    while time.monotonic() < deadline:
                        for event in list(node._events):
                            if event[0] == channel.id and event[2] and event[2][0] in codes:
                                node._events.remove(event)
                                if event[2][0] == codes[0]:
                                    return
                                raise ConnectionError("FE-C radio transfer failed")
                        if self.stop_event.is_set():
                            raise ConnectionError("ANT+ stopping")
                        node._event_cond.wait(0.2)
                raise TimeoutError("FE-C radio acknowledgment missing")
            await asyncio.to_thread(send_once)
