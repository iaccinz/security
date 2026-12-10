
import tkinter as tk
from tkinter import messagebox
import threading

from attacker import AttackerRelay

relay = None

window = tk.Tk()
window.title("Attacker - MITM Lab")
window.geometry("400x420")

tk.Label(
    window,
    text="MITM Attack Demonstration",
    font=("Arial", 17, "bold")
).pack(pady=20)

tk.Label(window, text="Attacker Listening Port").pack()
listen_entry = tk.Entry(window)
listen_entry.insert(0, "6000")
listen_entry.pack(pady=5)

tk.Label(window, text="Receiver IP").pack()
receiver_ip_entry = tk.Entry(window)
receiver_ip_entry.insert(0, "127.0.0.1")
receiver_ip_entry.pack(pady=5)

tk.Label(window, text="Receiver Port").pack()
receiver_port_entry = tk.Entry(window)
receiver_port_entry.insert(0, "5000")
receiver_port_entry.pack(pady=5)

status_label = tk.Label(
    window,
    text="Status: Stopped",
    fg="red",
    wraplength=350
)
status_label.pack(pady=20)


def update_status(message):
    window.after(
        0,
        lambda: status_label.config(
            text="Status: " + message,
            fg="green"
        )
    )


def start_relay():
    global relay

    try:
        relay = AttackerRelay(
            listen_entry.get(),
            receiver_ip_entry.get(),
            receiver_port_entry.get(),
            update_status
        )

        threading.Thread(
            target=relay.start,
            daemon=True
        ).start()

    except Exception as e:
        messagebox.showerror("Error", str(e))


def stop_relay():
    global relay

    if relay:
        relay.stop()
        relay = None

    status_label.config(text="Status: Stopped", fg="red")


tk.Button(
    window,
    text="Start Interception",
    command=start_relay,
    bg="green",
    fg="white"
).pack(pady=5)

tk.Button(
    window,
    text="Stop Interception",
    command=stop_relay
).pack(pady=5)

window.mainloop()
