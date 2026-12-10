import socket

from voice_stream import run_voice_stream


def get_ip_port(ip, port, key, stopping, on_status):
    connection = socket.create_connection((ip, int(port)), timeout=10)
    try:
        connection.settimeout(0.5)
        if stopping.is_set():
            return
        on_status("Connected to receiver. Starting live audio...")
        run_voice_stream(connection, key, stopping, on_status)
    finally:
        connection.close()
    