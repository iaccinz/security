
import socket
import threading
from pathlib import Path
from datetime import datetime

class AttackerRelay:

    def __init__(self, listen_port, receiver_ip, receiver_port, on_status):
        self.listen_port = int(listen_port)
        self.receiver_ip = receiver_ip
        self.receiver_port = int(receiver_port)
        self.on_status = on_status
        self.stopping = threading.Event()
        self.server = None

    def start(self):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("0.0.0.0", self.listen_port))
        self.server.listen(1)
        self.server.settimeout(1)

        self.on_status("Attacker waiting for sender...")

        while not self.stopping.is_set():
            try:
                client, address = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            self.on_status(f"Sender connected: {address[0]}")

            threading.Thread(
                target=self.handle,
                args=(client, address),
                daemon=True
            ).start()

    def handle(self, client, address):
        receiver = None

        try:
            receiver = socket.create_connection(
                (self.receiver_ip, self.receiver_port),
                timeout=10
            )

            filename = Path(__file__).with_name(
                "intercepted_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".bin"
            )

            total = 0

            with open(filename, "wb") as capture:
                while not self.stopping.is_set():
                    data = client.recv(4096)

                    if not data:
                        break

                    capture.write(data)
                    capture.flush()

                    receiver.sendall(data)
                    total += len(data)

            self.on_status(
                f"Forwarded {total} bytes. Capture: {filename.name}"
            )

        except Exception as e:
            self.on_status(f"Relay error: {e}")

        finally:
            client.close()
            if receiver:
                receiver.close()

    def stop(self):
        self.stopping.set()

        if self.server:
            self.server.close()
