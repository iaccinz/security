import socket

from voice_stream import run_voice_stream


def get_ip_port(port, allowed_ip, key, stopping, on_status):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("0.0.0.0", int(port)))
        server.listen(1)
        server.settimeout(0.5)
        on_status("Listening for the sender...")

        while not stopping.is_set():
            try:
                connection, address = server.accept()
            except socket.timeout:
                continue
            if address[0] != allowed_ip:
                on_status("Rejected connection from unauthorized IP: " + address[0])
                connection.close()
                continue

            try:
                connection.settimeout(0.5)
                on_status("Sender connected. Starting live audio...")
                run_voice_stream(connection, key, stopping, on_status)
            finally:
                connection.close()
            return
