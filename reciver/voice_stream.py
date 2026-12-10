import queue
import socket
import struct
import threading

import sounddevice as sd
from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes

SAMPLE_RATE = 44100
CHANNELS = 1
BLOCKSIZE = 441
MAX_PACKET_SIZE = 2048
HEADER_SIZE = 12
TAG_SIZE = 16


class FrameCipher:
    def __init__(self, key):
        self.key = key
        self.prefix = get_random_bytes(8)
        self.counter = 0
        self.last_received = {}

    def encrypt(self, frame):
        if self.counter > 0xFFFFFFFF:
            raise RuntimeError("Audio frame counter exhausted; restart the call.")
        header = self.prefix + struct.pack("!I", self.counter)
        self.counter += 1
        cipher = AES.new(self.key, AES.MODE_GCM, nonce=header, mac_len=TAG_SIZE)
        cipher.update(header)
        ciphertext, tag = cipher.encrypt_and_digest(frame)
        return header + tag + ciphertext

    def decrypt(self, packet):
        if len(packet) <= HEADER_SIZE + TAG_SIZE:
            return None
        header = packet[:HEADER_SIZE]
        prefix = header[:8]
        sequence = struct.unpack("!I", header[8:])[0]
        if prefix == self.prefix or sequence <= self.last_received.get(prefix, -1):
            return None
        tag = packet[HEADER_SIZE:HEADER_SIZE + TAG_SIZE]
        ciphertext = packet[HEADER_SIZE + TAG_SIZE:]
        cipher = AES.new(self.key, AES.MODE_GCM, nonce=header, mac_len=TAG_SIZE)
        cipher.update(header)
        try:
            frame = cipher.decrypt_and_verify(ciphertext, tag)
        except ValueError:
            return None
        self.last_received[prefix] = sequence
        return frame


def _put_latest(target, payload):
    try:
        target.put_nowait(payload)
    except queue.Full:
        try:
            target.get_nowait()
        except queue.Empty:
            pass
        try:
            target.put_nowait(payload)
        except queue.Full:
            pass


def _read_exact(connection, amount, stopping):
    data = bytearray()
    while len(data) < amount and not stopping.is_set():
        try:
            part = connection.recv(amount - len(data))
        except socket.timeout:
            continue
        if not part:
            return None
        data.extend(part)
    return bytes(data) if len(data) == amount else None


def run_voice_stream(connection, key, stopping, on_status):
    capture = queue.Queue(maxsize=12)
    playback = queue.Queue(maxsize=12)
    cipher = FrameCipher(key)

    def audio_callback(indata, outdata, _frames, _time_info, _status):
        _put_latest(capture, bytes(indata))
        outdata[:] = bytes(len(outdata))
        try:
            frame = playback.get_nowait()
        except queue.Empty:
            return
        if len(frame) == len(outdata):
            outdata[:] = frame

    def send_audio():
        while not stopping.is_set():
            try:
                frame = capture.get(timeout=0.25)
            except queue.Empty:
                continue
            packet = cipher.encrypt(frame)
            connection.sendall(struct.pack("!H", len(packet)) + packet)

    def receive_audio():
        while not stopping.is_set():
            size_data = _read_exact(connection, 2, stopping)
            if size_data is None:
                if not stopping.is_set():
                    on_status("Peer disconnected.")
                    stopping.set()
                return
            size = struct.unpack("!H", size_data)[0]
            if size <= HEADER_SIZE + TAG_SIZE or size > MAX_PACKET_SIZE:
                raise ValueError("Received an invalid audio frame.")
            packet = _read_exact(connection, size, stopping)
            if packet is None:
                if not stopping.is_set():
                    on_status("Peer disconnected.")
                    stopping.set()
                return
            frame = cipher.decrypt(packet)
            if frame is not None:
                _put_latest(playback, frame)

    def guarded(worker):
        try:
            worker()
        except (OSError, RuntimeError, ValueError) as error:
            if not stopping.is_set():
                on_status("Audio stream error: " + str(error))
                stopping.set()

    settings = {
        "samplerate": SAMPLE_RATE,
        "blocksize": BLOCKSIZE,
        "channels": CHANNELS,
        "dtype": "int16",
        "latency": "low",
        "callback": audio_callback,
    }
    audio = sd.RawStream(**settings)
    started = False
    try:
        audio.start()
        started = True
        workers = [
            threading.Thread(target=guarded, args=(send_audio,), daemon=True),
            threading.Thread(target=guarded, args=(receive_audio,), daemon=True),
        ]
        for worker in workers:
            worker.start()
        on_status("Live two-way voice connected. Speak into your microphone.")
        while not stopping.wait(0.1):
            pass
    finally:
        stopping.set()
        try:
            connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        if started:
            audio.stop()
        audio.close()
