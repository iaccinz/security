"""MITM lab dashboard (Windows).

Wi-Fi scanning uses Windows netsh. Password testing is deliberately an OFFLINE
simulation against a lab password entered by the operator; it never attempts
credentials against nearby access points. Packet capture uses Wireshark dumpcap
and records only traffic visible to this computer's network interface.
"""

import os
import re
import shutil
import subprocess
import threading
import time
import ctypes
import uuid
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime

try:
    from openpyxl import load_workbook
except ImportError:
    load_workbook = None


class MitmDashboard:
    def __init__(self, root):
        self.root = root
        self.root.title("MITM Security Lab")
        self.root.geometry("1050x760")
        self.root.minsize(900, 650)
        self.capture_process = None
        self.capture_file = None
        self.interfaces = []
        self.network_rows = []
        self._build_ui()
        self.refresh_interfaces()
        self.scan_networks()

    def _build_ui(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"))
        style.configure("Section.TLabelframe.Label", font=("Segoe UI", 10, "bold"))
        style.configure("Action.TButton", font=("Segoe UI", 10, "bold"), padding=7)

        outer = ttk.Frame(self.root, padding=14)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="MITM SECURITY LAB", style="Title.TLabel").pack(anchor="w")
        ttk.Label(outer, text="Wi-Fi discovery • controlled password demonstration • packet capture",
                  foreground="#555").pack(anchor="w", pady=(2, 12))

        # Wi-Fi discovery
        wifi = ttk.LabelFrame(outer, text="1. Nearby Wi-Fi networks", style="Section.TLabelframe", padding=10)
        wifi.pack(fill="both", expand=True, pady=(0, 10))
        top = ttk.Frame(wifi); top.pack(fill="x")
        ttk.Button(top, text="Refresh networks", command=self.scan_networks).pack(side="left")
        self.wifi_status = ttk.Label(top, text="Ready")
        self.wifi_status.pack(side="left", padx=12)
        cols = ("ssid", "security", "signal", "radio")
        self.network_tree = ttk.Treeview(wifi, columns=cols, show="headings", height=6)
        for col, title, width in [("ssid", "Network name (SSID)", 360), ("security", "Security", 180),
                                  ("signal", "Signal", 120), ("radio", "Radio type", 180)]:
            self.network_tree.heading(col, text=title); self.network_tree.column(col, width=width, anchor="w")
        self.network_tree.pack(fill="both", expand=True, pady=(8, 0))

        # Offline demonstration
        demo = ttk.LabelFrame(outer, text="2. Password dataset demonstration (offline simulation)",
                              style="Section.TLabelframe", padding=10)
        demo.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(demo); row.pack(fill="x")
        ttk.Label(row, text="Excel dataset:").pack(side="left")
        self.dataset_var = tk.StringVar(value="")
        ttk.Entry(row, textvariable=self.dataset_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(row, text="Browse", command=self.choose_dataset).pack(side="left")
        row2 = ttk.Frame(demo); row2.pack(fill="x", pady=(8, 0))
        ttk.Label(row2, text="Known lab password for simulation:").pack(side="left")
        self.lab_password = tk.StringVar()
        ttk.Entry(row2, textvariable=self.lab_password, show="•", width=28).pack(side="left", padx=6)
        ttk.Button(row2, text="HACK WIFI (DEMO)", style="Action.TButton", command=self.run_password_demo).pack(side="left", padx=6)
        self.demo_status = ttk.Label(demo, text="No simulation run yet", foreground="#555")
        self.demo_status.pack(anchor="w", pady=(7, 0))

        # Traffic capture
        cap = ttk.LabelFrame(outer, text="3. Voice-call packet capture", style="Section.TLabelframe", padding=10)
        cap.pack(fill="x", pady=(0, 10))
        r1 = ttk.Frame(cap); r1.pack(fill="x")
        ttk.Label(r1, text="Sender IP:").pack(side="left")
        self.sender_ip = tk.StringVar()
        ttk.Entry(r1, textvariable=self.sender_ip, width=18).pack(side="left", padx=(5, 14))
        ttk.Label(r1, text="Receiver IP:").pack(side="left")
        self.receiver_ip = tk.StringVar()
        ttk.Entry(r1, textvariable=self.receiver_ip, width=18).pack(side="left", padx=(5, 14))
        ttk.Label(r1, text="TCP port:").pack(side="left")
        self.port = tk.StringVar(value="5000")
        ttk.Entry(r1, textvariable=self.port, width=8).pack(side="left", padx=5)
        r2 = ttk.Frame(cap); r2.pack(fill="x", pady=(8, 0))
        ttk.Label(r2, text="Capture interface:").pack(side="left")
        self.interface_var = tk.StringVar()
        self.interface_combo = ttk.Combobox(r2, textvariable=self.interface_var, state="readonly", width=65)
        self.interface_combo.pack(side="left", padx=6)
        ttk.Button(r2, text="Refresh interfaces", command=self.refresh_interfaces).pack(side="left")
        r3 = ttk.Frame(cap); r3.pack(fill="x", pady=(8, 0))
        ttk.Button(r3, text="START CAPTURE", style="Action.TButton", command=self.start_capture).pack(side="left")
        ttk.Button(r3, text="STOP & SAVE", style="Action.TButton", command=self.stop_capture).pack(side="left", padx=8)
        self.capture_status = ttk.Label(r3, text="Capture stopped", foreground="#555")
        self.capture_status.pack(side="left", padx=10)
        ttk.Label(cap, text="Captures only packets visible to this laptop. Being on the same Wi-Fi does not guarantee visibility of other devices' unicast traffic.",
                  foreground="#8a4b08", wraplength=950).pack(anchor="w", pady=(8, 0))

        # Log
        log_frame = ttk.LabelFrame(outer, text="Activity log", style="Section.TLabelframe", padding=8)
        log_frame.pack(fill="both", expand=True)
        self.log = tk.Text(log_frame, height=8, wrap="word", state="disabled", font=("Consolas", 9))
        self.log.pack(fill="both", expand=True)
        self.write_log("MITM lab dashboard ready.")
        self.write_log("For traffic from two other laptops, configure an authorized mirrored port / monitor mode / bridge as supported by your lab equipment.")

    def write_log(self, message):
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", f"[{stamp}] {message}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    @staticmethod
    def _request_fresh_wifi_scan():
        """Ask Windows WLAN AutoConfig to scan before reading cached results."""
        # Get the Wi-Fi interface GUID reported by Windows.
        info = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"], capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=10
        )
        match = re.search(r"GUID\s*:\s*([0-9a-fA-F-]{36})", info.stdout)
        if not match:
            return "Could not identify the Wi-Fi adapter; showing the latest Windows scan results."

        class GUID(ctypes.Structure):
            _fields_ = [("Data", ctypes.c_ubyte * 16)]

        guid = GUID()
        raw_guid = uuid.UUID(match.group(1)).bytes_le
        ctypes.memmove(ctypes.byref(guid), raw_guid, 16)
        wlan = ctypes.WinDLL("wlanapi.dll")
        wlan.WlanOpenHandle.argtypes = [ctypes.c_uint, ctypes.c_void_p,
                                        ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_void_p)]
        wlan.WlanOpenHandle.restype = ctypes.c_uint
        wlan.WlanScan.argtypes = [ctypes.c_void_p, ctypes.POINTER(GUID),
                                  ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        wlan.WlanScan.restype = ctypes.c_uint
        wlan.WlanCloseHandle.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        wlan.WlanCloseHandle.restype = ctypes.c_uint
        client = ctypes.c_void_p()
        negotiated = ctypes.c_uint()
        result = wlan.WlanOpenHandle(2, None, ctypes.byref(negotiated), ctypes.byref(client))
        if result != 0:
            return f"Windows scan request unavailable (code {result}); showing cached results."
        try:
            scan_result = wlan.WlanScan(client, ctypes.byref(guid), None, None, None)
            if scan_result != 0:
                return f"Windows could not start a fresh scan (code {scan_result}); showing cached results."
            time.sleep(4)  # WLAN scan completes asynchronously.
            return "Fresh Wi-Fi scan requested."
        finally:
            wlan.WlanCloseHandle(client, None)

    def scan_networks(self):
        self.wifi_status.config(text="Scanning nearby networks…")
        for item in self.network_tree.get_children():
            self.network_tree.delete(item)

        def worker():
            try:
                scan_note = self._request_fresh_wifi_scan()
                result = subprocess.run(
                    ["netsh", "wlan", "show", "networks", "mode=bssid"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15
                )
                output = result.stdout or result.stderr
                rows = []
                ssid = security = signal = radio = ""
                for line in output.splitlines():
                    value = line.strip()
                    match = re.match(r"SSID\s+\d+\s*:\s*(.*)", value)
                    if match:
                        if ssid:
                            rows.append((ssid, security, signal, radio))
                        ssid = match.group(1).strip() or "<hidden>"
                        security = signal = radio = ""
                    elif value.lower().startswith("authentication"):
                        security = value.split(":", 1)[-1].strip()
                    elif value.lower().startswith("signal"):
                        signal = value.split(":", 1)[-1].strip()
                    elif value.lower().startswith("radio type"):
                        radio = value.split(":", 1)[-1].strip()
                if ssid:
                    rows.append((ssid, security, signal, radio))
                self.root.after(0, lambda: self._show_networks(rows, result.returncode, scan_note))
            except Exception as error:
                message = str(error)
                self.root.after(0, lambda message=message: self.wifi_status.config(text=f"Scan error: {message}"))

        threading.Thread(target=worker, daemon=True).start()

    def _show_networks(self, rows, code, scan_note=""):
        self.network_rows = rows
        for row in rows:
            self.network_tree.insert("", "end", values=row)
        if code == 0:
            self.wifi_status.config(text=f"Found {len(rows)} network(s)")
        else:
            self.wifi_status.config(text="Windows could not return Wi-Fi results")
        self.write_log(scan_note)
        self.write_log(f"Wi-Fi scan completed: {len(rows)} network(s) found.")
        if not rows:
            self.write_log("If Windows Wi-Fi settings show networks but this list is empty, check WLAN AutoConfig and adapter permissions.")

    def choose_dataset(self):
        path = filedialog.askopenfilename(title="Select password dataset", filetypes=[("Excel files", "*.xlsx *.xlsm"), ("All files", "*.*")])
        if path: self.dataset_var.set(path)

    def run_password_demo(self):
        path, target = self.dataset_var.get().strip(), self.lab_password.get()
        if not path or not os.path.isfile(path):
            messagebox.showwarning("Dataset required", "Choose an Excel dataset first."); return
        if not target:
            messagebox.showwarning("Lab password required", "Enter the known lab password for the offline simulation."); return
        if load_workbook is None:
            messagebox.showerror("Missing dependency", "Install openpyxl: python -m pip install openpyxl"); return
        try:
            wb = load_workbook(path, read_only=True, data_only=True)
            ws = wb.active
            candidates = [str(row[0]).strip() for row in ws.iter_rows(min_col=1, max_col=1, values_only=True) if row[0] is not None]
            wb.close()
            found = target in candidates
            self.demo_status.config(text=f"Simulation complete: {len(candidates)} entries checked. " + ("Lab password matched." if found else "No match in dataset."))
            self.write_log(f"OFFLINE DEMO only: checked {len(candidates)} dataset entries; match={'yes' if found else 'no'}. No Wi-Fi authentication attempts were made.")
        except Exception as e:
            messagebox.showerror("Dataset error", str(e))

    def refresh_interfaces(self):
        dumpcap = shutil.which("dumpcap")
        if not dumpcap:
            self.interface_combo["values"] = []
            self.interface_var.set("")
            self.write_log("dumpcap not found. Install Wireshark with Npcap and ensure dumpcap is on PATH.")
            return
        try:
            p = subprocess.run([dumpcap, "-D"], capture_output=True, text=True, timeout=10)
            entries = []
            for line in p.stdout.splitlines():
                m = re.match(r"\s*(\d+)\.\s+(.*)", line)
                if m: entries.append((m.group(1), m.group(2)))
            self.interfaces = entries
            values = [f"{i} - {name}" for i, name in entries]
            self.interface_combo["values"] = values
            if values: self.interface_var.set(values[0])
            self.write_log(f"Loaded {len(values)} capture interface(s).")
        except Exception as e:
            self.write_log(f"Could not list capture interfaces: {e}")

    def start_capture(self):
        if self.capture_process and self.capture_process.poll() is None:
            messagebox.showinfo("Capture active", "A capture is already running."); return
        sender, receiver, port = self.sender_ip.get().strip(), self.receiver_ip.get().strip(), self.port.get().strip()
        selected = self.interface_var.get().strip()
        if not sender or not receiver or not selected:
            messagebox.showwarning("Missing information", "Enter both IP addresses and select a capture interface."); return
        if not port.isdigit() or not (1 <= int(port) <= 65535):
            messagebox.showwarning("Invalid port", "Enter a valid TCP port."); return
        try:
            import ipaddress
            ipaddress.ip_address(sender); ipaddress.ip_address(receiver)
        except ValueError:
            messagebox.showwarning("Invalid IP", "Enter valid sender and receiver IPv4/IPv6 addresses."); return
        dumpcap = shutil.which("dumpcap")
        if not dumpcap:
            messagebox.showerror("dumpcap missing", "Install Wireshark with Npcap and add dumpcap to PATH."); return
        interface_id = selected.split(" - ", 1)[0]
        out = filedialog.asksaveasfilename(defaultextension=".pcapng", initialfile="voice_capture.pcapng", filetypes=[("Wireshark capture", "*.pcapng")])
        if not out: return
        # Capture the two endpoint conversation on the voice application's TCP port.
        capture_filter = f"host {sender} and host {receiver} and tcp port {port}"
        cmd = [dumpcap, "-i", interface_id, "-f", capture_filter, "-w", out]
        try:
            self.capture_process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            self.capture_file = out
            self.capture_status.config(text="Capture running", foreground="green")
            self.write_log(f"Capture started on interface {interface_id}; filter: {capture_filter}")
        except Exception as e:
            messagebox.showerror("Capture failed", str(e))

    def stop_capture(self):
        proc = self.capture_process
        if not proc or proc.poll() is not None:
            self.capture_status.config(text="Capture stopped", foreground="#555")
            self.write_log("No active capture.")
            return
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill()
        self.capture_status.config(text="Capture saved", foreground="green")
        self.write_log(f"Capture stopped. File: {self.capture_file}")
        messagebox.showinfo("Capture saved", f"Saved capture:\n{self.capture_file}\n\nThis file contains only packets visible to the selected interface.")

    def close(self):
        if self.capture_process and self.capture_process.poll() is None:
            self.capture_process.terminate()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = MitmDashboard(root)
    root.protocol("WM_DELETE_WINDOW", app.close)
    root.mainloop()
