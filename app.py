import json
import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
import urllib.parse
import urllib.request
from pathlib import Path
from zeroconf import ServiceBrowser, ServiceListener, Zeroconf

AUDIO_PORT = 50005
CONTROL_PORT = 50006
SAMPLE_RATE = 48000
CHUNK_BYTES = 4096  # 1024 stereo Int16 frames (~21.3 ms)
EQ_PRESETS = ["Flat", "Bass Boost", "Vocal", "Warm", "Treble"]


class StereoIMAAdpcmEncoder:
    INDEX_TABLE = [
        -1, -1, -1, -1, 2, 4, 6, 8,
        -1, -1, -1, -1, 2, 4, 6, 8,
    ]
    STEP_TABLE = [
        7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
        19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
        50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
        130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
        337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
        876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
        2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
        5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
        15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
    ]

    def __init__(self):
        self.reset()

    def reset(self):
        self.pred_l = 0
        self.idx_l = 0
        self.pred_r = 0
        self.idx_r = 0

    def _encode_sample(self, sample, pred, idx):
        step = self.STEP_TABLE[idx]
        diff = sample - pred
        nibble = 0
        if diff < 0:
            nibble = 8
            diff = -diff

        delta = step >> 3
        if diff >= step:
            nibble |= 4
            diff -= step
            delta += step
        step >>= 1
        if diff >= step:
            nibble |= 2
            diff -= step
            delta += step
        step >>= 1
        if diff >= step:
            nibble |= 1
            delta += step

        pred = pred - delta if (nibble & 8) else pred + delta
        if pred > 32767:
            pred = 32767
        elif pred < -32768:
            pred = -32768

        idx += self.INDEX_TABLE[nibble & 0x0F]
        if idx < 0:
            idx = 0
        elif idx > 88:
            idx = 88
        return nibble & 0x0F, pred, idx

    def encode_bytes(self, pcm_bytes: bytes) -> bytes:
        frames = len(pcm_bytes) // 4
        out = bytearray(frames)
        pred_l, idx_l = self.pred_l, self.idx_l
        pred_r, idx_r = self.pred_r, self.idx_r
        mv = memoryview(pcm_bytes)

        for i in range(frames):
            base = i * 4
            l = int.from_bytes(mv[base:base + 2], "little", signed=True)
            r = int.from_bytes(mv[base + 2:base + 4], "little", signed=True)
            nl, pred_l, idx_l = self._encode_sample(l, pred_l, idx_l)
            nr, pred_r, idx_r = self._encode_sample(r, pred_r, idx_r)
            out[i] = (nr << 4) | nl

        self.pred_l, self.idx_l = pred_l, idx_l
        self.pred_r, self.idx_r = pred_r, idx_r
        return bytes(out)


class TargetSenderWorker(threading.Thread):
    def __init__(self, ip, port, compressed, stop_event, status_cb):
        super().__init__(daemon=True)
        self.ip = ip
        self.port = port
        self.compressed = compressed
        self.stop_event = stop_event
        self.status_cb = status_cb
        self.q = queue.Queue(maxsize=12)

    def push_pcm(self, data: bytes):
        if self.q.full():
            try:
                self.q.get_nowait()
            except queue.Empty:
                pass
        try:
            self.q.put_nowait(data)
        except queue.Full:
            pass

    def run(self):
        encoder = StereoIMAAdpcmEncoder()
        while not self.stop_event.is_set():
            sock = None
            try:
                self.status_cb(f"Menghubungkan ke {self.ip}:{self.port}...", "#F59E0B")
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.settimeout(4.0)
                sock.connect((self.ip, self.port))
                sock.settimeout(None)

                encoder.reset()
                sock.sendall(b"ADP1" if self.compressed else b"PCM1")
                mode = "ADPCM 4:1" if self.compressed else "PCM Lossless"
                self.status_cb(f"Streaming ({mode}) ke {self.ip}", "#22C55E")

                while not self.stop_event.is_set():
                    try:
                        chunk = self.q.get(timeout=0.4)
                    except queue.Empty:
                        continue
                    payload = encoder.encode_bytes(chunk) if self.compressed else chunk
                    sock.sendall(payload)
            except Exception:
                if not self.stop_event.is_set():
                    self.status_cb(f"Menyambung ulang ke {self.ip}...", "#F59E0B")
                    time.sleep(2.0)
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except Exception:
                        pass


def build_capture_command():
    if shutil.which("parec"):
        return [
            "parec",
            "--format=s16le",
            f"--rate={SAMPLE_RATE}",
            "--channels=2",
            "--latency-msec=20",
            "--device=@DEFAULT_MONITOR@",
        ]
    if shutil.which("pw-record"):
        return [
            "pw-record",
            "--format=s16",
            f"--rate={SAMPLE_RATE}",
            "--channels=2",
            "--target=@DEFAULT_AUDIO_SINK@",
            "-",
        ]
    return None


class DiscoveryListener(ServiceListener):
    def __init__(self, on_change):
        self.on_change = on_change
        self.devices = {}

    def add_service(self, zc, type_, name):
        info = zc.get_service_info(type_, name)
        if info and info.addresses:
            ip = socket.inet_ntoa(info.addresses[0])
            clean_name = name.replace("._listenerspeaker._tcp.local.", "")
            self.devices[ip] = (clean_name, ip, info.port)
            self.on_change(list(self.devices.values()))

    def remove_service(self, zc, type_, name):
        clean_name = name.replace("._listenerspeaker._tcp.local.", "")
        for ip in list(self.devices.keys()):
            if self.devices[ip][0] == clean_name:
                del self.devices[ip]
        self.on_change(list(self.devices.values()))

    def update_service(self, zc, type_, name):
        self.add_service(zc, type_, name)


class ListenerSenderApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Listener Sender — Linux (v2.1)")
        self.root.geometry("460x660")
        self.root.minsize(420, 620)
        self.root.configure(bg="#0A0C12")

        self.config_path = Path.home() / ".config" / "listener-sender" / "config.json"
        self.config = self.load_config()

        self.is_streaming = False
        self.stop_event = threading.Event()
        self.capture_proc = None
        self.workers = []
        self.discovered = []
        self.zc = None
        self.remote_muted = False

        self.ip_var = tk.StringVar(value=self.config.get("ips", ""))
        self.port_var = tk.StringVar(value=str(self.config.get("port", AUDIO_PORT)))
        self.compressed_var = tk.BooleanVar(value=self.config.get("compressed", True))
        self.vol_var = tk.IntVar(value=80)

        self._build_ui()
        self.start_discovery()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def load_config(self):
        try:
            return json.loads(self.config_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_config(self):
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "ips": self.ip_var.get().strip(),
                "port": int(self.port_var.get().strip() or AUDIO_PORT),
                "compressed": self.compressed_var.get(),
            }
            self.config_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _build_ui(self):
        bg = "#0A0C12"
        card = "#151926"
        fg = "#F8FAFC"
        muted = "#94A3B8"
        accent = "#00D2FF"

        # Header
        tk.Label(self.root, text="LISTENER SENDER  •  LINUX v2.1", bg=bg, fg=muted, font=("Sans", 9, "bold")).pack(pady=(16, 2))
        self.lbl_status = tk.Label(self.root, text="Siap mengirim audio", bg=bg, fg=fg, font=("Sans", 15, "bold"))
        self.lbl_status.pack(pady=(0, 14))

        # Auto-Discovery Card
        disc_card = tk.Frame(self.root, bg=card, padx=14, pady=12, highlightbackground="#263044", highlightthickness=1)
        disc_card.pack(fill="x", padx=18, pady=6)

        top_row = tk.Frame(disc_card, bg=card)
        top_row.pack(fill="x")
        tk.Label(top_row, text="IPAD TERDETEKSI (AUTO-DISCOVERY)", bg=card, fg=muted, font=("Sans", 8, "bold")).pack(side="left")
        tk.Button(
            top_row, text="Scan Ulang", command=self.restart_discovery,
            bg="#1E293B", fg=accent, relief="flat", font=("Sans", 8, "bold"), padx=8, pady=2, cursor="hand2"
        ).pack(side="right")

        self.listbox = tk.Listbox(
            disc_card, height=3, bg="#0D1018", fg=fg, selectbackground="#0284C7",
            selectmode=tk.EXTENDED, relief="flat", highlightthickness=0, font=("Monospace", 10)
        )
        self.listbox.pack(fill="x", pady=(8, 4))
        self.listbox.bind("<<ListboxSelect>>", self.on_device_select)

        self.lbl_disc_hint = tk.Label(disc_card, text="Mencari iPad di Wi-Fi lokal (klik untuk pilih, Ctrl+Klik untuk Multi-Room)...", bg=card, fg="#64748B", font=("Sans", 8))
        self.lbl_disc_hint.pack(anchor="w")

        # IP & Codec Card
        ip_card = tk.Frame(self.root, bg=card, padx=14, pady=12, highlightbackground="#263044", highlightthickness=1)
        ip_card.pack(fill="x", padx=18, pady=6)

        row1 = tk.Frame(ip_card, bg=card)
        row1.pack(fill="x")
        col_ip = tk.Frame(row1, bg=card)
        col_ip.pack(side="left", fill="x", expand=True)
        tk.Label(col_ip, text="IP IPAD (PISAHKAN KOMA UNTUK MULTI-ROOM)", bg=card, fg=muted, font=("Sans", 8, "bold")).pack(anchor="w")
        self.ent_ip = tk.Entry(col_ip, textvariable=self.ip_var, bg="#0D1018", fg=fg, insertbackground=fg, relief="flat", font=("Monospace", 11))
        self.ent_ip.pack(fill="x", ipady=6, pady=(4, 0))

        col_port = tk.Frame(row1, bg=card)
        col_port.pack(side="right", padx=(10, 0))
        tk.Label(col_port, text="PORT", bg=card, fg=muted, font=("Sans", 8, "bold")).pack(anchor="w")
        self.ent_port = tk.Entry(col_port, textvariable=self.port_var, width=7, bg="#0D1018", fg=fg, insertbackground=fg, relief="flat", font=("Monospace", 11))
        self.ent_port.pack(ipady=6, pady=(4, 0))

        self.chk_comp = tk.Checkbutton(
            ip_card, text="Mode Hemat Bandwidth (ADPCM 4:1 — ~384 kbps)",
            variable=self.compressed_var, bg=card, fg="#E2E8F0", selectcolor="#0D1018",
            activebackground=card, activeforeground="#FFFFFF", font=("Sans", 9)
        )
        self.chk_comp.pack(anchor="w", pady=(10, 0))

        # Main Action Button
        self.btn_toggle = tk.Button(
            self.root, text="Mulai Stream ke iPad", command=self.toggle_stream,
            bg=accent, fg="#000000", activeforeground="#000000", activebackground="#38BDF8",
            relief="flat", font=("Sans", 12, "bold"), pady=12, cursor="hand2"
        )
        self.btn_toggle.pack(fill="x", padx=18, pady=12)

        # Remote Control Card
        rem_card = tk.Frame(self.root, bg=card, padx=14, pady=12, highlightbackground="#263044", highlightthickness=1)
        rem_card.pack(fill="x", padx=18, pady=6)
        tk.Label(rem_card, text="REMOTE CONTROL IPAD (CONTROL CENTER VOLUME & EQ)", bg=card, fg=muted, font=("Sans", 8, "bold")).pack(anchor="w")

        vol_row = tk.Frame(rem_card, bg=card)
        vol_row.pack(fill="x", pady=(10, 8))

        self.btn_mute = tk.Button(
            vol_row, text="Mute", command=self.toggle_remote_mute,
            bg="#1E293B", fg=fg, relief="flat", font=("Sans", 9, "bold"), padx=10, pady=4, cursor="hand2"
        )
        self.btn_mute.pack(side="left")

        tk.Button(
            vol_row, text="Vol -", command=lambda: self.send_remote("delta=-0.06"),
            bg="#1E293B", fg=fg, relief="flat", font=("Sans", 9, "bold"), padx=8, pady=4, cursor="hand2"
        ).pack(side="left", padx=(6, 0))

        self.vol_slider = tk.Scale(
            vol_row, from_=0, to=100, orient="horizontal", variable=self.vol_var,
            command=self.on_vol_slide, bg=card, fg=fg, troughcolor="#0D1018",
            highlightthickness=0, showvalue=False, activebackground=accent
        )
        self.vol_slider.pack(side="left", fill="x", expand=True, padx=8)

        tk.Button(
            vol_row, text="Vol +", command=lambda: self.send_remote("delta=0.06"),
            bg="#1E293B", fg=fg, relief="flat", font=("Sans", 9, "bold"), padx=8, pady=4, cursor="hand2"
        ).pack(side="right")

        eq_row = tk.Frame(rem_card, bg=card)
        eq_row.pack(fill="x", pady=(4, 0))
        for preset in EQ_PRESETS:
            tk.Button(
                eq_row, text=preset, command=lambda p=preset: self.set_remote_eq(p),
                bg="#1E293B", fg=fg, relief="flat", font=("Sans", 8, "bold"), padx=8, pady=5, cursor="hand2"
            ).pack(side="left", padx=(0, 6))

        tk.Label(
            self.root,
            text="Mendukung PipeWire & PulseAudio (Kubuntu/Ubuntu/Arch/Fedora).\nPastikan aplikasi Listener di iPad sudah terbuka di Wi-Fi yang sama.",
            bg=bg, fg="#64748B", font=("Sans", 8), justify="center"
        ).pack(pady=(12, 10))

    def set_status(self, text, color="#FFFFFF"):
        self.root.after(0, lambda: self.lbl_status.config(text=text, fg=color))

    def start_discovery(self):
        self.stop_discovery()
        try:
            self.zc = Zeroconf()
            listener = DiscoveryListener(self._on_devices_updated)
            ServiceBrowser(self.zc, "_listenerspeaker._tcp.local.", listener)
        except Exception:
            pass

    def restart_discovery(self):
        self.discovered = []
        self.listbox.delete(0, tk.END)
        self.lbl_disc_hint.config(text="Memindai ulang jaringan Wi-Fi...")
        self.start_discovery()

    def stop_discovery(self):
        if self.zc is not None:
            try:
                self.zc.close()
            except Exception:
                pass
            self.zc = None

    def _on_devices_updated(self, devices):
        def _update():
            self.discovered = devices
            self.listbox.delete(0, tk.END)
            for name, ip, port in devices:
                self.listbox.insert(tk.END, f" {name}  ({ip}:{port})")
            if devices:
                self.lbl_disc_hint.config(text="Klik iPad di atas (atau Ctrl+Klik beberapa untuk Multi-Room).")
            else:
                self.lbl_disc_hint.config(text="Belum ada iPad terdeteksi — bisa ketik IP manual di bawah.")
        self.root.after(0, _update)

    def on_device_select(self, _event):
        if self.is_streaming:
            return
        sel = self.listbox.curselection()
        if not sel:
            return
        ips = [self.discovered[i][1] for i in sel if i < len(self.discovered)]
        if ips:
            self.ip_var.set(", ".join(ips))
            self.port_var.set(str(self.discovered[sel[0]][2]))

    def parse_targets(self):
        raw = self.ip_var.get().strip()
        try:
            port = int(self.port_var.get().strip() or AUDIO_PORT)
        except ValueError:
            port = AUDIO_PORT
        return [(ip.strip(), port) for ip in raw.split(",") if ip.strip()]

    def toggle_stream(self):
        if self.is_streaming:
            self.stop_stream()
        else:
            self.start_stream()

    def start_stream(self):
        targets = self.parse_targets()
        if not targets:
            messagebox.showwarning("IP Kosong", "Pilih iPad dari daftar atau masukkan IP iPad terlebih dahulu.")
            return

        cmd = build_capture_command()
        if cmd is None:
            messagebox.showerror(
                "Tool Audio Tidak Ditemukan",
                "Tidak menemukan 'parec' atau 'pw-record'.\nInstall pulseaudio-utils atau pipewire-pulse terlebih dahulu."
            )
            return

        self.save_config()
        self.is_streaming = True
        self.stop_event.clear()
        self.ent_ip.config(state="disabled")
        self.ent_port.config(state="disabled")
        self.chk_comp.config(state="disabled")
        self.btn_toggle.config(text="Berhenti Stream", bg="#EF4444", fg="#FFFFFF", activebackground="#DC2626")

        compressed = self.compressed_var.get()
        self.workers = [
            TargetSenderWorker(ip, port, compressed, self.stop_event, self.set_status)
            for ip, port in targets
        ]
        for w in self.workers:
            w.start()

        threading.Thread(target=self._capture_loop, args=(cmd,), daemon=True).start()

    def _capture_loop(self, cmd):
        try:
            self.capture_proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=CHUNK_BYTES,
            )
            stdout = self.capture_proc.stdout
            while not self.stop_event.is_set() and stdout is not None:
                data = stdout.read(CHUNK_BYTES)
                if not data:
                    break
                aligned = len(data) - (len(data) % 4)
                if aligned > 0:
                    chunk = data[:aligned]
                    for w in self.workers:
                        w.push_pcm(chunk)
        except Exception as exc:
            self.set_status(f"Error capture audio: {exc}", "#EF4444")
        finally:
            if not self.stop_event.is_set():
                self.root.after(0, self.stop_stream)

    def stop_stream(self):
        self.stop_event.set()
        self.is_streaming = False
        if self.capture_proc is not None:
            try:
                self.capture_proc.terminate()
                self.capture_proc.wait(timeout=1.5)
            except Exception:
                try:
                    self.capture_proc.kill()
                except Exception:
                    pass
            self.capture_proc = None
        self.workers = []

        self.ent_ip.config(state="normal")
        self.ent_port.config(state="normal")
        self.chk_comp.config(state="normal")
        self.btn_toggle.config(text="Mulai Stream ke iPad", bg="#00D2FF", fg="#000000", activebackground="#38BDF8")
        self.set_status("Siap mengirim audio", "#F8FAFC")

    def send_remote(self, query: str):
        targets = self.parse_targets()
        if not targets:
            return
        for ip, _ in targets:
            def _req(target_ip=ip):
                try:
                    url = f"http://{target_ip}:{CONTROL_PORT}/set?{query}"
                    urllib.request.urlopen(url, timeout=1.2).read()
                except Exception:
                    pass
            threading.Thread(target=_req, daemon=True).start()

    def on_vol_slide(self, val):
        try:
            vol = int(val) / 100.0
            self.send_remote(f"volume={vol:.2f}")
        except Exception:
            pass

    def toggle_remote_mute(self):
        self.remote_muted = not self.remote_muted
        self.btn_mute.config(
            text="Unmute" if self.remote_muted else "Mute",
            bg="#EF4444" if self.remote_muted else "#1E293B"
        )
        self.send_remote(f"muted={1 if self.remote_muted else 0}")

    def set_remote_eq(self, preset: str):
        encoded = urllib.parse.quote(preset)
        self.send_remote(f"preset={encoded}")

    def on_close(self):
        self.stop_stream()
        self.stop_discovery()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    ListenerSenderApp(root)
    root.mainloop()
