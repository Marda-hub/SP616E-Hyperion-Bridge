# Security Policy / Güvenlik Politikası

## Security Architecture (English)

**SP616E Bridge** is designed as a 100% offline, minimal-privilege Windows 11 desktop utility:

1. **Strict Network Isolation:**
   - Listens **only** on `127.0.0.1` (IPv4 loopback) with `SO_EXCLUSIVEADDRUSE` enabled (`SO_REUSEADDR` disabled and banned by AST static checks).
   - Non-loopback bind addresses (such as `0.0.0.0` or `::`) are rejected by both runtime schema validation and the AST static security test suite (`tests/test_security_static.py`).
   - Zero outbound network requests, zero telemetry, zero auto-updaters; outbound socket calls (`connect`, `connect_ex`, `create_connection`) and HTTP/TLS/mail/network libraries (`urllib`, `requests`, `http`, `ssl`, `ftplib`, `smtplib`, etc.) are banned by CI.
2. **Code Injection, DLL & Persistence Safeguards:**
   - Dynamic execution and unsafe deserialization (`eval`, `exec`, `compile`, `__import__`, `importlib`, `pickle`, `marshal`, `shelve`, `subprocess`, `os.system`) are strictly banned and enforced in CI.
   - `ctypes` DLL loading is AST-allowlisted strictly to the Windows KnownDLL `kernel32`, with explicit 64-bit `wintypes.HANDLE` signatures.
3. **Configuration & Memory Safety:**
   - Configuration lives exclusively in `%APPDATA%\SP616EBridge\config.json` (max `16 KB`), validated against a strict allowlist/type/regex schema (`^COM([1-9][0-9]{0,2})$` for serial ports, finite numeric bounds, no unknown keys).
   - File access rejects symlinks, uses TOCTOU-safe bounded reads (`MAX_CONFIG_BYTES + 1`), blocks deeply nested JSON (`RecursionError` guard), writes atomically via exclusive temporary files (`NamedTemporaryFile` / `os.replace`) with cleanup on failure, and keeps secondary single-instance language lookups strictly read-only.
   - Diagnostic logs are retained only in a rate-limited, in-memory ring buffer (last 200 events, truncated to 512 chars per entry) and are never written to disk.
4. **Least Privilege:**
   - No Administrator / UAC elevation is requested or required.
   - Optional Windows startup registration writes only a strictly quoted, drive-rooted local `.exe` path (rejecting UNC paths, `%` expansion, and control characters) to `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` via the native `winreg` API.
   - Single-instance locking uses a per-session `Local\` named mutex requiring zero elevated privileges.
5. **Supply-Chain & Release Integrity:**
   - GitHub Actions CI splits least-privilege jobs (`test-and-security` and `build-exe` run with `contents: read`; publishing is isolated to a dedicated tag-only `release` job) using commit-SHA-pinned official `actions/*` steps.
   - Releases are compiled with `upx=False` and normalized relative bytecode paths (no local user paths embedded), verified via `SHA256SUMS.txt` before publishing, and signed with mandatory **SLSA Build Provenance** (`actions/attest-build-provenance`, Sigstore/Rekor) starting from `v1.0.1`.
   - Dependency vulnerability monitoring is automated via Dependabot (`target-branch: "develop"`).

### Verifying Downloaded Releases

Always verify the SHA-256 hash of `SP616EBridge.exe` against `SHA256SUMS.txt` published alongside each GitHub Release:

```powershell
Get-FileHash .\SP616EBridge.exe -Algorithm SHA256
```

You can also verify the cryptographic **SLSA Build Provenance** attestation (available from `v1.0.1` onward) using the GitHub CLI:

```powershell
gh attestation verify .\SP616EBridge.exe --repo Marda-hub/SP616E-Hyperion-Bridge
```

### Reporting a Vulnerability

If you discover a security issue, please use **GitHub Private Vulnerability Reporting** under the repository's **Security -> Advisories** tab rather than opening a public issue.

---

## Güvenlik Mimarisi (Türkçe)

**SP616E Bridge**, %100 çevrimdışı ve en az yetki ilkesiyle çalışan bir Windows 11 yardımcı aracı olarak tasarlanmıştır:

1. **Tam Ağ İzolasyonu:** Yalnızca `127.0.0.1` loopback arayüzünü `SO_EXCLUSIVEADDRUSE` korumasıyla dinler. `SO_REUSEADDR`, giden soket çağrıları (`connect`, `connect_ex`, `create_connection`), `http`/`ssl`/`requests`/`urllib` kütüphaneleri, telemetri ve otomatik güncelleme kesinlikle yoktur; CI'da AST tabanlı statik kapıyla zorunlu denetlenir.
2. **Kod Enjeksiyonu & DLL Güvenliği:** `eval`, `exec`, `compile`, `__import__`, `importlib`, `pickle`, `marshal`, `subprocess` ve `os.system` yasaktır. `ctypes` DLL yüklemesi yalnızca Windows KnownDLL olan `kernel32` ile (64-bit `HANDLE` imzalı) AST izin listesinde sınırlandırılmıştır.
3. **Yapılandırma & Bellek Güvenliği:** Ayarlar `%APPDATA%\SP616EBridge\config.json` (maks `16 KB`) altında katı şema doğrulamasıyla (`COM1..COM999` regex, sonlu sayısal sınırlar, bilinmeyen anahtar reddi) saklanır. Sembolik bağ (symlink) reddi, TOCTOU korumalı sınırlı okuma, derin iç içe JSON (`RecursionError`) koruması, özel geçici dosya ile atomik yazım (`O_EXCL` / hata temizliği) ve 2. örnek için salt-okunur dil okuma uygulanır. Loglar yalnızca bellekteki 200 olaylık halka tamponda (kayıt başına maks 512 karakter) tutulur ve diske yazılmaz.
4. **En Az Yetki & Başlangıç Kaydı:** Yönetici (UAC) yetkisi gerekmez. İsteğe bağlı `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` kaydı yalnızca yerel sürücü köklü ve tırnaklı `.exe` yollarını kabul eder (UNC ağ yolları, `%` genişletmesi ve kontrol karakterleri reddedilir).
5. **Tedarik Zinciri & Sürüm Bütünlüğü:** CI iş akışında test ve `.exe` derleme adımları yalnızca `contents: read` yetkisiyle çalışır; yayınlama ayrı `release` job'ına izole edilmiştir. Resmi `actions/*` eylemleri tam commit SHA ile sabitlidir, `upx=False` kullanılır, `v1.0.1` sürümünden itibaren zorunlu **SLSA Build Provenance** (`actions/attest-build-provenance`, Sigstore/Rekor) üretilir ve bağımlılıklar Dependabot ile izlenir.

### Sürüm Doğrulama ve Zafiyet Bildirimi
İndirdiğiniz `.exe` dosyasının bütünlüğünü Release sayfasındaki `SHA256SUMS.txt` ile doğrulayın:

```powershell
Get-FileHash .\SP616EBridge.exe -Algorithm SHA256
```

GitHub CLI ile kriptografik **SLSA Build Provenance** kanıtını da doğrulayabilirsiniz (`v1.0.1` ve sonrası):

```powershell
gh attestation verify .\SP616EBridge.exe --repo Marda-hub/SP616E-Hyperion-Bridge
```

Güvenlik açığı bildirimi için herkese açık Issue yerine GitHub deposundaki **Security -> Advisories (Private Vulnerability Reporting)** kanalını kullanın.
