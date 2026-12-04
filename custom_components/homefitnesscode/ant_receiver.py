"""Opt-in shared ANT+ receive-only scanner. USB operations run off the HA loop."""
import asyncio
import logging
import threading
import time

from .ant_hr import HeartRateReceiver
from .ant_fec import extended_identity, decode_fec

_LOGGER = logging.getLogger(__name__)


class AntReceiver:
    def __init__(self, loop, on_sample):
        self.loop = loop
        self.on_sample = on_sample
        self.stop_event = threading.Event()
        self.thread = None
        self.node = None
        self._stop_lock = threading.Lock()
        self._ready = threading.Event()
        self.decoders = {}
        self.status = "idle"

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self._ready.clear()
        self.thread = threading.Thread(target=self._run, name="itc-ant", daemon=True)
        self.thread.start()

    def _packet(self, data):
        if self.stop_event.is_set():
            return
        packet = bytes(data)
        identity = extended_identity(packet)
        if identity is None:
            return
        payload = packet[:8]
        if identity not in self.decoders and len(self.decoders) >= 64:
            return
        sample = (self.decoders.setdefault(identity, HeartRateReceiver()).decode(payload, time.monotonic())
                  if identity[1] == 120 else decode_fec(payload))
        if identity[1] == 17:
            self.decoders.setdefault(identity, None)
        if sample is not None:
            self.loop.call_soon_threadsafe(self.on_sample, identity, sample)

    def _run(self):
        node = None
        try:
            from openant.easy.node import Node
            from openant.easy.channel import Channel
            from openant.devices import ANTPLUS_NETWORK_KEY
            self.status = "opening"
            node = Node()
            self.node = node
            node.set_network_key(0, ANTPLUS_NETWORK_KEY)
            channel = node.new_channel(Channel.Type.UNIDIRECTIONAL_RECEIVE_ONLY, 0)
            channel.on_broadcast_data = self._packet
            channel.set_id(0, 0, 0)
            channel.set_rf_freq(57)
            channel.enable_extended_messages(1)
            channel.open_rx_scan_mode()
            self._ready.set()
            self.status = "receiving"
            if not self.stop_event.is_set():
                node.start()
        except Exception as err:
            self.status = f"error: {type(err).__name__}: {err}"
            _LOGGER.exception("ANT+ receiver failed")
        finally:
            if node is not None:
                try:
                    self._stop_node(node)
                except Exception:
                    _LOGGER.exception("ANT+ receiver cleanup failed")
            self.node = None
            if not self.status.startswith("error:"):
                self.status = "stopped"

    def _stop_node(self, node):
        with self._stop_lock:
            node.stop()

    async def stop(self):
        self.stop_event.set()
        node = self.node
        if node is not None and self._ready.is_set():
            try:
                await asyncio.wait_for(asyncio.to_thread(self._stop_node, node), 10)
            except Exception:
                _LOGGER.exception("ANT+ stop did not complete")
                self.status = "error: USB stop failed"
        if self.thread is not None:
            await asyncio.to_thread(self.thread.join, 10)
            if self.thread.is_alive():
                self.status = "error: receiver thread did not exit"
