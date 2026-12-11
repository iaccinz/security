import threading
import tkinter as tk
from tkinter import messagebox

import sounddevice as sd

from voice_app import listen_for_call, start_call


class VoiceCallGUI:
    def __init__(self, window):
        self.window = window
        self.window.title("AES Encrypted Voice Call")
        self.window.geometry("390x340")
        self.window.resizable(False, False)

        self.stopping = threading.Event()
        self.closing = False
        self.busy = False

        tk.Label(
            window, text="Encrypted Voice Call",
            font=("Arial", 19, "bold")
        ).pack(pady=(18, 14))

        tk.Label(window, text="Other computer's IP address").pack()
        self.remote_ip = tk.Entry(window, width=28)
        self.remote_ip.insert(0, "127.0.0.1")
        self.remote_ip.pack(pady=(3, 10))

        tk.Label(window, text="Port").pack()
        self.port = tk.Entry(window, width=12)
        self.port.insert(0, "5000")
        self.port.pack(pady=(3, 14))

        self.listen_button = tk.Button(
            window, text="Listen", width=22,
            command=self.listen
        )
        self.listen_button.pack(pady=4)

        self.call_button = tk.Button(
            window, text="Start Call", width=22,
            command=self.call
        )
        self.call_button.pack(pady=4)

        self.end_button = tk.Button(
            window, text="End Call", width=22,
            command=self.end_call, state="disabled"
        )
        self.end_button.pack(pady=4)

        self.status = tk.Label(
            window, text="Status: Ready",
            wraplength=350, justify="center"
        )
        self.status.pack(pady=(15, 5))

        tk.Label(
            window,
            text="Two-way AES-GCM audio • Headphones recommended",
            fg="#555"
        ).pack(pady=4)

        self.window.protocol("WM_DELETE_WINDOW", self.close)

    def report_status(self, message):
        if not self.closing:
            self.window.after(
                0, lambda: self.status.config(text="Status: " + message)
            )

    def get_port(self):
        try:
            port = int(self.port.get().strip())
            if not 1 <= port <= 65535:
                raise ValueError
            return port
        except ValueError:
            messagebox.showerror(
                "Invalid port", "Enter a port between 1 and 65535."
            )
            return None

    def begin(self, task, args):
        if self.busy:
            return

        self.stopping.clear()
        self.busy = True
        self.listen_button.config(state="disabled")
        self.call_button.config(state="disabled")
        self.end_button.config(state="normal")
        self.status.config(text="Status: Starting...")

        threading.Thread(
            target=self.run_task, args=(task, args), daemon=True
        ).start()

    def listen(self):
        port = self.get_port()
        if port is not None:
            self.begin(listen_for_call, (port,))

    def call(self):
        remote_ip = self.remote_ip.get().strip()
        if not remote_ip:
            messagebox.showerror(
                "Missing IP", "Enter the other computer's IP address."
            )
            return

        port = self.get_port()
        if port is not None:
            self.begin(start_call, (remote_ip, port))

    def run_task(self, task, args):
        try:
            task(*args, self.stopping, self.report_status)
        except (OSError, RuntimeError, ValueError, sd.PortAudioError) as error:
            self.report_status("Could not start: " + str(error))
        finally:
            if not self.closing:
                self.window.after(0, self.task_finished)

    def end_call(self):
        self.stopping.set()
        self.end_button.config(state="disabled")
        self.status.config(text="Status: Ending call...")

    def task_finished(self):
        self.busy = False
        self.listen_button.config(state="normal")
        self.call_button.config(state="normal")
        self.end_button.config(state="disabled")

        if self.status.cget("text") == "Status: Ending call...":
            self.status.config(text="Status: Call ended")

    def close(self):
        self.closing = True
        self.stopping.set()
        self.window.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = VoiceCallGUI(root)
    root.mainloop()
