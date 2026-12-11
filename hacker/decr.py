
import struct
import wave
from scapy.all import rdpcap, IP, TCP
from Crypto.Cipher import AES

# =====================================
# CONFIGURATION
# =====================================

PCAP_FILE = "voice_capture.pcapng"

SENDER_IP = "192.168.1.19"       # Change this
RECEIVER_IP = "192.168.1.76"     # Change this
PORT = 5000

# Your original 32-byte AES key
KEY = b"12345678901234567890123456789012"

SAMPLE_RATE = 44100


# =====================================
# TCP STREAM RECONSTRUCTION
# =====================================

def get_tcp_stream(packets, source, destination):

    chunks = []

    for packet in packets:

        if not packet.haslayer(IP) or not packet.haslayer(TCP):
            continue

        ip = packet[IP]
        tcp = packet[TCP]

        if ip.src != source or ip.dst != destination:
            continue

        if tcp.sport != PORT and tcp.dport != PORT:
            continue

        payload = bytes(tcp.payload)

        if payload:
            chunks.append((tcp.seq, payload))

    if not chunks:
        return b""

    chunks.sort(key=lambda x: x[0])

    stream = bytearray()
    base_seq = chunks[0][0]

    for seq, payload in chunks:

        offset = seq - base_seq

        if offset > len(stream):
            print("WARNING: TCP packet gap detected.")
            break

        overlap = max(0, len(stream) - offset)

        if overlap < len(payload):
            stream.extend(payload[overlap:])

    return bytes(stream)


# =====================================
# AES-GCM DECRYPTION
# =====================================


def decrypt_frames(stream):

    audio_data = bytearray()

    position = 0
    successful = 0
    failed = 0

    while position + 2 <= len(stream):

        frame_length = struct.unpack(
            "!H", stream[position:position + 2]
        )[0]

        position += 2

        if frame_length < 29:
            print("Invalid frame length:", frame_length)
            break

        if position + frame_length > len(stream):
            print("Incomplete final frame.")
            break

        packet = stream[position:position + frame_length]
        position += frame_length

        # Match the ORIGINAL voice_app.py format
        header = packet[:12]
        tag = packet[12:28]
        ciphertext = packet[28:]

        try:
            cipher = AES.new(
                KEY,
                AES.MODE_GCM,
                nonce=header,
                mac_len=16
            )

            # Header is authenticated as additional data
            cipher.update(header)

            decrypted = cipher.decrypt_and_verify(
                ciphertext,
                tag
            )

            audio_data.extend(decrypted)
            successful += 1

        except Exception:
            failed += 1

    print("\nDecryption results")
    print("------------------")
    print("Successful frames:", successful)
    print("Failed frames:", failed)
    print("Recovered bytes:", len(audio_data))

    return audio_data



# =====================================
# SAVE RECOVERED AUDIO
# =====================================

def save_audio(data, filename):

    if not data:
        print("No audio recovered.")
        return

    with wave.open(filename, "wb") as audio:

        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SAMPLE_RATE)
        audio.writeframes(data)

    print("Audio saved:", filename)


# =====================================
# MAIN
# =====================================

def main():

    print("Reading Wireshark capture...")

    packets = rdpcap(PCAP_FILE)

    print("Total packets:", len(packets))

    # Sender -> Receiver
    forward_stream = get_tcp_stream(
        packets,
        SENDER_IP,
        RECEIVER_IP
    )

    print("Sender-to-receiver TCP bytes:", len(forward_stream))

    forward_audio = decrypt_frames(forward_stream)

    save_audio(
        forward_audio,
        "recovered_sender_audio.wav"
    )

    # Receiver -> Sender
    reverse_stream = get_tcp_stream(
        packets,
        RECEIVER_IP,
        SENDER_IP
    )

    print("\nReceiver-to-sender TCP bytes:", len(reverse_stream))

    reverse_audio = decrypt_frames(reverse_stream)

    save_audio(
        reverse_audio,
        "recovered_receiver_audio.wav"
    )


if __name__ == "__main__":
    main()
