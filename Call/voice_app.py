import queue
import socket
import struct
import threading

import sounddevice as sd
from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes


# Both computers must use exactly the same key.
# This is a demonstration key; replace it with your own secret before use.
AES_KEY = b"12345678901234567890123456789012"

SAMPLE_RATE = 44100
CHANNELS = 1
BLOCK_SIZE = 441
HEADER_SIZE = 12
TAG_SIZE = 16
MAX_PACKET_SIZE = 2048


class FrameCipher:
    """Encrypts and authenticates each audio frame with AES-GCM."""

    def __init__(self, key):
        if len(key) not in (16, 24, 32):
            raise ValueError("AES key must be 16, 24, or 32 bytes.")

        self.key = key
        self.prefix = get_random_bytes(8)
        self.counter = 0
        self.received_sequences = {}

    def encrypt(self, audio_frame):
        if self.counter > 0xFFFFFFFF:
            raise RuntimeError("Frame counter exhausted. Restart the call.")

        # Unique 12-byte nonce: 8 random bytes + 4-byte frame counter.
        header = self.prefix + struct.pack("!I", self.counter)
        self.counter += 1

        cipher = AES.new(
            self.key, AES.MODE_GCM, nonce=header, mac_len=TAG_SIZE
        )
        cipher.update(header)
        encrypted, tag = cipher.encrypt_and_digest(audio_frame)

        # Packet = nonce/header + authentication tag + encrypted audio.
        return header + tag + encrypted

    def decrypt(self, packet):
        if len(packet) <= HEADER_SIZE + TAG_SIZE:
            return None

        header = packet[:HEADER_SIZE]
        prefix = header[:8]
        sequence = struct.unpack("!I", header[8:12])[0]

        # Reject our own packets and duplicate/old frames.
        if prefix == self.prefix:
            return None
        if sequence <= self.received_sequences.get(prefix, -1):
            return None

        tag = packet[HEADER_SIZE:HEADER_SIZE + TAG_SIZE]
        encrypted = packet[HEADER_SIZE + TAG_SIZE:]

        cipher = AES.new(
            self.key, AES.MODE_GCM, nonce=header, mac_len=TAG_SIZE
        )
        cipher.update(header)

        try:
            audio_frame = cipher.decrypt_and_verify(encrypted, tag)
        except ValueError:
            # Wrong key or modified/corrupted packet.
            return None

        self.received_sequences[prefix] = sequence
        return audio_frame


def _put_latest(audio_queue, frame):
    """Keep audio recent if the computer temporarily falls behind."""
    try:
        audio_queue.put_nowait(frame)
    except queue.Full:
        try:
            audio_queue.get_nowait()
        except queue.Empty:
            pass
        try:
            audio_queue.put_nowait(frame)
        except queue.Full:
            pass


def _read_exact(connection, byte_count, stopping):
    data = bytearray()

    while len(data) < byte_count and not stopping.is_set():
        try:
            part = connection.recv(byte_count - len(data))
        except socket.timeout:
            continue

        if not part:
            return None

        data.extend(part)

    if len(data) == byte_count:
        return bytes(data)
    return None


def run_voice_call(connection, stopping, on_status):
    """Run encrypted, full-duplex microphone and speaker audio."""
    outgoing_audio = queue.Queue(maxsize=12)
    incoming_audio = queue.Queue(maxsize=12)

    # Each side has its own nonce prefix and frame counter.
    cipher = FrameCipher(AES_KEY)

    def audio_callback(indata, outdata, _frames, _time_info, _status):
        _put_latest(outgoing_audio, bytes(indata))

        try:
            frame = incoming_audio.get_nowait()
        except queue.Empty:
            outdata[:] = bytes(len(outdata))
            return

        if len(frame) == len(outdata):
            outdata[:] = frame
        else:
            outdata[:] = bytes(len(outdata))

    def send_audio():
        while not stopping.is_set():
            try:
                frame = outgoing_audio.get(timeout=0.25)
            except queue.Empty:
                continue

            encrypted_packet = cipher.encrypt(frame)

            # TCP framing: 2-byte packet length followed by packet data.
            connection.sendall(
                struct.pack("!H", len(encrypted_packet)) + encrypted_packet
            )

    def receive_audio():
        while not stopping.is_set():
            size_data = _read_exact(connection, 2, stopping)

            if size_data is None:
                if not stopping.is_set():
                    on_status("The other computer disconnected.")
                    stopping.set()
                return

            packet_size = struct.unpack("!H", size_data)[0]
            if packet_size <= HEADER_SIZE + TAG_SIZE or packet_size > MAX_PACKET_SIZE:
                raise ValueError("Received an invalid audio packet.")

            packet = _read_exact(connection, packet_size, stopping)
            if packet is None:
                if not stopping.is_set():
                    on_status("The other computer disconnected.")
                    stopping.set()
                return

            audio_frame = cipher.decrypt(packet)
            if audio_frame is not None:
                _put_latest(incoming_audio, audio_frame)

    def run_worker(worker):
        try:
            worker()
        except (OSError, RuntimeError, ValueError) as error:
            if not stopping.is_set():
                on_status("Call error: " + str(error))
                stopping.set()

    audio = sd.RawStream(
        samplerate=SAMPLE_RATE,
        blocksize=BLOCK_SIZE,
        channels=CHANNELS,
        dtype="int16",
        latency="low",
        callback=audio_callback,
    )

    audio_started = False
    try:
        audio.start()
        audio_started = True

        workers = [
            threading.Thread(target=run_worker, args=(send_audio,), daemon=True),
            threading.Thread(target=run_worker, args=(receive_audio,), daemon=True),
        ]
        for worker in workers:
            worker.start()

        on_status("Connected. Speak normally; audio is encrypted both ways.")
        while not stopping.wait(0.1):
            pass

    finally:
        stopping.set()
        try:
            connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

        if audio_started:
            try:
                audio.stop()
            except Exception:
                pass
        audio.close()


def listen_for_call(port, stopping, on_status):
    """Wait for an incoming call on this computer."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("0.0.0.0", int(port)))
        server.listen(1)
        server.settimeout(0.5)

        on_status("Listening on port {}...".format(port))

        while not stopping.is_set():
            try:
                connection, address = server.accept()
            except socket.timeout:
                continue

            with connection:
                connection.settimeout(0.5)
                on_status("Call from {}. Connecting audio...".format(address[0]))
                run_voice_call(connection, stopping, on_status)
            return


def start_call(remote_ip, port, stopping, on_status):
    """Connect to another computer and start a full-duplex call."""
    with socket.create_connection((remote_ip, int(port)), timeout=10) as connection:
        connection.settimeout(0.5)

        if stopping.is_set():
            return

        on_status("Connected to {}. Starting audio...".format(remote_ip))
        run_voice_call(connection, stopping, on_status)
