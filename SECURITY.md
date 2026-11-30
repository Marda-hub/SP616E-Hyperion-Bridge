# Security Policy / Güvenlik Politikası

## Security Architecture (English)

**SP616E Bridge** is designed as a 100% offline, minimal-privilege desktop utility:

1. **Strict Network Isolation:**
   - Listens **only** on `127.0.0.1` (IPv4 loopback) with `SO_EXCLUSIVEADDRUSE` enabled (`SO_REUSEADDR` disabled).
   - Non-loopback bind addresses (such as `0.0.0.0`) are rejected by both runtime schema validation and the AST static security test suite (`tests/test_security_static.py`).
   - Zero outbound network requests, zero telemetry, zero auto-updaters, and zero HTTP client libraries (`urllib`, `requests`, `http.client` are banned by CI).
2. **Code Injection & Persistence Safeguards:**
   - Dynamic execution and unsafe deserialization (`eval`, `exec`, `compile`, `pickle`, `marshal`, `subprocess`, `os.system`) are strictly banned and enforced in CI.
   - Configuration lives exclusively in `%APPDATA%\SP616EBridge\config.json` (max `16 KB`), validated against a strict allowlist/type/regex schema (`^COM([1-9][0-9]{0,2})$` for serial ports, finite numeric bounds, no unknown keys) and written atomically.
   - Logs are retained only in an in-memory ring buffer (last 200 events) and are never written to disk.
3. **Least Privilege:**
   - No Administrator / UAC elevation is requested or required.
   - Optional Windows startup registration writes only a strictly quoted `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` entry via the native `winreg` API.

### Verifying Downloaded Releases

Always verify the SHA-256 hash of `SP616EBridge.exe` against `SHA256SUMS.txt` published alongside each GitHub Release:

```powershell
Get-FileHash .\SP616EBridge.exe -Algorithm SHA256
```

### Reporting a Vulnerability

If you discover a security issue, please use **GitHub Private Vulnerability Reporting** under the repository's **Security -> Advisories** tab rather than opening a public issue.

---

## Güvenlik Mimarisi (Türkçe)

**SP616E Bridge**, %100 çevrimdışı ve en az yetki ilkesiyle çalışan bir Windows yardımcı aracı olarak tasarlanmıştır:

1. **Tam Ağ İzolasyonu:** Yalnızca `127.0.0.1` loopback arayüzünü `SO_EXCLUSIVEADDRUSE` korumasıyla dinler. Dış ağ bağlantısı, telemetri veya güncelleme denetimi kesinlikle yoktur.
2. **Kod Enjeksiyonu Koruması:** `eval`, `exec`, `pickle`, `subprocess` ve ağ kütüphaneleri yasaktır; CI aşamasında AST tabanlı statik güvenlik kapısı (`tests/test_security_static.py`) ile otomatik denetlenir.
3. **En Az Yetki & Katı Şema:** Yönetici (UAC) yetkisi istemez. Ayarlar `%APPDATA%\SP616EBridge\config.json` içinde katı şema doğrulamasıyla (maks `16 KB`, `COM1..COM999` regex, bilinmeyen anahtar reddi) saklanır.

### Sürüm Doğrulama ve Zafiyet Bildirimi
İndirdiğiniz `.exe` dosyasının bütünlüğünü Release sayfasındaki `SHA256SUMS.txt` ile doğrulayın:

```powershell
Get-FileHash .\SP616EBridge.exe -Algorithm SHA256
```

Güvenlik açığı bildirimi için herkese açık Issue yerine GitHub deposundaki **Security -> Advisories (Private Vulnerability Reporting)** kanalını kullanın.
