# SP616E Bridge — Mimari Plan ve Uygulama Taslağı (`PLAN.md`)

> **Proje Deposu:** `SP616E-Hyperion-Bridge` (Önce Private geliştirme -> Güvenlik denetimi sonrası Public yayın)
> **Uygulama Adı:** SP616E Bridge
> **Hedef Platform:** Windows 11 (x64), Python 3.11+ / Tek Parça `.exe` (`PyInstaller`)
> **Amaç:** Windows 11 üzerinde donma ve yüksek gecikme yaratan AmbiBox yazılımını tamamen devre dışı bırakarak, Hyperion.NG `udpraw` çıkışından gelen ham LED verilerini sıfır ağ/telemetri ayak izi ve minimum gecikmeyle SP616E (CH340) AmbiLed seri port protokolüne çeviren, deterministik ve güvenli bir masaüstü köprü uygulaması geliştirmek.

> [!NOTE]
> **Bekleyen Sürüm Notu (`develop` -> Sonraki Sürüm `v1.0.2`):** `develop` dalında `engine.py` yeniden bağlanma / `SerialTimeoutException` iyileştirmeleri ve belge senkronizasyonu hazırdır. Hazır olduğunda `develop -> main` PR'ı birleştirilip `v1.0.2` etiketi kesilerek yeni SLSA kanıtlı `.exe` yayınlanabilir.

---

## 1. Proje Özeti, Hedefler ve Doğrulanmış Donanım Profili

### 1.1 Problem ve Çözüm Yaklaşımı
* **Problem:** AmbiBox yazılımının Windows 11 üzerinde pencere odak kayıplarında donması, yüksek gecikme üretmesi ve modern DXGI Desktop Duplication yakalama hatlarında kararsız çalışması.
* **Çözüm:** Ekran yakalama ve renk hesaplama görevini **Hyperion.NG** (DXGI DDA, 30 FPS, Decimation 16) üzerinde tutup, yalnızca `127.0.0.1:5568` `udpraw` paketlerini USB seri porta çeviren hafif, tamamen çevrimdışı (offline) bir yerel köprü (`SP616E Bridge`) çalıştırmak.

### 1.2 Doğrulanmış Donanım ve Sistem Profili

| Bileşen | Doğrulanmış Değer | Teknik Not |
| :--- | :--- | :--- |
| **LED Kontrolcü** | SP616E (USB-SERIAL CH340, VID `1A86` / PID `7523`) | Varsayılan port `COM5` (otomatik CH340 tarama destekli) |
| **Seri Port Hızı** | `115200` baud, 8N1 (akış kontrolsüz) | Teorik maksimum bant genişliği: **11.520 B/s** |
| **LED Yapısı** | `110` LED (Üst: 35, Alt: 35, Sol: 20, Sağ: 20) | Her LED 3 bayt (GRB) = **330 bayt** ham veri |
| **Protokol (AmbiLed)** | `0xFF` -> `0xFE` clamp + paket sonu `0xFF` | Kare başına **331 bayt**; 30 FPS'te **9.930 B/s (%86.2 hat doluluğu)** |
| **Hyperion.NG Girişi** | `udpraw` -> `127.0.0.1:5568` | DXGI DDA, 30 FPS, Decimation 16, yalnızca loopback |
| **Zamanlama (Doğrulanmış)** | `IDLE_TIMEOUT = 3.0s`, `KEEPALIVE = 1.0s` | Canlı donanım üzerinde doğrulanmış referans değerler |

### 1.3 Teknoloji Yığını ve Tasarım Felsefesi
* **Çekirdek & UI Kütüphaneleri:**
  * Python `3.11+`
  * `CustomTkinter` (Mat koyu gri `#1E1E1E` / `#252526` Windows 11 yerel araç estetiği; mor/neon gradyan kesinlikle kullanılmaz)
  * `pystray` + `Pillow` (Sistem Tepsisi ve dinamik durum ikonları)
  * `pyserial` (Seri port haberleşmesi ve `list_ports` ile CH340 tespiti)
  * `PyInstaller` (Tek parça `--onefile --noconsole` Windows `.exe`)
  * `pytest` (Birim, motor simülasyonu ve statik güvenlik testleri)
* **Minimal Bağımlılık Prensibi:** Harici hiçbir HTTP, ağ, telemetri, otomatik güncelleme veya ağır doğrulama kütüphanesi (`requests`, `urllib3`, `pydantic` vb.) projeye eklenmez. Tüm JSON şema doğrulaması ve Windows API çağrıları Python standart kütüphanesi (`json`, `re`, `ctypes`, `winreg`) ile yazılır.
* **Çift Dil (TR/EN) ve En Az Yetki:** Anlık TR/EN dil geçişi; UAC/Admin yetkisi gerektirmez; ayarlar yalnızca `%APPDATA%\SP616EBridge\config.json` altında saklanır.

---

## 2. Mimari Diyagram ve Veri Akışı

### 2.1 Sistem Mimarisi (İş Parçacığı ve Sorumluluk Sınırları)

```mermaid
flowchart LR
    H["Hyperion.NG (udpraw)\n127.0.0.1:5568"] -->|Ham 330B UDP| SOCK["Non-Blocking UDP Socket\n(127.0.0.1 Kilidi, 64KB RCVBUF)"]

    subgraph ENGINE ["BridgeEngine Thread (THREAD_PRIORITY_HIGHEST)"]
        SOCK -->|select 0.25s| DRAIN["Buffer Draining\n(Maks 256 Paket -> En Son Kare)"]
        DRAIN -->|Uzunluk == LED*3?| FILTER["Duplicate & Keep-Alive Filtresi\n(1.0s Tazeleme)"]
        FILTER --> ENC["AmbiLedEncoder\n(Opsiyonel Kanal + TRANSFORM_TABLE + 0xFF)"]
        WD["Bağımsız Idle Watchdog\n(3.0s -> BLACK_FRAME)"] --> SERCHECK
        TEST["Donanım Test Karesi\n(R/G/B/W/Off)"] --> SERCHECK
        ENC --> SERCHECK{"ser.out_waiting == 0?"}
        SERCHECK -->|Evet| WRITE["Serial.write(frame)"]
        SERCHECK -->|Hayır: Meşgul| SKIP["Frame Skip\n(Yarım Kare / Glitch Önleme)"]
    end

    WRITE -->|USB CH340 COM5\n115200 baud| HW["SP616E Kontrolcü\n110 LED"]

    subgraph UI ["Main Thread (CustomTkinter UI)"]
        APP["App Window (620x700)\nDashboard | Sabit & Ambiyans | Ayarlar & JSON | Günlük"]
    end

    subgraph TRAY ["System Tray Thread (pystray)"]
        ICON["Dinamik Durum İkonu\n(Yeşil/Mavi/Kırmızı/Gri)"]
    end

    CFG["Config Manager\n(%APPDATA%\\SP616EBridge\\config.json\nKatı Şema + Atomik Yazım)"] <--> APP
    CFG --> ENGINE
    ENGINE -->|Immutable Stats Snapshot\n& Ring-Buffer Log| APP
    APP <-->|Thread-safe after()| ICON
```

### 2.2 Veri Akışı ve Thread Güvenlik Modeli
1. **Tek Sahiplik Kuralı (Single Ownership):** UDP soketine ve seri port (`serial.Serial`) nesnesine **yalnızca** `BridgeEngine` iş parçacığı dokunur. UI ve Sistem Tepsisi hiçbir zaman doğrudan porta veya sokete erişmez.
2. **Durum ve Telemetri Paylaşımı:** `BridgeEngine`, her metrik güncellemesini kısa süreli `threading.Lock` altında değiştirilemez (`@dataclass(frozen=True)`) `EngineStats` anlık görüntüsü olarak yayınlar. UI, her `250 ms` aralıkla `app.after()` üzerinden bu anlık görüntüyü okuyarak metrik kartlarını ve tepsi ikonunu günceller.
3. **Komut İletimi:** UI'dan gelen *"Başlat"*, *"Durdur"*, *"Test Karesi Gönder"* ve *"Ayarları Uygula"* komutları `queue.SimpleQueue` ve `threading.Event` aracılığıyla motora iletilir. Motor yeniden bağlanma beklemesinde olsa bile `stop_event.wait(timeout)` sayesinde anında uyanır.
4. **Sıfır Blokaj Temiz Kapanış:** Çıkış sinyalinde motor döngüyü terk eder, `blackout_on_exit` aktifse ve seri port açıksa `BLACK_FRAME` gönderir, ardından `ser.close()` ve `sock.close()` çağırarak işletim sistemi tutamaçlarını kesin olarak serbest bırakır.

---

## 3. Klasör ve Modül Yapısı

### 3.1 Hedef Proje Dizin Ağacı

```text
SP616E-Hyperion-Bridge/
├── .github/
│   ├── dependabot.yml                 # Haftalık pip & github-actions güncellemeleri (target: develop)
│   └── workflows/
│       └── build-release.yml          # Test + Statik Güvenlik + PyInstaller .exe + SHA256SUMS + Provenance
├── src/
│   ├── run_bridge.py                  # PyInstaller tek parça (.exe) giriş betiği
│   └── sp616e_bridge/
│       ├── __init__.py                # APP_NAME, APP_VERSION, SCHEMA_VERSION sabitleri
│       ├── __main__.py                # `python -m sp616e_bridge` giriş noktası
│       ├── main.py                    # Giriş noktası, --minimized argümanı, Single Instance Mutex, kapanış
│       ├── config.py                  # %APPDATA% config yönetimi, katı şema doğrulama, atomik yazım, sıfırlama
│       ├── protocol.py                # AmbiLedEncoder, tek geçişli TRANSFORM_TABLE, renk sırası, test kareleri
│       ├── engine.py                  # BridgeEngine: select, draining, skip, duplicate/keepalive, watchdog, reconnect
│       ├── serial_ports.py            # Aktif COM port listesi ve CH340 (1A86:7523) otomatik algılama
│       ├── win_utils.py               # Windows API: Named Mutex, süreç/thread önceliği, HKCU Startup kaydı
│       ├── i18n.py                    # Türkçe / İngilizce çeviri sözlükleri ve anlık dil değişim yayını
│       ├── logging_store.py           # 200 satırlık bellek içi Ring-Buffer log + hız sınırlayıcı (rate-limiter)
│       └── ui/
│           ├── __init__.py
│           ├── theme.py               # Windows 11 mat koyu gri (#1E1E1E / #252526) renk ve font sabitleri
│           ├── app.py                 # Ana pencere, başlık çubuğu, TR/EN seçici, 4 sekme, tepsi köprüsü
│           ├── tab_dashboard.py       # Başlat/Durdur, 4 canlı telemetri kartı, boyut uyarısı, LED test butonları
│           ├── tab_ambient.py         # Kelvin (1800K-6500K), klasik sabit renkler, özel RGB/#RRGGBB seçici
│           ├── tab_config.py          # Hızlı ayar formu + Katı Şemalı JSON/Protokol Düzenleyici + Sıfırla
│           ├── tab_logs.py            # Salt-okunur monospace tanılama günlüğü, Kopyala / Temizle
│           └── tray.py                # pystray + Pillow dinamik renkli tepsi ikonu ve sağ tık menüsü
├── tests/
│   ├── test_ambient.py                # Ambiyans şema, Kelvin, kalıcı sabit mod ve gamma testleri
│   ├── test_config.py                 # Şema doğrulama, sınır değerleri, bilinmeyen anahtar, bozuk dosya kurtarma
│   ├── test_protocol.py               # TRANSFORM_TABLE (parlaklık + clamp), renk kanalları, header/terminator
│   ├── test_engine.py                 # Mock socket & serial ile draining, frame skip, watchdog, reconnect testleri
│   ├── test_ui_and_i18n.py            # Çeviri, tema, tepsi eşleme ve izole GUI duman testleri
│   └── test_security_static.py        # AST tabanlı statik güvenlik kapısı ve yerel yol PII taraması
├── assets/
│   └── app.ico                        # Uygulama ikonu (kaynak içi Pillow ile yedek üretim destekli)
├── PLAN.md                            # Bu mimari plan belgesi
├── pyproject.toml                     # Proje meta verileri, bağımlılıklar ve pytest ayarları
├── SP616EBridge.spec                  # PyInstaller tek parça (.exe) derleme yapılandırması
├── requirements.txt                   # Çalışma zamanı bağımlılıkları (sabitlenmiş sürümler)
├── requirements-dev.txt               # Geliştirme ve test bağımlılıkları (pytest, pyinstaller)
├── .gitignore                         # build/, dist/, __pycache__/, *.log, *.bak, .venv/
├── LICENSE                            # MIT Lisansı
├── SECURITY.md                        # Güvenlik ilkeleri ve zafiyet bildirim prosedürü
└── README.md                          # Kurulum, Hyperion ayarları, kaynak koddan derleme ve SHA-256 doğrulama
```

### 3.2 Modül Sorumlulukları ve Katman Kuralları
* `protocol.py` ve `config.py` saf Python modülleridir; GUI veya donanım sürücülerini import etmezler.
* `engine.py` yalnızca `protocol.py`, `config.py`, `logging_store.py` ve `win_utils.py` kullanır; asla `CustomTkinter` veya `pystray` import etmez.
* `ui/*` modülleri `engine` ile yalnızca thread-safe kontrol/snapshot metotları üzerinden konuşur.

---

## 4. Çekirdek Motor Detayları ve Prototip (`example.py`) Düzeltmeleri

### 4.1 Prototip Üzerinde Tespit Edilen 7 Sorun ve Yeni Mimari Çözümleri

| # | Prototipteki Sorun | Üretim Ortamındaki Riski | Yeni `engine.py` Mimarisindeki Kesin Çözüm |
| :-: | :--- | :--- | :--- |
| **1** | Seri port kapalıyken `time.sleep(2)` ile bloklama ve UDP soketinin dinlenmemesi | Durdurma komutunda UI 2 sn donar; 64 KB UDP tamponu ~6 sn'de dolup bağlantı gelince eski kareler akar. | `stop_event.wait(reconnect_interval)` kullanılır; seri port kapalıyken bile UDP soketi boşaltılır ve bağlanıldığı anda tampon temizlenir. |
| **2** | `if ser.out_waiting > EXPECTED_BYTES: ser.reset_output_buffer()` kullanımı | Önceki karenin ilk yarısı gitmişken kalanı silinirse `0xFF` eksik kalır; yeni kare eski kareyle birleşip tüm LED'lerde renk kayması (glitch/flicker) yaratır. | Tampon asla ortadan silinmez! `ser.out_waiting > 0` ise önceki kare henüz donanıma akmaktadır; yeni kare güvenli biçimde atlanır (**Frame Skip**) ve sayaca yazılır. |
| **3** | Watchdog'un sadece `if not ready:` içinde çalışması | Hyperion yanlışlıkla farklı LED sayısı (ör. 360 bayt) gönderirse `select` sürekli uyanır, paket atılır ama Watchdog hiç çalışmaz ve kullanıcı uyarı görmez. | Watchdog kontrolü `select` sonucundan bağımsız her döngüde `(now - last_valid_packet_time) > idle_timeout` ile çalışır. Boyut uyuşmazlıkları sayaç + hız sınırlı UI/log uyarısı üretir. |
| **4** | `serial.Serial(port=COM_PORT, ...)` sonrası `dtr=False / rts=False` | Port açıldığı milisaniyede CH340 sürücüsü DTR/RTS darbesi (pulse) üretebilir. | `ser = serial.Serial()` boş oluşturulur -> `ser.dtr = False; ser.rts = False` -> port/baud/timeout atanır -> en son `ser.open()` çağrılır. |
| **5** | Watchdog `BLACK_FRAME` yazarken `except Exception: pass` | USB kablosu kopuksa hata yutulur, port açık sanılmaya devam eder. | Yazım hatası yakalandığında `ser.close()`, `ser = None` yapılır, hata loglanır ve otomatik yeniden bağlanma döngüsüne geçilir. |
| **6** | Çıkışta soket, seri port ve LED temizliğinin olmaması | Uygulama kapandığında LED'ler son renkte takılı kalır, port tutamacı açık kalabilir. | `stop()` akışında `blackout_on_exit` açık ise `BLACK_FRAME` yazılır; ardından `ser.close()` ve `sock.close()` kesin olarak `try/finally` ile çalıştırılır. |
| **7** | Tüm sürece `HIGH_PRIORITY_CLASS` verilmesi | GUI entegrasyonunda `CustomTkinter` çizim döngüleri de yüksek öncelikte çalışır. | Süreç için dengeli `ABOVE_NORMAL_PRIORITY_CLASS` (`0x00008000`); yalnızca gerçek zamanlı `BridgeEngine` thread'i için `SetThreadPriority(THREAD_PRIORITY_HIGHEST)` (`+2`) uygulanır. |

### 4.2 Çekirdek Motor Mekanizmaları

1. **Soket Güvenliği ve `select` Döngüsü:**
   * `sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)`
   * `SO_RCVBUF = 65536` ayarlanır; Windows'ta başka bir yerel sürecin aynı porta ortak bağlanmasını (socket hijacking) engellemek için `SO_REUSEADDR` **kesinlikle kapalı** tutulur (varsayılan durumda bırakılır / `SO_EXCLUSIVEADDRUSE` etkinleştirilir).
   * Yalnızca `("127.0.0.1", udp_port)` adresine `bind()` yapılır ve `sock.setblocking(False)` ayarlanır.
   * `select.select([sock], [], [], 0.25)` ile Windows'un `15.6 ms` uyku zamanlayıcısına takılmadan paket geldiği mikrosaniyede uyanılır; paket yokken CPU kullanımı `%0.0` seviyesinde kalır.

2. **Üst Sınırlı Buffer Draining (UDP Flood Koruması):**
   * Sokette birikmiş tüm eski paketleri tüketip yalnızca en güncel geçerli kareyi almak için drenaj döngüsü kurulur.
   * Yerel bir sürecin `127.0.0.1:5568` portunu kesintisiz UDP paketleriyle boğması durumunda motorun `while True` içinde sonsuza dek sıkışmasını önlemek için tek seferde maksimum `MAX_DRAIN_PACKETS = 256` okuma limiti uygulanır.

3. **Tek Geçişli `TRANSFORM_TABLE` ve `AmbiLedEncoder`:**
   * Her yapılandırma yüklemesinde **bir kez** 256 baytlık `TRANSFORM_TABLE` hesaplanır:
     * Her giriş baytı $i \in [0, 255]$ için parlaklık ölçekleme:
       $$v = \operatorname{round}\left(\frac{i \times \text{brightness\_limit}}{100}\right)$$
     * Eğer $v == \text{terminator\_byte}$ (varsayılan `255`) ise $v = \text{clamp\_target}$ (varsayılan `254`).
   * **Renk Sırası (`color_order`):**
     * Varsayılan `PASSTHROUGH`: Sıfır ekstra kopya/dilimleme (`payload.translate(TRANSFORM_TABLE)`).
     * Opsiyonel `RGB`, `GRB`, `BGR`, `BRG`, `RBG`, `GBR`: `bytearray` dilimleme (`out[0::3]`, `out[1::3]`, `out[2::3]`) ile milisaniye altı kanal yeniden sıralama.
   * **Paket Çerçeveleme:** `header_bytes + encoded_payload + bytes([terminator_byte])`.

4. **Duplicate Filtering, Keep-Alive ve Donanım Test Modu:**
   * Gelen kare bir önceki gönderilen ham kareyle birebir aynıysa (`latest_data == last_raw_data`) ve `now - last_write_time < keepalive_interval` (`1.0s`) ise seri porta yazılmaz.
   * Kullanıcı arayüzden bir **Donanım Test Rengi** (Kırmızı, Yeşil, Mavi, Beyaz, Kapat) seçtiğinde motor test karesini `AmbiLedEncoder` üzerinden (parlaklık limiti korunarak) seri porta gönderir; Hyperion kapalıyken bile donanım doğrulaması yapılabilir.

5. **Tekil Çalışma Kilidi (Single Instance Lock):**
   * Ekstra bir ağ portu açmak yerine Windows yerel çekirdek nesnesi kullanılır:
     `ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\SP616EBridge_SingleInstance_Mutex_v1")`
   * `GetLastError() == 183` (`ERROR_ALREADY_EXISTS`) dönerse uygulama çift açılmayı engeller, kullanıcıya yerel dilde bilgi penceresi gösterir ve temiz çıkar.

---

## 5. Yapılandırma, Katı Şemalı JSON & Protokol Düzenleyici

### 5.1 Varsayılan `config.json` Yapısı
Ayarlar yalnızca `%APPDATA%\SP616EBridge\config.json` dosyasında tutulur. Yazma işlemleri geçici dosya + `os.replace()` ile **atomik** yapılır.

```json
{
  "schema_version": 1,
  "network": {
    "udp_ip": "127.0.0.1",
    "udp_port": 5568
  },
  "serial": {
    "com_port": "COM5",
    "baud_rate": 115200
  },
  "protocol": {
    "led_count": 110,
    "color_order": "PASSTHROUGH",
    "brightness_limit": 100,
    "terminator_byte": 255,
    "clamp_target": 254,
    "header_bytes": ""
  },
  "timing": {
    "idle_timeout": 3.0,
    "keepalive_interval": 1.0,
    "reconnect_interval": 2.0
  },
  "behavior": {
    "auto_connect": true,
    "minimize_to_tray": true,
    "start_with_windows": false,
    "blackout_on_exit": true,
    "high_priority": true,
    "language": "tr"
  },
  "ambient": {
    "hex_color": "#FFB46B",
    "brightness": 75
  }
}
```

### 5.2 Katı Şema Doğrulama Kuralları (`validate_config`)
Uygulama açılışında ve **JSON & Protokol Düzenleyici** üzerinden yapılan her kaydetme işleminde aşağıdaki kısıtlar zorunlu tutulur:

| Alan | Tip | İzin Verilen Değer / Kısıt | Reddetme Sebebi |
| :--- | :--- | :--- | :--- |
| Üst/Alt Anahtarlar | `dict` | Yalnızca şemada tanımlı anahtarlar | Bilinmeyen anahtar enjeksiyonunu önleme |
| Metin Boyutu | `str/bytes` | Maksimum `16.384` bayt (16 KB) | JSON bombası / OOM koruması |
| `schema_version` | `int` | `== 1` | Uyumsuz sürüm koruması |
| `network.udp_ip` | `str` | Zorunlu `"127.0.0.1"` (değiştirilemez) | `0.0.0.0` veya dış ağ dinleme yasağı |
| `network.udp_port` | `int` | `1024 <= port <= 65535` | Sistem portlarına (0-1023) bağlanmayı engelleme |
| `serial.com_port` | `str` | Regex `^COM([1-9][0-9]{0,2})$` | `\\.\PhysicalDrive0` veya dosya yolu enjeksiyonunu engelleme |
| `serial.baud_rate` | `int` | Allowlist: `{9600, 19200, 38400, 57600, 115200, 230400, 460800, 500000, 921600}` | Geçersiz/zararlı sürücü hızlarını engelleme |
| `protocol.led_count` | `int` | `1 <= led_count <= 512` | Bellek taşması ve aşırı büyük paket koruması |
| `protocol.color_order` | `str` | `{"PASSTHROUGH", "RGB", "GRB", "BGR", "BRG", "RBG", "GBR"}` | Geçersiz kanal dizilimi reddi |
| `protocol.brightness_limit` | `int` | `10 <= brightness_limit <= 100` | LED'lerin tamamen körleşmesini (%0) veya taşmasını engelleme |
| `protocol.terminator_byte` | `int` | `0 <= val <= 255` | Bayt sınırı |
| `protocol.clamp_target` | `int` | `0 <= val <= 255` ve `clamp_target != terminator_byte` | Protokol kilitlenmesini (sonsuz paket sonu) önleme |
| `protocol.header_bytes` | `str` | Boş veya çift karakterli hex (`^([0-9A-Fa-f]{2}){0,16}$`, maks 16 bayt) | Keyfi/uzun header verisi engelleme |
| `timing.idle_timeout` | `float` | `0.5 <= val <= 60.0` | Aşırı kısa/sonsuz watchdog önleme |
| `timing.keepalive_interval` | `float` | `0.2 <= val <= 10.0` | Seri hat boğulmasını önleme |
| `timing.reconnect_interval` | `float` | `0.5 <= val <= 30.0` | Sıkı CPU döngüsü (busy-wait) önleme |
| `behavior.language` | `str` | `{"tr", "en"}` | Tanımsız dil paketi hatası önleme |
| Diğer `behavior.*` | `bool` | Sıkı `isinstance(v, bool)` (`int` reddedilir) | Python'da `True == 1` tip karmaşasını önleme |
| `ambient.hex_color` *(opsiyonel)* | `str` | Regex `^#[0-9A-Fa-f]{6}$` (varsayılan `"#FFB46B"`) | Geçersiz renk kodu reddi (eski `config.json` ile geriye dönük uyumlu) |
| `ambient.brightness` *(opsiyonel)* | `int` | `5 <= val <= 100` (varsayılan `75`, `bool` reddedilir) | Geçersiz ambiyans parlaklık sınırlarını engelleme |

* **Bozuk Dosya Kurtarma:** Uygulama açılışında `config.json` bozuksa `config.json.corrupt.bak` olarak yedeklenir, varsayılanlarla temiz bir `config.json` oluşturulur ve Günlük sekmesinde uyarı gösterilir.
* **Varsayılana Sıfırla:** Düzenleyicideki *"Varsayılana Sıfırla"* butonu kullanıcı onayından sonra fabrika SP616E profilini geri yükler.

---

## 6. UI Wireframe / Ekran Yerleşimi, Çift Dil (TR/EN) ve Sistem Tepsisi Akışı

### 6.1 Görsel Tasarım Dili ve Renk Paleti
Windows 11 yerel yardımcı araçları estetiği esas alınır. Mor/neon gradyan veya parlama efektleri kesinlikle kullanılmaz.

| Rol | Hex Kodu | Kullanım Alanı |
| :--- | :--- | :--- |
| **Ana Arka Plan** | `#1E1E1E` | Pencere zemini |
| **Kart / Panel Yüzeyi** | `#252526` | Telemetri kartları, sekme içerikleri |
| **Girdi / İkincil Alan** | `#2D2D30` | Input kutuları, JSON editör arka planı |
| **İnce Kenarlık (Border)** | `#3E3E42` | 1px kart ve buton sınırları |
| **Birincil Metin** | `#E6E6E6` | Başlıklar, metrik değerleri |
| **İkincil Metin** | `#9D9D9D` | Açıklamalar, alt etiketler |
| **Birincil Vurgu** | `#0078D4` | Aktif sekme alt çizgisi, kaydet/başlat butonları |
| **Durum: Aktif** | `#2EA043` | Veri akıyor (Running / Streaming) |
| **Durum: Beklemede** | `#3B82F6` | Bağlı ama Hyperion verisi yok (Idle / Blackout) |
| **Durum: Uyarı** | `#D29922` | Boyut uyuşmazlığı / Frame skip artışı |
| **Durum: Hata** | `#D13438` | COM port kopuk / Geçersiz JSON |
| **Tipografi** | `Segoe UI` / `Consolas` | UI metinleri `Segoe UI`, JSON & Log alanı `Consolas` |

### 6.2 Pencere Yerleşimi ve Wireframe (`620 x 700 px`, min `580 x 650`)

#### Üst Sabit Çubuk + Sekme 1: Köprü & İzleme (Dashboard)
```text
+-------------------------------------------------------------------------+
| SP616E Bridge v1.0.1            [● AKTİF: COM5 @ 115200]     [TR | EN]  |
+-------------------------------------------------------------------------+
| [ Köprü & İzleme ] [ Sabit & Ambiyans ] [ Ayarlar & Protokol ] [ Günlük]|
+-------------------------------------------------------------------------+
|                                                                      |
|  +----------------------------------------------------------------+  |
|  | Durum: Hyperion verisi aktarılıyor (127.0.0.1:5568 -> COM5)    |  |
|  |                                          [  KÖPRÜYÜ DURDUR  ]  |  |
|  +----------------------------------------------------------------+  |
|                                                                      |
|  +-----------------------------+  +-----------------------------+    |
|  | GELEN UDP HIZI              |  | SERİ PORT YAZIM HIZI        |    |
|  | 30.0 FPS                    |  | 24.5 FPS (Filtrelenmiş)     |    |
|  +-----------------------------+  +-----------------------------+    |
|  +-----------------------------+  +-----------------------------+    |
|  | ATLANAN / BOZUK KARE        |  | SERİ HAT DOLULUĞU           |    |
|  | 0 atlandı / 0 uyumsuz       |  | %70.4  (7.9 KB/s)           |    |
|  +-----------------------------+  +-----------------------------+    |
|                                                                      |
|  [!] Uyarı Alanı (yalnızca sorun varsa görünür):                     |
|      "Hyperion 360 bayt gönderiyor, beklenen 330 bayt (110 LED)."    |
|                                                                      |
|  +----------------------------------------------------------------+  |
|  | Hızlı Donanım LED Testi (Hyperion verisini geçici duraklatır)  |  |
|  | [ Kırmızı ]  [ Yeşil ]  [ Mavi ]  [ Beyaz ]  [ LED'leri Kapat ] |  |
|  +----------------------------------------------------------------+  |
|                                                                      |
|  Hedef: 127.0.0.1:5568  |  Protokol: AmbiLed (331B)  |  Sadece Yerel |
+----------------------------------------------------------------------+
```

#### Sekme 2: Ayarlar & Protokol (Config & Protocol)
```text
+----------------------------------------------------------------------+
| HIZLI DONANIM & DAVRANIŞ AYARLARI                                    |
|  COM Port : [ COM5 (USB-SERIAL CH340) v ]  [ Yenile ]                |
|  Baudrate : [ 115200 v ]      LED Sayısı : [ 110 ]                   |
|  Renk Sırası: [ PASSTHROUGH v ]  Parlaklık Limiti: [====●===] %100   |
|  [x] Açılışta köprüyü otomatik başlat                                |
|  [x] Kapatınca (X) Sistem Tepsisine küçült                           |
|  [ ] Windows ile birlikte tepside (--minimized) başlat               |
|  [x] Uygulama kapanırken LED'leri söndür (Blackout)                  |
|                                                                      |
| KATI ŞEMALI JSON & PROTOKOL DÜZENLEYİCİ (Çevrimdışı / Güvenli)       |
| +------------------------------------------------------------------+ |
| | {                                                                | |
| |   "schema_version": 1,                                           | |
| |   "network": { "udp_ip": "127.0.0.1", "udp_port": 5568 },        | |
| |   ...                                                            | |
| | }                                                                | |
| +------------------------------------------------------------------+ |
| Durum: Şema geçerli.                                                 |
| [ Varsayılana Sıfırla ]                   [ Doğrula ve Kaydet ]      |
+----------------------------------------------------------------------+
```

#### Sekme 3: Tanılama Günlüğü (Logs)
```text
+----------------------------------------------------------------------+
| BELLEK İÇİ TANILAMA GÜNLÜĞÜ (Son 200 Olay — Diske Yazılmaz)          |
| +------------------------------------------------------------------+ |
| | [21:40:01] INFO  Bridge started (127.0.0.1:5568 -> COM5 @ 115200)| |
| | [21:40:01] INFO  CH340 detected on COM5 (DTR=0, RTS=0).          | |
| | [21:40:15] INFO  Watchdog: 3.0s idle, sent blackout frame.       | |
| +------------------------------------------------------------------+ |
|                                    [ Günlüğü Kopyala ]  [ Temizle ]  |
+----------------------------------------------------------------------+
```

### 6.3 Sistem Tepsisi (`pystray`) Akışı ve Durum İkonları
* **Dinamik İkon Renkleri:**
  * **Yeşil (`#2EA043`):** Köprü aktif ve geçerli UDP verisi akıyor.
  * **Mavi (`#3B82F6`):** Köprü aktif, COM port bağlı, ancak Hyperion verisi beklemede (Idle / Blackout).
  * **Kırmızı (`#D13438`):** COM port bağlantısı kopuk veya port açılamıyor (Yeniden bağlanılıyor).
  * **Gri (`#6E7681`):** Köprü kullanıcı tarafından durduruldu.
* **Sağ Tık Menüsü (TR/EN dinamik):**
  1. `Pencereyi Göster / Gizle`
  2. `Köprüyü Başlat / Durdur`
  3. `Sabit Işık (Son Renk)`
  4. `Canlı Akışa Dön`
  5. `LED'leri Kapat (Blackout)`
  6. *(Ayırıcı)*
  7. `Tamamen Çık`
* **Windows Başlangıç Kaydı (`start_with_windows`):**
  * Yalnızca kullanıcı kutucuğu işaretlediğinde `winreg` ile `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run` altına `"SP616EBridge"` değeri yazılır (`"C:\...\SP616EBridge.exe" --minimized`, **çift tırnaklı tam yol**).
  * Sıfır `subprocess` / sıfır PowerShell / sıfır VBScript kullanılır (antivirüs yanlış pozitiflerini ve kabuk enjeksiyonu riskini ortadan kaldırır). Kutucuk kaldırıldığında kayıt anahtarı tamamen silinir.

---

## 7. Güvenlik, Tehdit Modeli ve Hata Yönetimi Matrisi

Hem geliştirici hem de son kullanıcılar için **sıfır zafiyet / sıfır endişe** hedefiyle uygulanan savunma katmanları:

### 7.1 Değişmez Güvenlik İlkeleri ve Otomatik Doğrulama
* **Ağ İzolasyonu:** `socket.bind` yalnızca `"127.0.0.1"` kabul eder (`0.0.0.0`, `""`, dış IP ve dışa giden soket bağlantısı mimari düzeyde yasaktır).
* **Kod Enjeksiyonu Yasağı:** Kaynak kodda `eval`, `exec`, `compile`, `pickle`, `marshal`, `shelve`, `subprocess`, `os.system` ve keyfi DLL yükleme kesinlikle yasaktır.
* **Statik Güvenlik Test Kapısı (`tests/test_security_static.py`):** Python `ast` modülü ile `src/` altındaki tüm `.py` dosyalarını tarar; yasaklı çağrılar/modüller (`eval`, `exec`, `pickle`, `subprocess`, `urllib`, `requests`, `http`) veya `"0.0.0.0"` ifadesi bulunursa test ve CI derhal başarısız olur.

### 7.2 Güvenlik ve Tehdit Matrisi

| Tehdit / Endişe | Potansiyel Risk | Uygulanan Teknik Önlem |
| :--- | :--- | :--- |
| **Ağ Dinleme / Dış Erişim** | Yerel ağdaki başka bir cihazın LED'leri manipüle etmesi veya veri sızıntısı | `udp_ip` sabit `"127.0.0.1"`, `SO_EXCLUSIVEADDRUSE` açık / `SO_REUSEADDR` kapalı, harici ağ kütüphanesi yok. |
| **COM Port / Yol Enjeksiyonu** | JSON içine `\\.\PhysicalDrive0` veya dosya yolu yazılarak farklı aygıtların açılması | `serial.com_port` yalnızca `^COM([1-9][0-9]{0,2})$` regex'i ile doğrulanır. |
| **Zararlı veya Bozuk `config.json`** | Uygulama çökmesi, bellek taşması (OOM) veya tip karmaşası | Maks 16 KB dosya limiti, bilinmeyen anahtar reddi, sıkı tür/aralık kontrolü, bozuk dosyayı `.corrupt.bak` yapıp sıfırlama. |
| **Localhost UDP Flood (DoS)** | Bilgisayardaki başka bir sürecin `5568` portuna saniyede binlerce paket basıp UI/CPU'yu kilitlemesi | `MAX_DRAIN_PACKETS = 256` drenaj sınırı + uzunluk doğrulaması + hız sınırlı loglama (`>= 5s`). |
| **Unquoted Path / UAC Riski** | Başlangıç anahtarında boşluklu yolun kötüye kullanılması veya gereksiz Admin yetkisi | `HKCU` altında çift tırnaklı tam yol (`"..." --minimized`), sıfır UAC/Admin talebi. |
| **Donanım Aşırı Akım / Protokol Hatası** | Beyaz renk testinde yüksek güç çekimi veya protokol kilitlenmesi | `brightness_limit` donanım test karelerini de sınırlar; `clamp_target != terminator_byte` kuralı protokol kilitlenmesini önler. |
| **Tedarik Zinciri & İndirme Güveni** | Kullanıcının sahte veya değiştirilmiş `.exe` indirme endişesi | GitHub Actions üzerinden temiz ortamda derleme + `SHA256SUMS.txt` + GitHub Artifact Attestation (`actions/attest-build-provenance`). |

### 7.3 Hata Yönetimi ve Kurtarma Matrisi

| Hata Senaryosu | Tespit Mekanizması | Sistem Davranışı ve Kullanıcıya Yansıması |
| :--- | :--- | :--- |
| **USB kablosu çekildi / CH340 koptu** | `SerialException` / `OSError` | Port güvenle kapatılır (`ser = None`), tepsi ikonu Kırmızı olur, UI'da *"COM5 bekleniyor..."* yazar, her `2.0s`'de (UDP tamponunu boşaltarak) yeniden bağlanmayı dener. |
| **Windows 11 Uyku -> Uyanma** | Uyanış sonrası ilk yazmada `SerialException` | Otomatik kurtarma akışı 2 saniye içinde portu sıfırdan açar ve DTR/RTS temizleyerek devam eder. |
| **COM5 başka program tarafından meşgul** | `serial.open()` -> `PermissionError` | Çökmez; Günlük sekmesinde *"COM5 başka bir uygulama tarafından kullanılıyor"* uyarısı yazar ve Kırmızı durumda yeniden dener. |
| **UDP 5568 portu meşgul** | `sock.bind()` -> `OSError (WSAEADDRINUSE)` | Motor güvenli şekilde durur, UI'da belirgin kırmızı hata şeridi gösterir (*"UDP 5568 portu kullanımda"*). |
| **Hyperion kapalı / DXGI durdu** | `now - last_valid_packet_time > 3.0s` | Watchdog `BLACK_FRAME` gönderir, tepsi ikonu Maviye döner (*"Beklemede — LED'ler kapalı"*). |
| **Hyperion yanlış LED sayısı gönderiyor** | `len(data) != led_count * 3` | Paket sayaca işlenir, kare atlanır, Watchdog aktif kalır, UI'da sarı uyarı şeridi çıkar (*"Gelen: X bayt, Beklenen: Y bayt"*). |
| **Kullanıcı uygulamayı ikinci kez açtı** | Windows Named Mutex (`ERROR_ALREADY_EXISTS`) | İkinci süreç açılmadan kullanıcıya uyarı verir ve temiz kapanır. |

### 7.4 Private -> Public GitHub Yayın Öncesi Güvenlik Kontrol Listesi
Proje önce **Private** depoda geliştirilip test edilecek, ardından aşağıdaki adımlar eksiksiz tamamlandıktan sonra **Public** yapılacaktır:
1. **Kişisel Veri / Yerel Yol Taraması (PII Audit):** Kodda, yorumlarda, testlerde ve belgelerde yerel Windows kullanıcı adları, bilgisayar adları, mutlak yerel dosya yolları veya özel e-posta/token izi bulunmadığını otomatik grep ile doğrula.
2. **Prototip Temizliği:** İlk geliştirme prototipi olan `example.py` public yayına geçmeden önce depodan kaldırılır (tüm yetenekleri `src/sp616e_bridge/` içine aktarılmış olacağı için karışıklık önlenir).
3. **Git Geçmişi Hijyeni:** Private aşamada yanlışlıkla geçici log, yerel `.venv`, `dist/` çıktısı veya kişisel bilgi içeren commit atılmadığından emin ol (`git log --stat` denetimi; gerekirse public öncesi temiz başlangıç geçmişi).
4. **SmartScreen ve Şeffaflık Belgeleri:** İmzasız açık kaynaklı PyInstaller `.exe` dosyalarında Windows Defender SmartScreen uyarısı çıkabileceği `README.md` içinde şeffafça açıklanır; kullanıcılara hem **SHA-256 doğrulama komutu (`Get-FileHash`)** hem de **3 komutla kaynak koddan kendi `.exe`'lerini derleme rehberi** sunulur.
5. **Lisans & Güvenlik Politikası:** `LICENSE` (MIT) ve `SECURITY.md` dosyaları doğrulanır.

---

## 8. Uygulama Geliştirme Fazları (Faz 1 -> Faz 6)

### Faz 1: Proje İskeleti, Güvenli Yapılandırma ve Protokol Çekirdeği
* **Hedef:** Donanımdan bağımsız çekirdek katmanları, yapılandırma doğrulayıcısını ve statik güvenlik kapısını kurmak.
* **Yapılacaklar:**
  1. Dizin yapısını (`src/sp616e_bridge/`, `tests/`, `.gitignore`, `requirements.txt`, `requirements-dev.txt`) oluşturmak.
  2. `config.py`: Varsayılan şema, atomik kaydetme, `.corrupt.bak` kurtarma, katı şema doğrulayıcı (`validate_config`) ve sıfırlama fonksiyonlarını yazmak.
  3. `protocol.py`: `AmbiLedEncoder` (tek geçişli `TRANSFORM_TABLE`, kanal sıralama, `header_bytes`/`terminator_byte`, `build_solid_frame`, `build_black_frame`) modülünü yazmak.
  4. `logging_store.py`, `serial_ports.py` ve `win_utils.py` (Mutex, öncelik, `HKCU` Startup) modüllerini yazmak.
  5. `tests/test_config.py`, `tests/test_protocol.py` ve `tests/test_security_static.py` testlerini yazıp çalıştırmak.
* **Çıkış Kriteri (DoD):** Tüm Faz 1 birim testleri ve statik güvenlik testi `pytest` ile %100 geçer.

### Faz 2: Gerçek Zamanlı Çekirdek Motor (`engine.py`)
* **Hedef:** Prototipteki 7 sorunu tamamen gideren, deterministik ve kendi kendini onaran köprü motorunu geliştirmek.
* **Yapılacaklar:**
  1. `BridgeEngine` sınıfını (`select`, üst sınırlı UDP buffer draining, `out_waiting > 0` kare atlama, duplicate filtering + keep-alive, bağımsız watchdog, DTR/RTS sıralı bağlantı, donanım test modu, temiz kapanış blackout) yazmak.
  2. İş parçacığı önceliği (`THREAD_PRIORITY_HIGHEST`) ve `EngineStats` anlık görüntü aktarımını entegre etmek.
  3. `tests/test_engine.py` içinde Mock UDP Socket ve Mock Serial Port ile kopma/yeniden bağlanma, yarım kare koruma, yanlış paket boyutu uyarısı ve watchdog senaryolarını test etmek.
* **Çıkış Kriteri (DoD):** Mock testler eksiksiz geçer; canlı SP616E donanımıyla konsol üzerinden kesintisiz stres ve USB tak-çıkar testi başarıyla doğrulanır.

### Faz 3: Masaüstü Arayüzü, Çift Dil (TR/EN) ve Sistem Tepsisi
* **Hedef:** Windows 11 mat koyu gri estetiğinde, sıfır donmalı GUI ve Sistem Tepsisi deneyimini tamamlamak.
* **Yapılacaklar:**
  1. `i18n.py` (eksiksiz TR/EN sözlükleri) ve `ui/theme.py` oluşturmak.
  2. `ui/app.py` ve 3 sekmeyi (`tab_dashboard.py`, `tab_config.py`, `tab_logs.py`) geliştirmek; JSON düzenleyici ve hızlı form senkronizasyonunu kurmak.
  3. `ui/tray.py` ile dinamik renkli tepsi ikonu, menü aksiyonları ve `X` -> tepsiye küçültme davranışını bağlamak.
  4. `main.py` ile `--minimized`, Single Instance Mutex ve temiz kapanış akışını birleştirmek.
* **Çıkış Kriteri (DoD):** Canlı Hyperion.NG + SP616E üzerinde TR/EN geçişi, LED test butonları, JSON doğrulama hataları, tepsiden başlat/durdur ve çıkışta blackout elle doğrulanır.

### Faz 4: Paketleme, CI/CD, Güvenlik Denetimi ve Private -> Public Yayın
* **Hedef:** Tekrarlanabilir `.exe` derlemesi, otomatik doğrulama ve açık kaynak yayınına tam hazırlık.
* **Yapılacaklar:**
  1. `PyInstaller` ile tek parça (`--onefile --noconsole`) Windows `.exe` derleme yapılandırmasını oluşturmak ve çıkan `.exe`'yi test etmek.
  2. `.github/workflows/build-release.yml`: Push/PR'da `pytest` + statik güvenlik testi; tag/release anında PyInstaller `.exe` derlemesi + `SHA256SUMS.txt` + `actions/attest-build-provenance` üretimi kurmak.
  3. `README.md` (kurulum + Hyperion.NG ayarları + kaynak koddan derleme + SHA-256 doğrulama), `LICENSE` ve `SECURITY.md` dosyalarını hazırlamak.
  4. Bölüm 7.4'teki **Private -> Public Kontrol Listesi**ni baştan sona uygulayıp repoyu Public'e almak.
* **Çıkış Kriteri (DoD):** GitHub Actions yeşil geçer, üretilen `.exe` ve `SHA256SUMS.txt` doğrulanır, repo Public yayına hazır olur.

### Faz 5: Sabit Renk ve Ambiyans Aydınlatma Modu (Static Color & Ambient Lighting)
* **Hedef:** Hyperion.NG kapalıyken (veya canlı akışı geçici olarak duraklatıp) kullanıcının Kelvin tabanlı ambiyans ışıklarını, klasik sabit renkleri veya özel renk seçiciyi kullanarak LED'leri süresiz kontrol edebilmesi.
* **Yapılacaklar:**
  1. Yeni **`Sabit & Ambiyans` (`Ambient & Colors`)** sekmesi eklemek:
     * Yan yana iki ayrı hazır seçim kartı:
       - **Ambiyans Işıkları (Kelvin):** `Kehribar (1800K)`, `Sinema Loş (2200K)`, `Sıcak Beyaz (2700K)`, `Yumuşak Beyaz (3200K)`, `Doğal Beyaz (4000K)`, `Gün Işığı (5500K)`, `Soğuk Beyaz (6500K)`.
       - **Klasik Sabit Renkler:** `Kırmızı`, `Yeşil`, `Mavi`, `Turkuaz`, `Pembe`, `Turuncu`, `Mor`.
     * **Özel Renk Seçici & Parlaklık:** Canlı renk önizleme kutusu, `#RRGGBB` Hex girişi, Windows renk paleti (`Renk Paleti Aç...`), `R / G / B` (`0..255`) ve `Ambiyans Parlaklığı (%5..%100)` kaydırıcıları.
  2. `BridgeEngine` içinde süresiz sabit aydınlatma / sabit kapatma kilidi (`set_static_color`, `set_static_blackout`, `clear_test_mode`), `keepalive_interval` ile periyodik tazeleme, yeniden bağlanmada otomatik geri yükleme ve tek tıkla **"Hyperion Canlı Akışına Dön"** geçişi.
  3. Sistem Tepsisi (Tray) menüsüne *"Sabit Işık (Son Renk)"* ve *"Canlı Akışa Dön"* kısayolları; son seçilen renk ve parlaklığın `config.json` (`ambient` bölümü) altında geriye dönük uyumlu, katı şema doğrulamalı saklanması.
* **Çıkış Kriteri (DoD):** Hyperion açık veya kapalı fark etmeksizin seçilen renk `brightness_limit` korumasıyla süresiz yanar, TR/EN çevirileri ve birim testleri %100 geçer.

### Faz 6: İsteğe Bağlı Kurulum Sihirbazı (`Setup.exe` — Gelecek Yol Haritası)
* **Hedef:** Taşınabilir tek parça `SP616EBridge.exe` seçeneğini korurken, klasik kurulum isteyen kullanıcılar için isteğe bağlı bir Windows kurulum sihirbazı (`Setup.exe`) sunmak.
* **Yapılacaklar:**
  1. **Inno Setup** betiği (`installer/SP616EBridge.iss`) hazırlamak: yönetici (UAC) yetkisi gerektirmeyen kullanıcı kapsamlı kurulum (`%LOCALAPPDATA%\Programs\SP616EBridge`).
  2. Başlat Menüsü kısayolu, isteğe bağlı *"Windows ile başlat"* seçeneği ve temiz kaldırıcı (Uninstaller) eklemek.
  3. GitHub Actions release aşamasında hem portable `SP616EBridge.exe` hem `SP616EBridge-Setup.exe` dosyalarını `SHA256SUMS.txt` ve SLSA Build Provenance kanıtıyla birlikte yayınlamak.
* **Çıkış Kriteri (DoD):** Temiz Windows 11 kurulumunda UAC istemeden kurulur, ayarlar korunur ve kaldırıldığında geride artık dosya bırakmaz.
