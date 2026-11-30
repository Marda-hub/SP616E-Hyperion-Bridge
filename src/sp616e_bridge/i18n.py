"""Bilingual (Turkish / English) localization dictionary and instant observer manager."""

from __future__ import annotations

import threading
from typing import Callable

from .config import ALLOWED_LANGUAGES

LanguageListener = Callable[[str], None]

TRANSLATIONS: dict[str, dict[str, str]] = {
    "tr": {
        "app_title": "SP616E Bridge",
        "tab_dashboard": "Köprü & İzleme",
        "tab_ambient": "Sabit & Ambiyans",
        "tab_config": "Ayarlar & Protokol",
        "tab_logs": "Tanılama Günlüğü",
        "badge_stopped": "DURDURULDU",
        "badge_streaming": "AKTİF: {port} @ {baud}",
        "badge_idle": "BEKLEMEDE: {port}",
        "badge_static": "SABİT IŞIK: {port}",
        "badge_connecting": "BAĞLANIYOR: {port}",
        "badge_serial_error": "PORT HATASI: {port}",
        "badge_udp_error": "UDP HATASI: {udp_port}",
        "dash_status_stopped": "Durum: Köprü durduruldu.",
        "dash_status_streaming": "Durum: Hyperion verisi aktarılıyor (127.0.0.1:{udp_port} -> {port})",
        "dash_status_idle": "Durum: {port} bağlı — Hyperion verisi bekleniyor (LED'ler kapalı).",
        "dash_status_connecting": "Durum: {port} seri portuna bağlanılıyor...",
        "dash_status_serial_error": "Durum: {port} bağlantısı bekleniyor / yeniden deneniyor.",
        "dash_status_udp_error": "Durum: UDP {udp_port} portu başlatılamadı!",
        "btn_start_bridge": "Köprüyü Başlat",
        "btn_stop_bridge": "Köprüyü Durdur",
        "metric_udp_title": "GELEN UDP HIZI",
        "metric_udp_sub": "Toplam {count} geçerli paket",
        "metric_serial_title": "SERİ YAZIM HIZI",
        "metric_serial_sub": "{filtered} aynı kare atlandı",
        "metric_skip_title": "ATLANAN / UYUMSUZ",
        "metric_skip_sub": "{skipped} meşgul / {mismatch} boyut hatası",
        "metric_load_title": "SERİ HAT DOLULUĞU",
        "metric_load_sub": "{kbps:.1f} KB/s (115200 sınırına göre)",
        "warn_mismatch": "Uyarı: Hyperion {got} bayt gönderiyor, beklenen {expected} bayt ({leds} LED).",
        "warn_udp_error": "Hata: {err}",
        "test_card_title": "Hızlı Donanım LED Testi (Hyperion verisini geçici duraklatır)",
        "test_active_note": "Donanım test modu aktif — canlı akış duraklatıldı.",
        "btn_test_red": "Kırmızı",
        "btn_test_green": "Yeşil",
        "btn_test_blue": "Mavi",
        "btn_test_white": "Beyaz",
        "btn_test_off": "LED'leri Kapat",
        "btn_test_resume": "Canlı Akışa Dön",
        "footer_info": "Hedef: 127.0.0.1:{udp_port}  |  Protokol: AmbiLed ({frame_bytes}B)  |  Sadece Yerel",
        "cfg_quick_title": "Hızlı Donanım ve Davranış Ayarları",
        "cfg_com_port": "COM Port:",
        "cfg_btn_refresh": "Yenile",
        "cfg_baud_rate": "Baudrate:",
        "cfg_led_count": "LED Sayısı:",
        "cfg_color_order": "Renk Sırası:",
        "cfg_brightness": "Parlaklık Limiti:",
        "cfg_auto_connect": "Açılışta köprüyü otomatik başlat",
        "cfg_minimize_tray": "Kapatınca (X) Sistem Tepsisine küçült",
        "cfg_start_windows": "Windows ile birlikte tepside (--minimized) başlat",
        "cfg_blackout_exit": "Uygulama kapanırken LED'leri söndür (Blackout)",
        "cfg_json_title": "Katı Şemalı JSON & Protokol Düzenleyici (Çevrimdışı / Güvenli)",
        "cfg_status_valid": "Durum: Şema geçerli.",
        "cfg_status_saved": "Durum: Ayarlar doğrulandı ve kaydedildi.",
        "cfg_status_reset": "Durum: Fabrika ayarlarına (SP616E varsayılanı) sıfırlandı.",
        "cfg_status_error": "Doğrulama Hatası ({field}): {reason}",
        "cfg_btn_reset": "Varsayılana Sıfırla",
        "cfg_btn_save": "Doğrula ve Kaydet",
        "cfg_reset_dialog_title": "Fabrika Ayarlarına Sıfırla",
        "cfg_reset_dialog_body": "Tüm protokol ve donanım ayarları SP616E varsayılanlarına döndürülsün mü?",
        "cfg_btn_confirm": "Evet, Sıfırla",
        "cfg_btn_cancel": "İptal",
        "logs_header": "Bellek İçi Tanılama Günlüğü (Son 200 Olay — Diske Yazılmaz)",
        "logs_btn_copy": "Günlüğü Kopyala",
        "logs_btn_clear": "Temizle",
        "logs_copied": "Panoya Kopyalandı",
        "tray_show_hide": "Pencereyi Göster / Gizle",
        "tray_start": "Köprüyü Başlat",
        "tray_stop": "Köprüyü Durdur",
        "tray_static_last": "Sabit Işık (Son Renk)",
        "tray_resume_live": "Canlı Akışa Dön",
        "tray_blackout": "LED'leri Kapat (Blackout)",
        "tray_quit": "Tamamen Çık",
        "single_instance_title": "SP616E Bridge Zaten Çalışıyor",
        "single_instance_msg": "SP616E Bridge zaten arka planda çalışıyor. Sistem tepsisinden (sağ alt) pencereyi açabilirsiniz.",
        "amb_mode_live": "Mod: Hyperion Canlı Akışı Aktif",
        "amb_mode_static": "Mod: Sabit Aydınlatma ({hex}, %{pct})",
        "amb_mode_blackout": "Mod: Sabit Kapatma (LED'ler Kapalı)",
        "amb_mode_stopped": "Mod: Köprü Durduruldu (Renk seçince otomatik başlar)",
        "amb_btn_resume": "Canlı Akışa Dön",
        "amb_btn_off": "LED'leri Kapat",
        "amb_kelvin_title": "Ambiyans Işıkları (Kelvin)",
        "amb_classic_title": "Klasik Sabit Renkler",
        "amb_custom_title": "Özel Renk Seçici & Parlaklık",
        "amb_hex_label": "Hex (#RRGGBB):",
        "amb_btn_picker": "Renk Paleti Aç...",
        "amb_btn_apply": "Rengi Uygula",
        "amb_brightness": "Ambiyans Parlaklığı:",
        "amb_invalid_hex": "Geçersiz renk kodu. Örnek: #FFB46B",
        "amb_k_1800": "Kehribar (1800K)",
        "amb_k_2200": "Sinema Loş (2200K)",
        "amb_k_2700": "Sıcak Beyaz (2700K)",
        "amb_k_3200": "Yumuşak Beyaz (3200K)",
        "amb_k_4000": "Doğal Beyaz (4000K)",
        "amb_k_5500": "Gün Işığı (5500K)",
        "amb_k_6500": "Soğuk Beyaz (6500K)",
        "amb_c_red": "Kırmızı",
        "amb_c_green": "Yeşil",
        "amb_c_blue": "Mavi",
        "amb_c_turquoise": "Turkuaz",
        "amb_c_pink": "Pembe",
        "amb_c_orange": "Turuncu",
        "amb_c_purple": "Mor",
    },
    "en": {
        "app_title": "SP616E Bridge",
        "tab_dashboard": "Bridge & Monitor",
        "tab_ambient": "Ambient & Colors",
        "tab_config": "Config & Protocol",
        "tab_logs": "Diagnostics Log",
        "badge_stopped": "STOPPED",
        "badge_streaming": "ACTIVE: {port} @ {baud}",
        "badge_idle": "IDLE: {port}",
        "badge_static": "STATIC: {port}",
        "badge_connecting": "CONNECTING: {port}",
        "badge_serial_error": "PORT ERROR: {port}",
        "badge_udp_error": "UDP ERROR: {udp_port}",
        "dash_status_stopped": "Status: Bridge is stopped.",
        "dash_status_streaming": "Status: Streaming Hyperion frames (127.0.0.1:{udp_port} -> {port})",
        "dash_status_idle": "Status: {port} connected — waiting for Hyperion data (LEDs off).",
        "dash_status_connecting": "Status: Opening serial port {port}...",
        "dash_status_serial_error": "Status: Waiting for {port} / auto-reconnecting.",
        "dash_status_udp_error": "Status: Failed to bind UDP port {udp_port}!",
        "btn_start_bridge": "Start Bridge",
        "btn_stop_bridge": "Stop Bridge",
        "metric_udp_title": "INCOMING UDP RATE",
        "metric_udp_sub": "{count} valid packets total",
        "metric_serial_title": "SERIAL WRITE RATE",
        "metric_serial_sub": "{filtered} duplicate frames skipped",
        "metric_skip_title": "SKIPPED / MISMATCH",
        "metric_skip_sub": "{skipped} busy / {mismatch} size errors",
        "metric_load_title": "SERIAL LINE LOAD",
        "metric_load_sub": "{kbps:.1f} KB/s (of 115200 cap)",
        "warn_mismatch": "Warning: Hyperion sends {got} bytes, expected {expected} bytes ({leds} LEDs).",
        "warn_udp_error": "Error: {err}",
        "test_card_title": "Quick Hardware LED Test (pauses Hyperion stream briefly)",
        "test_active_note": "Hardware test mode active — live stream paused.",
        "btn_test_red": "Red",
        "btn_test_green": "Green",
        "btn_test_blue": "Blue",
        "btn_test_white": "White",
        "btn_test_off": "Turn Off LEDs",
        "btn_test_resume": "Resume Stream",
        "footer_info": "Target: 127.0.0.1:{udp_port}  |  Protocol: AmbiLed ({frame_bytes}B)  |  Localhost Only",
        "cfg_quick_title": "Quick Hardware & Behavior Settings",
        "cfg_com_port": "COM Port:",
        "cfg_btn_refresh": "Refresh",
        "cfg_baud_rate": "Baudrate:",
        "cfg_led_count": "LED Count:",
        "cfg_color_order": "Color Order:",
        "cfg_brightness": "Brightness Limit:",
        "cfg_auto_connect": "Auto-start bridge on launch",
        "cfg_minimize_tray": "Minimize to System Tray on close (X)",
        "cfg_start_windows": "Start with Windows minimized to tray (--minimized)",
        "cfg_blackout_exit": "Turn off LEDs on application exit (Blackout)",
        "cfg_json_title": "Strict Schema JSON & Protocol Editor (Offline / Safe)",
        "cfg_status_valid": "Status: Schema is valid.",
        "cfg_status_saved": "Status: Settings validated and saved.",
        "cfg_status_reset": "Status: Restored to SP616E factory defaults.",
        "cfg_status_error": "Validation Error ({field}): {reason}",
        "cfg_btn_reset": "Reset to Defaults",
        "cfg_btn_save": "Validate & Save",
        "cfg_reset_dialog_title": "Reset to Factory Defaults",
        "cfg_reset_dialog_body": "Reset all protocol and hardware settings back to SP616E defaults?",
        "cfg_btn_confirm": "Yes, Reset",
        "cfg_btn_cancel": "Cancel",
        "logs_header": "In-Memory Diagnostics Log (Last 200 Events — Never Written to Disk)",
        "logs_btn_copy": "Copy Logs",
        "logs_btn_clear": "Clear",
        "logs_copied": "Copied",
        "tray_show_hide": "Show / Hide Window",
        "tray_start": "Start Bridge",
        "tray_stop": "Stop Bridge",
        "tray_static_last": "Static Light (Last Color)",
        "tray_resume_live": "Resume Live Stream",
        "tray_blackout": "Turn Off LEDs (Blackout)",
        "tray_quit": "Quit Completely",
        "single_instance_title": "SP616E Bridge Already Running",
        "single_instance_msg": "SP616E Bridge is already running in the background. You can open it from the system tray.",
        "amb_mode_live": "Mode: Hyperion Live Stream Active",
        "amb_mode_static": "Mode: Static Lighting ({hex}, {pct}%)",
        "amb_mode_blackout": "Mode: Static Blackout (LEDs Off)",
        "amb_mode_stopped": "Mode: Bridge Stopped (auto-starts when a color is picked)",
        "amb_btn_resume": "Resume Live Stream",
        "amb_btn_off": "Turn Off LEDs",
        "amb_kelvin_title": "Ambient Lights (Kelvin)",
        "amb_classic_title": "Classic Solid Colors",
        "amb_custom_title": "Custom Color Picker & Brightness",
        "amb_hex_label": "Hex (#RRGGBB):",
        "amb_btn_picker": "Open Color Picker...",
        "amb_btn_apply": "Apply Color",
        "amb_brightness": "Ambient Brightness:",
        "amb_invalid_hex": "Invalid hex color. Example: #FFB46B",
        "amb_k_1800": "Amber (1800K)",
        "amb_k_2200": "Cinema Dim (2200K)",
        "amb_k_2700": "Warm White (2700K)",
        "amb_k_3200": "Soft White (3200K)",
        "amb_k_4000": "Natural White (4000K)",
        "amb_k_5500": "Daylight (5500K)",
        "amb_k_6500": "Cool White (6500K)",
        "amb_c_red": "Red",
        "amb_c_green": "Green",
        "amb_c_blue": "Blue",
        "amb_c_turquoise": "Turquoise",
        "amb_c_pink": "Pink",
        "amb_c_orange": "Orange",
        "amb_c_purple": "Purple",
    },
}


class Translator:
    """Thread-safe translation lookup and live language-change publisher."""

    def __init__(self, language: str = "tr") -> None:
        norm = language.strip().lower()
        self._language: str = norm if norm in ALLOWED_LANGUAGES else "tr"
        self._lock = threading.Lock()
        self._listeners: list[LanguageListener] = []

    @property
    def language(self) -> str:
        with self._lock:
            return self._language

    def set_language(self, language: str) -> None:
        norm = language.strip().lower()
        if norm not in ALLOWED_LANGUAGES:
            raise ValueError(f"Unsupported language: {language}")
        with self._lock:
            if self._language == norm:
                return
            self._language = norm
            listeners = list(self._listeners)
        for cb in listeners:
            cb(norm)

    def t(self, key: str, **kwargs: object) -> str:
        with self._lock:
            lang = self._language
        template = TRANSLATIONS[lang][key]
        return template.format(**kwargs) if kwargs else template

    def subscribe(self, callback: LanguageListener) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._listeners:
                    self._listeners.remove(callback)

        return unsubscribe
