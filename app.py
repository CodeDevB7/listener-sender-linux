import atexit
import json
import os
import queue
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk
import i18n
from zeroconf import ServiceBrowser, ServiceListener, Zeroconf

AUDIO_PORT = 50005
CONTROL_PORT = 50006
MIC_PORT = 50007
SAMPLE_RATE = 48000
CHUNK_BYTES = 4096
EQ_PRESETS = ["Flat", "Bass Boost", "Vocal", "Warm", "Treble"]

CONFIG_DIR = Path.home() / ".config" / "listener-sender"
CONFIG_PATH = CONFIG_DIR / "config.json"
MIC_BACKUP_PATH = CONFIG_DIR / "mic_backup.json"


class StereoIMAAdpcmEncoder:
    """Fast Stereo IMA ADPCM encoder (4:1 compression: 1 byte = 1 stereo frame, low nibble L, high nibble R)."""

    INDEX_TABLE = (
        -1, -1, -1, -1, 2, 4, 6, 8,
        -1, -1, -1, -1, 2, 4, 6, 8,
    )
    STEP_TABLE = (
        7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
        19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
        50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
        130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
        337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
        876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
        2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
        5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
        15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
    )

    def __init__(self):
        self.reset()

    def reset(self):
        self.pred_l = 0
        self.idx_l = 0
        self.pred_r = 0
        self.idx_r = 0

    def encode_bytes(self, pcm_bytes: bytes) -> bytes:
        frames = len(pcm_bytes) // 4
        if frames == 0:
            return b""

        step_table = self.STEP_TABLE
        index_table = self.INDEX_TABLE
        pred_l, idx_l = self.pred_l, self.idx_l
        pred_r, idx_r = self.pred_r, self.idx_r

        samples = struct.unpack(f"<{frames * 2}h", pcm_bytes[:frames * 4])
        out = bytearray(frames)

        for i in range(frames):
            # Left channel
            l_sample = samples[i * 2]
            step = step_table[idx_l]
            diff = l_sample - pred_l
            nl = 0
            if diff < 0:
                nl = 8
                diff = -diff
            delta = step >> 3
            if diff >= step:
                nl |= 4
                diff -= step
                delta += step
            step >>= 1
            if diff >= step:
                nl |= 2
                diff -= step
                delta += step
            step >>= 1
            if diff >= step:
                nl |= 1
                delta += step
            pred_l = pred_l - delta if (nl & 8) else pred_l + delta
            if pred_l > 32767:
                pred_l = 32767
            elif pred_l < -32768:
                pred_l = -32768
            idx_l += index_table[nl]
            if idx_l < 0:
                idx_l = 0
            elif idx_l > 88:
                idx_l = 88

            # Right channel
            r_sample = samples[i * 2 + 1]
            step = step_table[idx_r]
            diff = r_sample - pred_r
            nr = 0
            if diff < 0:
                nr = 8
                diff = -diff
            delta = step >> 3
            if diff >= step:
                nr |= 4
                diff -= step
                delta += step
            step >>= 1
            if diff >= step:
                nr |= 2
                diff -= step
                delta += step
            step >>= 1
            if diff >= step:
                nr |= 1
                delta += step
            pred_r = pred_r - delta if (nr & 8) else pred_r + delta
            if pred_r > 32767:
                pred_r = 32767
            elif pred_r < -32768:
                pred_r = -32768
            idx_r += index_table[nr]
            if idx_r < 0:
                idx_r = 0
            elif idx_r > 88:
                idx_r = 88

            out[i] = (nr << 4) | nl

        self.pred_l, self.idx_l = pred_l, idx_l
        self.pred_r, self.idx_r = pred_r, idx_r
        return bytes(out)


class TargetSenderWorker(threading.Thread):
    def __init__(self, ip: str, port: int, compressed: bool, stop_event: threading.Event, status_cb):
        super().__init__(daemon=True)
        self.ip = ip
        self.port = port
        self.compressed = compressed
        self.stop_event = stop_event
        self.status_cb = status_cb
        self.q: queue.Queue[bytes] = queue.Queue(maxsize=12)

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
                self.status_cb(i18n.t("status_connecting", target=f"{self.ip}:{self.port}"), "#F67400")
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.settimeout(4.0)
                sock.connect((self.ip, self.port))
                sock.settimeout(5.0)

                encoder.reset()
                sock.sendall(b"ADP1" if self.compressed else b"PCM1")
                mode = "ADPCM 4:1" if self.compressed else "PCM Lossless"
                self.status_cb(i18n.t("status_connected", mode=mode, ip=self.ip), "#27AE60")

                while not self.stop_event.is_set():
                    try:
                        chunk = self.q.get(timeout=0.4)
                    except queue.Empty:
                        continue
                    payload = encoder.encode_bytes(chunk) if self.compressed else chunk
                    sock.sendall(payload)
            except Exception:
                if not self.stop_event.is_set():
                    self.status_cb(i18n.t("status_reconnecting", ip=self.ip), "#F67400")
                    self.stop_event.wait(2.0)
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


def apply_pcm16_gain(data: bytes, gain: float) -> bytes:
    """Applies linear gain with Int16 saturation clipping to 2-byte aligned mono/stereo PCM."""
    if abs(gain - 1.0) < 0.02:
        return data
    count = len(data) // 2
    if count == 0:
        return b""
    samples = struct.unpack(f"<{count}h", data[:count * 2])
    scaled = [max(-32768, min(32767, int(round(s * gain)))) for s in samples]
    return struct.pack(f"<{count}h", *scaled)


class VirtualMicManager:
    """
    Manages a PipeWire/PulseAudio virtual microphone fed by iPad port 50007.
    Features:
      - Automatic cleanup of stale virtual modules from prior crashes
      - Crash-safe persistence of original Linux default mic in mic_backup.json
      - Zero-byte-drop 2-byte PCM alignment buffer
      - Synchronous iPad mic teardown on exit so iPad returns to Pure Music mode
    """

    def __init__(self, status_cb):
        self.status_cb = status_cb
        self._lock = threading.Lock()
        self.stop_event = threading.Event()
        self.active = False
        self.saved_default_source = None
        self.null_sink_mod = None
        self.remap_source_mod = None
        self.pacat_proc = None
        self.active_sock = None
        self.thread = None
        self.gain = 1.0
        self.current_ip = None
        self._recover_from_previous_crash()

    def _run_pactl(self, *args):
        try:
            res = subprocess.run(
                ["pactl", *args],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=4.0,
                env={**os.environ, "LC_ALL": "C"},
            )
            return res.returncode, res.stdout.strip()
        except Exception:
            return -1, ""

    def _cleanup_stale_modules(self):
        """Unloads any leftover ipad_mic_sink / ipad_external_mic modules from a previous abnormal exit."""
        rc, out = self._run_pactl("list", "short", "modules")
        if rc != 0 or not out:
            return
        remap_ids = []
        sink_ids = []
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            mod_id, mod_name, mod_args = parts[0].strip(), parts[1].strip(), parts[2]
            if not mod_id.isdigit():
                continue
            if mod_name == "module-remap-source" and "ipad_external_mic" in mod_args:
                remap_ids.append(mod_id)
            elif mod_name == "module-null-sink" and "ipad_mic_sink" in mod_args:
                sink_ids.append(mod_id)
        for mid in remap_ids + sink_ids:
            self._run_pactl("unload-module", mid)

    def _recover_from_previous_crash(self):
        if not shutil.which("pactl"):
            return
        if MIC_BACKUP_PATH.exists():
            try:
                data = json.loads(MIC_BACKUP_PATH.read_text(encoding="utf-8"))
                orig = data.get("default_source")
                if orig and "ipad_external_mic" not in orig:
                    self._run_pactl("set-default-source", orig)
            except Exception:
                pass
            try:
                MIC_BACKUP_PATH.unlink(missing_ok=True)
            except Exception:
                pass
        self._cleanup_stale_modules()

    def _save_backup(self, default_src: str):
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            MIC_BACKUP_PATH.write_text(json.dumps({"default_source": default_src}), encoding="utf-8")
        except Exception:
            pass

    def _clear_backup(self):
        try:
            MIC_BACKUP_PATH.unlink(missing_ok=True)
        except Exception:
            pass

    def start(self, ipad_ip: str, auto_default: bool, gain: float) -> bool:
        with self._lock:
            if self.active:
                return True
            if not shutil.which("pactl") or not shutil.which("pacat"):
                messagebox.showerror(
                    i18n.t("err_tools_title"),
                    i18n.t("err_mic_tools_msg")
                )
                return False

            self.gain = gain
            self.current_ip = ipad_ip
            self.stop_event.clear()

            # Clean any leftover modules before creating fresh ones
            self._cleanup_stale_modules()

            # Save original default mic before making changes
            rc, default_src = self._run_pactl("get-default-source")
            if rc == 0 and default_src and "ipad_external_mic" not in default_src and "ipad_mic_sink" not in default_src:
                self.saved_default_source = default_src
                self._save_backup(default_src)

            # Create null sink + remap-source (universally supported by PipeWire-Pulse & PulseAudio)
            rc1, mod1 = self._run_pactl(
                "load-module", "module-null-sink",
                "sink_name=ipad_mic_sink",
                "sink_properties=device.description=iPad_Mic_Internal"
            )
            if rc1 != 0 or not mod1.isdigit():
                self.status_cb(i18n.t("mic_status_fail"), "#DA4453")
                return False
            self.null_sink_mod = mod1

            rc2, mod2 = self._run_pactl(
                "load-module", "module-remap-source",
                "master=ipad_mic_sink.monitor",
                "source_name=ipad_external_mic",
                "source_properties=device.description=iPad_External_Mic"
            )
            source_target = "ipad_mic_sink.monitor"
            if rc2 == 0 and mod2.isdigit():
                self.remap_source_mod = mod2
                source_target = "ipad_external_mic"

            if auto_default:
                self._run_pactl("set-default-source", source_target)

            self.active = True
            self.thread = threading.Thread(
                target=self._mic_stream_loop,
                args=(ipad_ip,),
                daemon=True,
            )
            self.thread.start()
            return True

    def _send_ipad_mic_toggle_sync(self, ip: str, enabled: bool, timeout: float = 1.2):
        try:
            url = f"http://{ip}:{CONTROL_PORT}/set?mic={1 if enabled else 0}"
            urllib.request.urlopen(url, timeout=timeout).read()
        except Exception:
            pass

    def _spawn_pacat(self):
        self._kill_pacat()
        self.pacat_proc = subprocess.Popen(
            [
                "pacat", "--playback",
                "--device=ipad_mic_sink",
                "--format=s16le",
                f"--rate={SAMPLE_RATE}",
                "--channels=1",
                "--latency-msec=20",
            ],
            stdin=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def _kill_pacat(self):
        proc = self.pacat_proc
        self.pacat_proc = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _mic_stream_loop(self, ipad_ip: str):
        # First request iPad to enable External Mic (AEC + Noise Cancel) synchronously so port 50007 is ready
        self.status_cb(i18n.t("mic_status_activating", ip=ipad_ip), "#F67400")
        self._send_ipad_mic_toggle_sync(ipad_ip, True, timeout=1.5)
        if self.stop_event.wait(0.25):
            return

        while not self.stop_event.is_set():
            sock = None
            remainder = b""
            try:
                if self.pacat_proc is None or self.pacat_proc.poll() is not None:
                    self._spawn_pacat()

                self.status_cb(i18n.t("mic_status_connecting", ip=ipad_ip, port=MIC_PORT), "#F67400")
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.settimeout(4.0)
                sock.connect((ipad_ip, MIC_PORT))
                sock.settimeout(1.5)
                self.active_sock = sock
                self.status_cb(i18n.t("mic_status_active"), "#EC4899")

                while not self.stop_event.is_set():
                    try:
                        chunk = sock.recv(4096)
                    except socket.timeout:
                        continue
                    if not chunk:
                        break

                    # Preserve odd trailing byte across TCP reads so 16-bit PCM never phase-shifts!
                    buf = remainder + chunk
                    aligned = len(buf) - (len(buf) % 2)
                    remainder = buf[aligned:]
                    if aligned == 0:
                        continue

                    if self.pacat_proc is None or self.pacat_proc.poll() is not None:
                        self._spawn_pacat()

                    out = apply_pcm16_gain(buf[:aligned], self.gain)
                    if self.pacat_proc and self.pacat_proc.stdin:
                        self.pacat_proc.stdin.write(out)
                        self.pacat_proc.stdin.flush()
            except Exception:
                if not self.stop_event.is_set():
                    self.status_cb(i18n.t("mic_status_waiting"), "#F67400")
                    self.stop_event.wait(1.5)
            finally:
                self.active_sock = None
                if sock is not None:
                    try:
                        sock.close()
                    except Exception:
                        pass

        self._kill_pacat()

    def stop(self, notify_ipad: bool = True, sync_notify: bool = False):
        with self._lock:
            if not self.active and self.null_sink_mod is None and self.remap_source_mod is None:
                return
            self.stop_event.set()
            self.active = False

            # Interrupt any blocking socket recv immediately
            sock = self.active_sock
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    sock.close()
                except Exception:
                    pass

            thread = self.thread
            self.thread = None
            ip_to_notify = self.current_ip
            saved_src = self.saved_default_source
            remap_mod = self.remap_source_mod
            null_mod = self.null_sink_mod
            self.saved_default_source = None
            self.remap_source_mod = None
            self.null_sink_mod = None

        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)

        self._kill_pacat()

        # Restore original Linux default mic BEFORE unloading virtual mic
        if saved_src:
            self._run_pactl("set-default-source", saved_src)
        self._clear_backup()

        if remap_mod:
            self._run_pactl("unload-module", remap_mod)
        if null_mod:
            self._run_pactl("unload-module", null_mod)
        self._cleanup_stale_modules()

        if notify_ipad and ip_to_notify:
            if sync_notify:
                self._send_ipad_mic_toggle_sync(ip_to_notify, False, timeout=0.9)
            else:
                threading.Thread(
                    target=self._send_ipad_mic_toggle_sync,
                    args=(ip_to_notify, False, 1.2),
                    daemon=True,
                ).start()

        self.status_cb(i18n.t("mic_status_restored"), "#94A3B8")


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


class ListenerSenderLinuxApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("Listener Sender")
        self.geometry("510x800")
        self.minsize(460, 740)
        self.configure(fg_color="#1B1E20")

        self.config = self.load_config()
        saved_lang = self.config.get("language")
        self._needs_lang_prompt = saved_lang not in i18n.VALID_CODES
        i18n.set_language(saved_lang if not self._needs_lang_prompt else "id")
        self._closing = False
        self._vol_debounce_id = None

        self.is_streaming = False
        self.stop_event = threading.Event()
        self.capture_proc = None
        self.workers = []
        self.discovered = []
        self.zc = None
        self.remote_muted = False

        self.mic_manager = VirtualMicManager(self.set_mic_status)
        atexit.register(self._cleanup_on_exit)

        self._build_ui()
        self.start_discovery()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        # Sync initial iPad status if IP is saved
        saved_targets = self.parse_targets()
        if saved_targets:
            self.sync_remote_status(saved_targets[0][0])
        if self._needs_lang_prompt:
            self.after(140, lambda: self.open_language_picker(allow_close=False))

    def _ui_call(self, fn):
        if self._closing:
            return
        try:
            self.after(0, fn)
        except (RuntimeError, tk.TclError):
            pass

    def load_config(self):
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_config(self):
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            data = {
                "ips": self.ent_ip.get().strip(),
                "port": int(self.ent_port.get().strip() or AUDIO_PORT),
                "compressed": bool(self.sw_comp.get()),
                "auto_default_mic": bool(self.chk_auto_mic.get()),
                "mic_gain": int(round(self.sl_gain.get())),
                "language": i18n.get_language(),
            }
            CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _breeze_card(self, parent):
        return ctk.CTkFrame(
            parent,
            fg_color="#232629",
            border_color="#3A3F45",
            border_width=1,
            corner_radius=8,
        )

    def _build_ui(self):
        scroll = ctk.CTkScrollableFrame(self, fg_color="#1B1E20")
        scroll.pack(fill="both", expand=True, padx=14, pady=12)

        # KDE Plasma Breeze Status Header + Language Button
        top_bar = ctk.CTkFrame(scroll, fg_color="transparent")
        top_bar.pack(fill="x", pady=(2, 10))

        header_bar = ctk.CTkFrame(top_bar, fg_color="#232629", border_color="#3A3F45", border_width=1, corner_radius=6)
        header_bar.pack(side="left", fill="x", expand=True)
        self.lbl_status = ctk.CTkLabel(
            header_bar, text=f"●  {i18n.t('status_ready')}", text_color="#3DAEE9",
            font=ctk.CTkFont(family="Noto Sans", size=13, weight="bold"), anchor="w", padx=14, pady=7
        )
        self.lbl_status.pack(fill="x")

        self.btn_lang = ctk.CTkButton(
            top_bar, text=i18n.get_language().upper(), width=48, height=34, corner_radius=6,
            fg_color="#31363B", hover_color="#3B4248", border_color="#4D545C", border_width=1,
            text_color="#EFF0F1", font=ctk.CTkFont(family="Noto Sans", size=11, weight="bold"),
            command=lambda: self.open_language_picker(allow_close=True)
        )
        self.btn_lang.pack(side="right", padx=(8, 0))

        # 1. Auto-Discovery Card (KDE Breeze)
        disc_card = self._breeze_card(scroll)
        disc_card.pack(fill="x", pady=6)

        disc_top = ctk.CTkFrame(disc_card, fg_color="transparent")
        disc_top.pack(fill="x", padx=16, pady=(14, 6))
        self.lbl_disc_hdr = ctk.CTkLabel(disc_top, text=i18n.t("disc_header"), text_color="#A1A9B1", font=ctk.CTkFont(size=11, weight="bold"))
        self.lbl_disc_hdr.pack(side="left")
        self.btn_rescan = ctk.CTkButton(
            disc_top, text=i18n.t("btn_rescan"), width=88, height=26, corner_radius=5,
            fg_color="#31363B", hover_color="#3B4248", border_color="#4D545C", border_width=1,
            text_color="#EFF0F1", font=ctk.CTkFont(family="Noto Sans", size=11), command=self.restart_discovery
        )
        self.btn_rescan.pack(side="right")

        self.devices_frame = ctk.CTkFrame(disc_card, fg_color="transparent")
        self.devices_frame.pack(fill="x", padx=16, pady=(0, 12))
        self.lbl_no_dev = ctk.CTkLabel(self.devices_frame, text=i18n.t("scanning"), text_color="#7F8C8D", font=ctk.CTkFont(size=12))
        self.lbl_no_dev.pack(anchor="w")

        # 2. Speaker Stream Card (KDE Breeze)
        spk_card = self._breeze_card(scroll)
        spk_card.pack(fill="x", pady=6)

        ip_row = ctk.CTkFrame(spk_card, fg_color="transparent")
        ip_row.pack(fill="x", padx=16, pady=(14, 8))

        ip_left = ctk.CTkFrame(ip_row, fg_color="transparent")
        ip_left.pack(side="left", fill="x", expand=True)
        self.lbl_ip = ctk.CTkLabel(ip_left, text=i18n.t("label_ip"), text_color="#A1A9B1", font=ctk.CTkFont(size=10, weight="bold"))
        self.lbl_ip.pack(anchor="w")
        self.ent_ip = ctk.CTkEntry(
            ip_left, height=38, corner_radius=5, fg_color="#1D2023", border_color="#4D545C",
            placeholder_text="192.168.1.15"
        )
        self.ent_ip.pack(fill="x", pady=(4, 0))
        if self.config.get("ips"):
            self.ent_ip.insert(0, self.config["ips"])

        ip_right = ctk.CTkFrame(ip_row, fg_color="transparent")
        ip_right.pack(side="right", padx=(10, 0))
        self.lbl_port = ctk.CTkLabel(ip_right, text=i18n.t("label_port"), text_color="#A1A9B1", font=ctk.CTkFont(size=10, weight="bold"))
        self.lbl_port.pack(anchor="w")
        self.ent_port = ctk.CTkEntry(ip_right, width=78, height=38, corner_radius=5, fg_color="#1D2023", border_color="#4D545C")
        self.ent_port.pack(pady=(4, 0))
        self.ent_port.insert(0, str(self.config.get("port", AUDIO_PORT)))

        self.sw_comp = ctk.CTkSwitch(
            spk_card, text=i18n.t("sw_adpcm"),
            progress_color="#3DAEE9", button_color="#FFFFFF", font=ctk.CTkFont(size=12)
        )
        if self.config.get("compressed", True):
            self.sw_comp.select()
        self.sw_comp.pack(anchor="w", padx=16, pady=(6, 12))

        self.btn_toggle = ctk.CTkButton(
            spk_card, text=i18n.t("btn_start_spk"), height=40, corner_radius=6,
            fg_color="#3DAEE9", hover_color="#299AD4", text_color="#FFFFFF",
            font=ctk.CTkFont(family="Noto Sans", size=13, weight="bold"), command=self.toggle_stream
        )
        self.btn_toggle.pack(fill="x", padx=16, pady=(0, 16))

        # 3. iPad External Mic Card (KDE Breeze)
        mic_card = self._breeze_card(scroll)
        mic_card.pack(fill="x", pady=6)

        mic_hdr = ctk.CTkFrame(mic_card, fg_color="transparent")
        mic_hdr.pack(fill="x", padx=16, pady=(14, 4))
        self.lbl_mic_hdr = ctk.CTkLabel(mic_hdr, text=i18n.t("mic_header"), text_color="#E87A86", font=ctk.CTkFont(size=11, weight="bold"))
        self.lbl_mic_hdr.pack(side="left")

        self.lbl_mic_status = ctk.CTkLabel(
            mic_card, text=i18n.t("mic_status_off"),
            text_color="#A1A9B1", font=ctk.CTkFont(size=12)
        )
        self.lbl_mic_status.pack(anchor="w", padx=16, pady=(0, 8))

        self.chk_auto_mic = ctk.CTkCheckBox(
            mic_card, text=i18n.t("chk_auto_mic"),
            fg_color="#DA4453", hover_color="#BF3644", font=ctk.CTkFont(size=12)
        )
        if self.config.get("auto_default_mic", True):
            self.chk_auto_mic.select()
        self.chk_auto_mic.pack(anchor="w", padx=16, pady=(0, 10))

        saved_gain = max(50, min(200, int(self.config.get("mic_gain", 100))))
        gain_row = ctk.CTkFrame(mic_card, fg_color="transparent")
        gain_row.pack(fill="x", padx=16, pady=(0, 12))
        self.lbl_gain_title = ctk.CTkLabel(gain_row, text=i18n.t("label_gain"), text_color="#A1A9B1", font=ctk.CTkFont(size=12))
        self.lbl_gain_title.pack(side="left")
        self.lbl_gain = ctk.CTkLabel(gain_row, text=f"{saved_gain}%", text_color="#EFF0F1", width=44, font=ctk.CTkFont(size=12, weight="bold"))
        self.lbl_gain.pack(side="right")
        self.sl_gain = ctk.CTkSlider(
            gain_row, from_=50, to=200, number_of_steps=30,
            progress_color="#DA4453", button_color="#FFFFFF", command=self.on_gain_change
        )
        self.sl_gain.set(saved_gain)
        self.mic_manager.gain = saved_gain / 100.0
        self.sl_gain.pack(side="left", fill="x", expand=True, padx=10)

        self.btn_mic = ctk.CTkButton(
            mic_card, text=i18n.t("btn_mic_on"), height=38, corner_radius=6,
            fg_color="#31363B", hover_color="#3B4248", border_color="#DA4453", border_width=1,
            text_color="#EFF0F1", font=ctk.CTkFont(family="Noto Sans", size=13, weight="bold"), command=self.toggle_mic
        )
        self.btn_mic.pack(fill="x", padx=16, pady=(0, 16))

        # 4. Remote Control iPad Card (KDE Breeze)
        rem_card = self._breeze_card(scroll)
        rem_card.pack(fill="x", pady=6)

        self.lbl_rem_hdr = ctk.CTkLabel(rem_card, text=i18n.t("remote_header"), text_color="#A1A9B1", font=ctk.CTkFont(size=11, weight="bold"))
        self.lbl_rem_hdr.pack(anchor="w", padx=16, pady=(14, 10))

        vol_row = ctk.CTkFrame(rem_card, fg_color="transparent")
        vol_row.pack(fill="x", padx=16, pady=(0, 12))

        self.btn_mute = ctk.CTkButton(
            vol_row, text=i18n.t("btn_mute"), width=88, height=34, corner_radius=5,
            fg_color="#31363B", hover_color="#3B4248", font=ctk.CTkFont(size=12, weight="bold"),
            command=self.toggle_remote_mute
        )
        self.btn_mute.pack(side="left")

        ctk.CTkButton(
            vol_row, text="-", width=36, height=34, corner_radius=5,
            fg_color="#31363B", hover_color="#3B4248", font=ctk.CTkFont(size=15, weight="bold"),
            command=lambda: self.send_remote("delta=-0.06", sync_after=True)
        ).pack(side="left", padx=(6, 0))

        self.sl_vol = ctk.CTkSlider(
            vol_row, from_=0, to=100, number_of_steps=50,
            progress_color="#3DAEE9", button_color="#FFFFFF", command=self.on_vol_slide
        )
        self.sl_vol.set(70)
        self.sl_vol.pack(side="left", fill="x", expand=True, padx=10)

        ctk.CTkButton(
            vol_row, text="+", width=36, height=34, corner_radius=5,
            fg_color="#31363B", hover_color="#3B4248", font=ctk.CTkFont(size=15, weight="bold"),
            command=lambda: self.send_remote("delta=0.06", sync_after=True)
        ).pack(side="right")

        self.seg_eq = ctk.CTkSegmentedButton(
            rem_card, values=EQ_PRESETS, selected_color="#3DAEE9",
            selected_hover_color="#299AD4", unselected_color="#31363B",
            unselected_hover_color="#3B4248", text_color="#EFF0F1",
            corner_radius=5, command=self.set_remote_eq
        )
        self.seg_eq.set("Flat")
        self.seg_eq.pack(fill="x", padx=16, pady=(0, 16))

    def open_language_picker(self, allow_close: bool = True):
        def _on_pick(_code):
            self._needs_lang_prompt = False
            self.apply_language()
            self.save_config()
        i18n.show_language_modal(self, _on_pick, allow_close=allow_close)

    def apply_language(self):
        self.btn_lang.configure(text=i18n.get_language().upper())
        self.lbl_disc_hdr.configure(text=i18n.t("disc_header"))
        self.btn_rescan.configure(text=i18n.t("btn_rescan"))
        self.lbl_ip.configure(text=i18n.t("label_ip"))
        self.lbl_port.configure(text=i18n.t("label_port"))
        self.sw_comp.configure(text=i18n.t("sw_adpcm"))
        self.btn_toggle.configure(text=i18n.t("btn_stop_spk") if self.is_streaming else i18n.t("btn_start_spk"))
        self.lbl_mic_hdr.configure(text=i18n.t("mic_header"))
        self.chk_auto_mic.configure(text=i18n.t("chk_auto_mic"))
        self.lbl_gain_title.configure(text=i18n.t("label_gain"))
        self.btn_mic.configure(text=i18n.t("btn_mic_off") if self.mic_manager.active else i18n.t("btn_mic_on"))
        self.lbl_rem_hdr.configure(text=i18n.t("remote_header"))
        self.btn_mute.configure(text=i18n.t("btn_unmute") if self.remote_muted else i18n.t("btn_mute"))
        if not self.is_streaming:
            self.set_status(i18n.t("status_ready"), "#3DAEE9")
        if not self.mic_manager.active:
            self.set_mic_status(i18n.t("mic_status_off"), "#94A3B8")
        if not self.discovered:
            self._render_devices([])

    def set_status(self, text, color="#3DAEE9"):
        self._ui_call(lambda: self.lbl_status.configure(text=f"●  {text}", text_color=color))

    def set_mic_status(self, text, color="#94A3B8"):
        self._ui_call(lambda: self.lbl_mic_status.configure(text=text, text_color=color))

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
        self._render_devices([])
        self.start_discovery()

    def stop_discovery(self):
        if self.zc is not None:
            try:
                self.zc.close()
            except Exception:
                pass
            self.zc = None

    def _on_devices_updated(self, devices):
        self._ui_call(lambda: self._render_devices(devices))

    def _render_devices(self, devices):
        self.discovered = devices
        for child in self.devices_frame.winfo_children():
            child.destroy()
        if not devices:
            ctk.CTkLabel(
                self.devices_frame, text=i18n.t("no_dev"),
                text_color="#7F8C8D", font=ctk.CTkFont(size=12)
            ).pack(anchor="w")
            return

        for name, ip, port in devices:
            btn = ctk.CTkButton(
                self.devices_frame,
                text=f"  {name}   ({ip}:{port})",
                anchor="w", height=36, corner_radius=5,
                fg_color="#2A2E32", hover_color="#353B41", text_color="#EFF0F1",
                font=ctk.CTkFont(size=12, weight="bold"),
                command=lambda i=ip, p=port: self.select_device(i, p)
            )
            btn.pack(fill="x", pady=3)

    def select_device(self, ip: str, port: int):
        if self.is_streaming:
            return
        self.ent_ip.delete(0, "end")
        self.ent_ip.insert(0, ip)
        self.ent_port.delete(0, "end")
        self.ent_port.insert(0, str(port))
        self.sync_remote_status(ip)

    def parse_targets(self):
        raw = self.ent_ip.get().strip()
        try:
            port = int(self.ent_port.get().strip() or AUDIO_PORT)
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
            messagebox.showwarning(i18n.t("warn_ip_title"), i18n.t("warn_ip_msg"))
            return
        cmd = build_capture_command()
        if cmd is None:
            messagebox.showerror(i18n.t("err_tools_title"), i18n.t("err_tools_msg"))
            return

        self.save_config()
        self.is_streaming = True
        self.stop_event.clear()
        self.ent_ip.configure(state="disabled")
        self.ent_port.configure(state="disabled")
        self.sw_comp.configure(state="disabled")
        self.btn_toggle.configure(text=i18n.t("btn_stop_spk"), fg_color="#DA4453", hover_color="#BF3644", text_color="#FFFFFF")

        compressed = bool(self.sw_comp.get())
        self.workers = [
            TargetSenderWorker(ip, port, compressed, self.stop_event, self.set_status)
            for ip, port in targets
        ]
        for w in self.workers:
            w.start()

        threading.Thread(target=self._capture_loop, args=(cmd,), daemon=True).start()

    def _capture_loop(self, cmd):
        remainder = b""
        try:
            self.capture_proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=CHUNK_BYTES
            )
            stdout = self.capture_proc.stdout
            while not self.stop_event.is_set() and stdout is not None:
                data = stdout.read(CHUNK_BYTES)
                if not data:
                    break
                # Carry over partial 4-byte stereo frames so L/R & Int16 alignment never shifts
                buf = remainder + data
                aligned = len(buf) - (len(buf) % 4)
                remainder = buf[aligned:]
                if aligned > 0:
                    chunk = buf[:aligned]
                    for w in self.workers:
                        w.push_pcm(chunk)
        except Exception as exc:
            self.set_status(f"Error capture: {exc}", "#DA4453")
        finally:
            if not self.stop_event.is_set():
                self._ui_call(self.stop_stream)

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

        if not self._closing:
            self.ent_ip.configure(state="normal")
            self.ent_port.configure(state="normal")
            self.sw_comp.configure(state="normal")
            self.btn_toggle.configure(text=i18n.t("btn_start_spk"), fg_color="#3DAEE9", hover_color="#299AD4", text_color="#FFFFFF")
            self.set_status(i18n.t("status_ready"), "#3DAEE9")

    def on_gain_change(self, val):
        pct = int(round(val))
        self.lbl_gain.configure(text=f"{pct}%")
        self.mic_manager.gain = pct / 100.0

    def toggle_mic(self):
        if self.mic_manager.active:
            self.mic_manager.stop(notify_ipad=True, sync_notify=False)
            self.btn_mic.configure(
                text=i18n.t("btn_mic_on"), fg_color="#31363B",
                hover_color="#3B4248", text_color="#EFF0F1"
            )
        else:
            targets = self.parse_targets()
            if not targets:
                messagebox.showwarning(i18n.t("warn_ip_title"), i18n.t("warn_ip_msg"))
                return
            self.save_config()
            ipad_ip = targets[0][0]
            ok = self.mic_manager.start(
                ipad_ip=ipad_ip,
                auto_default=bool(self.chk_auto_mic.get()),
                gain=self.sl_gain.get() / 100.0,
            )
            if ok:
                self.btn_mic.configure(
                    text=i18n.t("btn_mic_off"), fg_color="#DA4453",
                    hover_color="#BF3644", text_color="#FFFFFF"
                )

    def sync_remote_status(self, ip: str):
        def _fetch():
            try:
                raw = urllib.request.urlopen(f"http://{ip}:{CONTROL_PORT}/status", timeout=1.2).read()
                data = json.loads(raw.decode("utf-8"))
                self._ui_call(lambda: self._apply_remote_status(data))
            except Exception:
                pass
        threading.Thread(target=_fetch, daemon=True).start()

    def _apply_remote_status(self, data: dict):
        if "volume" in data:
            try:
                self.sl_vol.set(max(0, min(100, float(data["volume"]) * 100.0)))
            except Exception:
                pass
        if "muted" in data:
            self.remote_muted = bool(data["muted"])
            self.btn_mute.configure(
                text=i18n.t("btn_unmute") if self.remote_muted else i18n.t("btn_mute"),
                fg_color="#DA4453" if self.remote_muted else "#31363B"
            )
        if "preset" in data and data["preset"] in EQ_PRESETS:
            self.seg_eq.set(data["preset"])

    def send_remote(self, query: str, sync_after: bool = False):
        targets = self.parse_targets()
        if not targets:
            return
        for idx, (ip, _) in enumerate(targets):
            def _req(target_ip=ip, do_sync=(sync_after and idx == 0)):
                try:
                    url = f"http://{target_ip}:{CONTROL_PORT}/set?{query}"
                    raw = urllib.request.urlopen(url, timeout=1.2).read()
                    if do_sync:
                        data = json.loads(raw.decode("utf-8"))
                        self._ui_call(lambda: self._apply_remote_status(data))
                except Exception:
                    pass
            threading.Thread(target=_req, daemon=True).start()

    def on_vol_slide(self, val):
        # Debounce rapid drag events (60ms) so iPad port 50006 isn't flooded
        if self._vol_debounce_id is not None:
            try:
                self.after_cancel(self._vol_debounce_id)
            except Exception:
                pass
        vol_str = f"volume={float(val) / 100.0:.2f}"
        self._vol_debounce_id = self.after(60, lambda: self.send_remote(vol_str))

    def toggle_remote_mute(self):
        self.remote_muted = not self.remote_muted
        self.btn_mute.configure(
            text=i18n.t("btn_unmute") if self.remote_muted else i18n.t("btn_mute"),
            fg_color="#DA4453" if self.remote_muted else "#31363B"
        )
        self.send_remote(f"muted={1 if self.remote_muted else 0}")

    def set_remote_eq(self, preset: str):
        encoded = urllib.parse.quote(preset)
        self.send_remote(f"preset={encoded}")

    def _cleanup_on_exit(self):
        try:
            self.mic_manager.stop(notify_ipad=True, sync_notify=True)
        except Exception:
            pass

    def on_close(self):
        if self._closing:
            return
        self._closing = True
        self.save_config()
        self.stop_stream()
        self.mic_manager.stop(notify_ipad=True, sync_notify=True)
        self.stop_discovery()
        try:
            self.destroy()
        except Exception:
            pass


def main():
    app = ListenerSenderLinuxApp()

    def _handle_signal(_signum, _frame):
        app._cleanup_on_exit()
        try:
            app.after(0, app.on_close)
        except Exception:
            sys.exit(0)

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    app.mainloop()


if __name__ == "__main__":
    main()
