"""Lightweight 4-language localization (ID, EN, DE, JA) + KDE Breeze Dark Language Picker."""
import ctypes
import sys
import customtkinter as ctk

LANGUAGES = [
    ("id", "Indonesia", "ID"),
    ("en", "English", "EN"),
    ("de", "Deutsch", "DE"),
    ("ja", "日本語", "JA"),
]
VALID_CODES = {code for code, _, _ in LANGUAGES}

_CURRENT_LANG = "id"

STRINGS = {
    "id": {
        "choose_lang_title": "Pilih Bahasa",
        "choose_lang_sub": "Anda dapat mengubahnya kapan saja di pojok kanan atas.",
        "status_ready": "Siap Mengirim Audio",
        "status_connecting": "Menghubungkan ke {target}...",
        "status_connected": "Terhubung ({mode}) • {ip}",
        "status_reconnecting": "Menyambung ulang ke {ip}...",
        "disc_header": "IPAD TERDETEKSI (BONJOUR)",
        "btn_rescan": "Scan Ulang",
        "scanning": "Memindai iPad di jaringan Wi-Fi lokal...",
        "no_dev": "Belum ada iPad terdeteksi — bisa ketik IP manual di bawah.",
        "label_ip": "IP IPAD (KOMA UNTUK MULTI-ROOM)",
        "label_port": "PORT",
        "label_win_src": "SUMBER AUDIO WINDOWS (WASAPI LOOPBACK)",
        "btn_refresh": "Refresh",
        "no_wasapi": "Tidak ada perangkat WASAPI aktif",
        "sw_adpcm": "Mode Hemat Bandwidth (ADPCM 4:1 • ~384 kbps)",
        "btn_start_spk": "Mulai Stream Speaker ke iPad",
        "btn_stop_spk": "Berhenti Stream Speaker",
        "btn_start": "Mulai Stream ke iPad",
        "btn_stop": "Berhenti Stream",
        "mic_header": "IPAD EXTERNAL MIC (VIRTUAL MIC LINUX)",
        "mic_status_off": "Mic iPad Nonaktif • Mic Linux Default",
        "mic_status_restored": "Mic iPad Nonaktif • Mic Linux Kembali Default",
        "mic_status_activating": "Mengaktifkan Mic di iPad ({ip})...",
        "mic_status_connecting": "Menghubungkan Mic ke {ip}:{port}...",
        "mic_status_active": "iPad External Mic Aktif (AEC • Default Linux)",
        "mic_status_waiting": "Menunggu Mic iPad aktif...",
        "mic_status_fail": "Gagal membuat virtual mic PipeWire",
        "chk_auto_mic": "Otomatis jadikan Mic Default Linux (kembali ke asal saat Stop/Tutup)",
        "label_gain": "Mic Gain",
        "btn_mic_on": "Aktifkan iPad External Mic",
        "btn_mic_off": "Matikan iPad External Mic",
        "remote_header": "REMOTE IPAD (CONTROL CENTER VOLUME & EQ)",
        "btn_mute": "Mute",
        "btn_unmute": "Unmute",
        "warn_ip_title": "IP Kosong",
        "warn_ip_msg": "Pilih iPad dari daftar atau masukkan IP terlebih dahulu.",
        "err_tools_title": "Tool Audio Tidak Ditemukan",
        "err_tools_msg": "Install pulseaudio-utils atau pipewire-pulse terlebih dahulu.",
        "err_mic_tools_msg": "Membutuhkan 'pactl' dan 'pacat' (paket pulseaudio-utils / pipewire-pulse).",
        "err_win_audio_title": "Audio Tidak Ditemukan",
        "err_win_audio_msg": "Pastikan output audio Windows aktif lalu klik Refresh.",
    },
    "en": {
        "choose_lang_title": "Choose Language",
        "choose_lang_sub": "You can change this anytime from the top-right corner.",
        "status_ready": "Ready to Stream Audio",
        "status_connecting": "Connecting to {target}...",
        "status_connected": "Connected ({mode}) • {ip}",
        "status_reconnecting": "Reconnecting to {ip}...",
        "disc_header": "DETECTED IPADS (BONJOUR)",
        "btn_rescan": "Rescan",
        "scanning": "Scanning local Wi-Fi for iPads...",
        "no_dev": "No iPad detected yet — you can enter an IP manually below.",
        "label_ip": "IPAD IP (COMMA FOR MULTI-ROOM)",
        "label_port": "PORT",
        "label_win_src": "WINDOWS AUDIO SOURCE (WASAPI LOOPBACK)",
        "btn_refresh": "Refresh",
        "no_wasapi": "No active WASAPI audio device found",
        "sw_adpcm": "Bandwidth Saver Mode (ADPCM 4:1 • ~384 kbps)",
        "btn_start_spk": "Start Speaker Stream to iPad",
        "btn_stop_spk": "Stop Speaker Stream",
        "btn_start": "Start Stream to iPad",
        "btn_stop": "Stop Stream",
        "mic_header": "IPAD EXTERNAL MIC (LINUX VIRTUAL MIC)",
        "mic_status_off": "iPad Mic Off • Default Linux Mic",
        "mic_status_restored": "iPad Mic Off • Linux Default Mic Restored",
        "mic_status_activating": "Enabling Mic on iPad ({ip})...",
        "mic_status_connecting": "Connecting Mic to {ip}:{port}...",
        "mic_status_active": "iPad External Mic Active (AEC • Linux Default)",
        "mic_status_waiting": "Waiting for iPad Mic...",
        "mic_status_fail": "Failed to create PipeWire virtual mic",
        "chk_auto_mic": "Auto-set as Linux Default Mic (restores on Stop/Close)",
        "label_gain": "Mic Gain",
        "btn_mic_on": "Enable iPad External Mic",
        "btn_mic_off": "Disable iPad External Mic",
        "remote_header": "IPAD REMOTE (CONTROL CENTER VOLUME & EQ)",
        "btn_mute": "Mute",
        "btn_unmute": "Unmute",
        "warn_ip_title": "Missing IP",
        "warn_ip_msg": "Please select an iPad or enter its IP address first.",
        "err_tools_title": "Audio Tools Missing",
        "err_tools_msg": "Please install pulseaudio-utils or pipewire-pulse first.",
        "err_mic_tools_msg": "Requires 'pactl' and 'pacat' (pulseaudio-utils / pipewire-pulse).",
        "err_win_audio_title": "Audio Device Not Found",
        "err_win_audio_msg": "Make sure Windows audio output is active, then click Refresh.",
    },
    "de": {
        "choose_lang_title": "Sprache wählen",
        "choose_lang_sub": "Jederzeit über die Schaltfläche oben rechts änderbar.",
        "status_ready": "Bereit zum Audio-Streaming",
        "status_connecting": "Verbindung zu {target} wird hergestellt...",
        "status_connected": "Verbunden ({mode}) • {ip}",
        "status_reconnecting": "Verbindung zu {ip} wird wiederhergestellt...",
        "disc_header": "ERKANNTE IPADS (BONJOUR)",
        "btn_rescan": "Neu suchen",
        "scanning": "Suche nach iPads im lokalen WLAN...",
        "no_dev": "Noch kein iPad gefunden — IP-Adresse unten manuell eingeben.",
        "label_ip": "IPAD-IP (KOMMAGETRENNT FÜR MULTI-ROOM)",
        "label_port": "PORT",
        "label_win_src": "WINDOWS-AUDIOQUELLE (WASAPI LOOPBACK)",
        "btn_refresh": "Aktualisieren",
        "no_wasapi": "Kein aktives WASAPI-Audiogerät gefunden",
        "sw_adpcm": "Datensparmodus (ADPCM 4:1 • ~384 kbps)",
        "btn_start_spk": "Lautsprecher-Stream zum iPad starten",
        "btn_stop_spk": "Lautsprecher-Stream stoppen",
        "btn_start": "Streaming zum iPad starten",
        "btn_stop": "Streaming stoppen",
        "mic_header": "EXTERNES IPAD-MIKROFON (VIRTUELLES LINUX-MIKROFON)",
        "mic_status_off": "iPad-Mikrofon aus • Linux-Standardmikrofon",
        "mic_status_restored": "iPad-Mikrofon aus • Standardmikrofon wiederhergestellt",
        "mic_status_activating": "Mikrofon auf dem iPad wird aktiviert ({ip})...",
        "mic_status_connecting": "Mikrofon verbindet mit {ip}:{port}...",
        "mic_status_active": "iPad-Mikrofon aktiv (AEC • Linux-Standard)",
        "mic_status_waiting": "Warte auf iPad-Mikrofon...",
        "mic_status_fail": "Virtuelles PipeWire-Mikrofon konnte nicht erstellt werden",
        "chk_auto_mic": "Als Linux-Standardmikrofon festlegen (wird beim Stoppen/Schließen zurückgesetzt)",
        "label_gain": "Mikrofon-Gain",
        "btn_mic_on": "Externes iPad-Mikrofon aktivieren",
        "btn_mic_off": "Externes iPad-Mikrofon deaktivieren",
        "remote_header": "IPAD-FERNBEDIENUNG (KONTROLLZENTRUM & EQ)",
        "btn_mute": "Stumm",
        "btn_unmute": "Ton ein",
        "warn_ip_title": "IP-Adresse fehlt",
        "warn_ip_msg": "Bitte zuerst ein iPad auswählen oder eine IP-Adresse eingeben.",
        "err_tools_title": "Audio-Werkzeuge fehlen",
        "err_tools_msg": "Bitte zuerst pulseaudio-utils oder pipewire-pulse installieren.",
        "err_mic_tools_msg": "Benötigt 'pactl' und 'pacat' (pulseaudio-utils / pipewire-pulse).",
        "err_win_audio_title": "Kein Audiogerät gefunden",
        "err_win_audio_msg": "Bitte sicherstellen, dass die Windows-Audioausgabe aktiv ist, dann auf Aktualisieren klicken.",
    },
    "ja": {
        "choose_lang_title": "言語を選択",
        "choose_lang_sub": "右上のボタンからいつでも変更できます。",
        "status_ready": "オーディオ送信待機中",
        "status_connecting": "{target} に接続中...",
        "status_connected": "接続済み ({mode}) • {ip}",
        "status_reconnecting": "{ip} に再接続中...",
        "disc_header": "検出された iPad（Bonjour）",
        "btn_rescan": "再検索",
        "scanning": "ローカルWi-FiでiPadを検索中...",
        "no_dev": "iPadが見つかりません — 下にIPアドレスを手動入力できます。",
        "label_ip": "iPad の IPアドレス（カンマ区切りで複数台対応）",
        "label_port": "ポート",
        "label_win_src": "Windows オーディオ出力（WASAPI ループバック）",
        "btn_refresh": "更新",
        "no_wasapi": "有効なWASAPIデバイスが見つかりません",
        "sw_adpcm": "省データモード（ADPCM 4:1 • 約384 kbps）",
        "btn_start_spk": "iPadへスピーカー送信を開始",
        "btn_stop_spk": "スピーカー送信を停止",
        "btn_start": "iPadへストリーミング開始",
        "btn_stop": "ストリーミング停止",
        "mic_header": "iPad 外部マイク（Linux 仮想マイク）",
        "mic_status_off": "iPadマイクオフ • Linux標準マイク使用中",
        "mic_status_restored": "iPadマイクオフ • Linux標準マイクに戻しました",
        "mic_status_activating": "iPadのマイクを有効化中 ({ip})...",
        "mic_status_connecting": "{ip}:{port} のマイクに接続中...",
        "mic_status_active": "iPad外部マイク有効（AEC • Linux標準）",
        "mic_status_waiting": "iPadマイクの起動を待機中...",
        "mic_status_fail": "PipeWire仮想マイクの作成に失敗しました",
        "chk_auto_mic": "Linuxの標準マイクに自動設定（停止・終了時に元へ戻す）",
        "label_gain": "マイクゲイン",
        "btn_mic_on": "iPad 外部マイクをオンにする",
        "btn_mic_off": "iPad 外部マイクをオフにする",
        "remote_header": "iPad リモコン（コントロールセンター音量・EQ）",
        "btn_mute": "ミュート",
        "btn_unmute": "ミュート解除",
        "warn_ip_title": "IPアドレス未入力",
        "warn_ip_msg": "先にiPadを選択するか、IPアドレスを入力してください。",
        "err_tools_title": "オーディオツール不足",
        "err_tools_msg": "先に pulseaudio-utils または pipewire-pulse をインストールしてください。",
        "err_mic_tools_msg": "'pactl' と 'pacat'（pulseaudio-utils / pipewire-pulse）が必要です。",
        "err_win_audio_title": "オーディオデバイス未検出",
        "err_win_audio_msg": "Windowsの音声出力が有効か確認し、「更新」をクリックしてください。",
    },
}


def set_language(code: str) -> str:
    global _CURRENT_LANG
    _CURRENT_LANG = code if code in VALID_CODES else "en"
    return _CURRENT_LANG


def get_language() -> str:
    return _CURRENT_LANG


def t(key: str, **kwargs) -> str:
    text = STRINGS.get(_CURRENT_LANG, STRINGS["en"]).get(key) or STRINGS["en"].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


def show_language_modal(parent, on_select, allow_close: bool = True):
    """KDE Plasma Breeze Dark modal dialog for selecting one of the 4 languages."""
    win = ctk.CTkToplevel(parent)
    win.title(t("choose_lang_title"))
    win.configure(fg_color="#1B1E20")
    win.resizable(False, False)
    win.transient(parent)
    if sys.platform == "win32":
        try:
            win.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
            val = ctypes.c_int(1)
            for attr in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            pass

    w, h = 340, 320
    parent.update_idletasks()
    px = parent.winfo_rootx() + max(0, (parent.winfo_width() - w) // 2)
    py = parent.winfo_rooty() + max(0, (parent.winfo_height() - h) // 2)
    win.geometry(f"{w}x{h}+{px}+{py}")

    if not allow_close:
        win.protocol("WM_DELETE_WINDOW", lambda: None)

    card = ctk.CTkFrame(
        win, fg_color="#232629", border_color="#3A3F45", border_width=1, corner_radius=8
    )
    card.pack(fill="both", expand=True, padx=14, pady=14)

    ctk.CTkLabel(
        card, text=t("choose_lang_title"), text_color="#EFF0F1",
        font=ctk.CTkFont(size=18, weight="bold")
    ).pack(pady=(18, 4))

    ctk.CTkLabel(
        card, text=t("choose_lang_sub"), text_color="#A1A9B1",
        font=ctk.CTkFont(size=11), wraplength=260
    ).pack(pady=(0, 14))

    def _choose(code):
        set_language(code)
        try:
            win.grab_release()
        except Exception:
            pass
        win.destroy()
        on_select(code)

    for code, label, short in LANGUAGES:
        is_sel = (code == _CURRENT_LANG and allow_close)
        btn = ctk.CTkButton(
            card,
            text=f"{label}   ({short})",
            height=40,
            corner_radius=5,
            fg_color="#3DAEE9" if is_sel else "#31363B",
            hover_color="#299AD4" if is_sel else "#3B4248",
            text_color="#FFFFFF" if is_sel else "#EFF0F1",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=lambda c=code: _choose(c),
        )
        btn.pack(fill="x", padx=20, pady=5)

    win.lift()
    win.focus_force()
    try:
        win.grab_set()
    except Exception:
        pass
