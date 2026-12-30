# SP616E Bridge

Offline, ultra-low-latency **Hyperion.NG (`udpraw`) -> SP616E (`AmbiLed` / CH340)** USB serial bridge for Windows 11.

Built to completely replace laggy or freezing vendor software (such as AmbiBox) with a deterministic, zero-telemetry Windows 11 desktop utility.

---

## Türkçe Kılavuz

### Özellikler
- **Sıfır Gecikmeli Çekirdek Motor:** `select` tabanlı UDP dinleme, taşma korumalı buffer draining (`MAX_DRAIN_PACKETS = 256`) ve `out_waiting > 0` durumunda yarım kare/renk kaymasını önleyen güvenli kare atlama (**Frame Skip**).
- **Donanımsal UART & WS2812B Zamanlaması:** 110 LED @ `115200` baud için kareler arasına otomatik `~34 ms` koruma aralığı koyarak CH340 sürücüsü ve SP616E mikrodenetleyicisinin boğulmasını engeller.
- **AmbiLed Protokolü & Tek Geçişli Dönüşüm:** `0xFF -> 0xFE` bayt kırpması, paket sonu `0xFF`, isteğe bağlı renk sırası (`PASSTHROUGH`, `RGB`, `GRB`, `BGR`, vb.) ve yüzde bazlı parlaklık sınırlayıcı.
- **Akıllı Filtreleme & Watchdog:** Aynı karelerde seri hattı meşgul etmeyen Duplicate Filtering + `keepalive_interval` tazeleme; Hyperion durduğunda LED'leri otomatik söndüren bağımsız **Idle Watchdog**.
- **Sabit & Ambiyans Modu:** Kelvin (1800K–6500K) ambiyans ışıkları, klasik sabit renkler, özel RGB / `#RRGGBB` renk seçici, WS2812B Gamma 2.2 kalibrasyonu ve USB yeniden bağlanmada kalıcı sabit mod.
- **Windows 11 Koyu Tema & Çift Dil:** Göz yormayan mat koyu gri (`#1E1E1E` / `#252526`) arayüz, anlık **TR / EN** geçişi, dinamik renkli Sistem Tepsisi ikonu ve donanım LED test butonları.
- **%100 Çevrimdışı & Güvenli:** Yalnızca `127.0.0.1` dinler, yönetici yetkisi (UAC) istemez, ayarları `%APPDATA%\SP616EBridge\config.json` altında katı şema doğrulamasıyla saklar.

### Önerilen Hyperion.NG Ayarları
1. **LED Donanımı -> Kontrolcü Türü:** `udpraw`
2. **Hedef IP / Port:** `127.0.0.1` : `5568`
3. **Renk Sırası:** `GRB` *(SP616E Bridge varsayılan `PASSTHROUGH` modunda baytları doğrudan aktarır)*
4. **Ekran Yakalama:** `DXGI DDA`, `30 FPS`, `Decimation: 16`

> [!NOTE]
> **Kullanım (Taşınabilir `.exe`):** `SP616EBridge.exe` kurulum gerektirmeyen taşınabilir tek dosyadır. *"Windows ile birlikte başlat"* seçeneğini kullanacaksanız, dosyayı `İndirilenler` yerine kalıcı bir klasöre (ör. `Belgeler\SP616EBridge\`) koyup oradan çalıştırmanız önerilir.

> [!TIP]
> **5V Güç / USB Kopma İpucu:** 110 adet LED tam beyazda 5A'e yakın akım çekebilir. 5V 2A–3A adaptörlerde voltaj çökmesine bağlı CH340 USB kopmasını önlemek için **Ayarlar & Protokol** sekmesinden **Parlaklık Limiti**ni `%55 – %65` aralığında kullanmanız önerilir.

### Kaynak Koddan `.exe` Derleme (3 Komut)
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements-dev.txt
.\.venv\Scripts\pyinstaller.exe --clean --noconfirm SP616EBridge.spec
```
Çıktı dosyası: `dist\SP616EBridge.exe`

### Windows Defender SmartScreen ve SHA-256 Doğrulama
Açık kaynaklı bağımsız `.exe` dosyaları ticari kod imzalama sertifikası içermediği için Windows Defender SmartScreen ilk açılışta *"Windows bilgisayarınızı korudu"* uyarısı gösterebilir. Her sürüm GitHub Actions tarafından şeffaf biçimde kaynak koddan derlenir. İndirdiğiniz dosyanın bütünlüğünü Release sayfasındaki `SHA256SUMS.txt` ile doğrulayabilirsiniz:

```powershell
Get-FileHash .\SP616EBridge.exe -Algorithm SHA256
```

İsteğe bağlı olarak GitHub CLI ile **SLSA Build Provenance** kanıtını da doğrulayabilirsiniz (`v1.0.1` ve sonrası):

```powershell
gh attestation verify .\SP616EBridge.exe --repo Marda-hub/SP616E-Hyperion-Bridge
```

---

## English Guide

### Key Features
- **Deterministic Low-Latency Engine:** OS `select`-based UDP polling, bounded buffer draining (`MAX_DRAIN_PACKETS = 256`), and non-destructive frame skipping when `ser.out_waiting > 0` to prevent mid-frame color glitches.
- **Hardware UART & WS2812B Pacing:** Enforces a dynamic `~34 ms` spacing floor for 110 LEDs @ `115200` baud and graceful `SerialTimeoutException` recovery so the CH340 adapter never saturates.
- **Single-Pass AmbiLed Encoder:** Combines brightness scaling and `0xFF -> 0xFE` byte clamping into one 256-byte lookup table (`bytes.translate`), supporting `PASSTHROUGH` and explicit RGB/GRB/BGR channel mapping.
- **Smart Filtering & Watchdog:** Skips identical consecutive frames with periodic `keepalive_interval` refresh, plus an independent idle watchdog that turns LEDs off cleanly when Hyperion stops.
- **Ambient & Solid Color Mode:** Kelvin presets (1800K–6500K), classic solid colors, custom RGB / `#RRGGBB` color picker, WS2812B Gamma 2.2 calibration, and persistent state across USB reconnects.
- **Windows 11 Dark Utility UI & System Tray:** Matte dark palette (`#1E1E1E` / `#252526`), instant **TR / EN** switching, strict-schema JSON & protocol editor, hardware LED test buttons, and dynamic tray status icons.
- **100% Offline & Least-Privilege:** Strictly binds `127.0.0.1` (`SO_EXCLUSIVEADDRUSE`), requires zero admin/UAC privileges, and stores validated config at `%APPDATA%\SP616EBridge\config.json`.

### Recommended Hyperion.NG Settings
1. **LED Hardware -> Controller Type:** `udpraw`
2. **Target IP / Port:** `127.0.0.1` : `5568`
3. **Color Order:** `GRB` *(SP616E Bridge `PASSTHROUGH` forwards bytes directly with zero overhead)*
4. **Screen Capture:** `DXGI DDA`, `30 FPS`, `Decimation: 16`

> [!NOTE]
> **Usage (Portable `.exe`):** `SP616EBridge.exe` is a portable single-file executable requiring no installation. If you enable *Start with Windows*, place the file in a permanent folder (e.g., `Documents\SP616EBridge\`) before turning it on.

> [!TIP]
> **Power & USB Stability Tip:** 110 LEDs at full white can draw up to ~5A. On 5V 2A–3A power bricks, setting **Brightness Limit** to `55% – 65%` in **Config & Protocol** avoids 5V brownouts that can reset the CH340 USB controller.

### Building from Source (3 Commands)
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements-dev.txt
.\.venv\Scripts\pyinstaller.exe --clean --noconfirm SP616EBridge.spec
```
Output executable: `dist\SP616EBridge.exe`

### SmartScreen Transparency & SHA-256 Verification
Because open-source community releases are not signed with a paid commercial EV certificate, Windows SmartScreen may display an "Unknown Publisher" prompt on first launch. Every release binary is compiled cleanly on GitHub Actions from public source; verify your download against `SHA256SUMS.txt`:

```powershell
Get-FileHash .\SP616EBridge.exe -Algorithm SHA256
```

Optionally, verify the **SLSA Build Provenance** attestation with the GitHub CLI (`v1.0.1` and later):

```powershell
gh attestation verify .\SP616EBridge.exe --repo Marda-hub/SP616E-Hyperion-Bridge
```

---

## License
Released under the [MIT License](LICENSE).
