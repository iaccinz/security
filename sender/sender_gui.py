import threading
import tkinter as tk
from tkinter import messagebox

import sounddevice as sd

from sender import get_ip_port

KEY = b"12345678901234567890123456789012"


class VoiceSender:
    def __init__(self, window):
        self.window = window
        self.window.title("Live Voice Sender")
        self.window.geometry("360x300")
        self.stopping = threading.Event()
        self.closing = False

        tk.Label(window, text="Live Voice Call", font=("Arial", 20, "bold")).pack(pady=18)
        tk.Label(window, text="Receiver IP address").pack()
        self.ip = tk.Entry(window)
        self.ip.insert(0, "127.0.0.1")
        self.ip.pack()

        tk.Label(window, text="Port").pack(pady=(10, 0))
        self.port = tk.Entry(window)
        self.port.insert(0, "5000")
        self.port.pack()

        self.start_btn = tk.Button(window, text="Start Live Call", command=self.start_call)
        self.start_btn.pack(pady=(18, 8))
        self.stop_btn = tk.Button(window, text="Stop Call", command=self.stop_call, state="disabled")
        self.stop_btn.pack()
        self.status = tk.Label(window, text="Status: Ready")
        self.status.pack(pady=14)
        tk.Label(window, text="Two-way encrypted audio · Use headphones", fg="#555").pack()

        self.window.protocol("WM_DELETE_WINDOW", self.close)

    def report_status(self, message):
        if not self.closing:
            self.window.after(0, lambda: self.status.config(text="Status: " + message))

    def start_call(self):
        ip = self.ip.get().strip()
        try:
            port = int(self.port.get())
            if not ip or not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid connection", "Enter a receiver IP address and a port from 1 to 65535.")
            return

        self.stopping.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.status.config(text="Status: Connecting...")
        threading.Thread(
            target=self.run_call, args=(ip, port), daemon=True
        ).start()

    def run_call(self, ip, port):
        try:
            get_ip_port(ip, port, KEY, self.stopping, self.report_status)
        except (OSError, RuntimeError, ValueError, sd.PortAudioError) as error:
            self.report_status("Could not start live audio: " + str(error))
        finally:
            if not self.closing:
                self.window.after(0, self.call_finished)

    def stop_call(self):
        self.stopping.set()
        self.stop_btn.config(state="disabled")
        self.status.config(text="Status: Stopping call...")

    def call_finished(self):
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        if self.stopping.is_set() and self.status.cget("text") == "Status: Stopping call...":
            self.status.config(text="Status: Call stopped")

    def close(self):
        self.closing = True
        self.stopping.set()
        self.window.destroy()


window = tk.Tk()
app = VoiceSender(window)
window.mainloop()
