# 💿 vinyl-drop-bot

Kompletny, modułowy i **w 100% darmowy** bot w Pythonie monitorujący **59 zweryfikowanych źródeł HTTP 200** na całym świecie (**US, UK, DE, FR, NL, PL, CA, AU** + globalny radar newsów i **Google News RSS EN/DE**).

Nastawiony wyłącznie na **topowych artystów o wysokim popycie na rynku wtórnym** — zero niszowego szumu, zero ubrań/litografii/plakatów/CD.

---

## ⚡ Dwa tryby pracy (jak łapać dropy znikające w < 1 minutę?)

1. **Tryb snajperski `--watch` (NAJSZYBSZY — co 30 sekund)**
   ```powershell
   .\.venv\Scripts\python.exe main.py --watch --interval 30
   ```
   - Odpytuje równolegle **50 sklepów Shopify + 9 kanałów RSS** z cache `ETag / HTTP 304 Not Modified`.
2. **Darmowe 24/7 na GitHub Actions (`*/5 * * * *`)**
   - Darmowe zabezpieczenie w chmurze co ok. 5–10 minut na zapowiedzi, pre-dropy i restocki.

---

## 🌍 Monitorowane źródła (50 sklepów Shopify + 9 kanałów RSS = 59 źródeł HTTP 200)

- **Ultra-limitowane wytwórnie (`mode: "artist_only"`)** — tylko artyści Tier-1 (`🚨 ULTRA HYPE`), z dopasowaniem także po `url_slug` (np. `/products/olivia-rodrigo-live-at-third-man-records`):
  - `Third Man Records UK & US`, `Blood Records`, `Bad World`.
- **Oficjalne regionalne sklepy topowych artystów (`mode: "official_artist_vinyl"`)** — każdy prawdziwy winyl (bez merchu, ubrań, ornamentów i litografii!), plus alerty **PRE-DROP** i **RESTOCK**:
  - **Olivia Rodrigo**: US, UK, **DE** (`shopde.oliviarodrigo.com`)
  - **Taylor Swift**: US, UK, **DE** (`taylorswift.universal-music.de`), **FR** (`storefr.taylorswift.com`)
  - **Sabrina Carpenter**: US, UK
  - **Billie Eilish**: US, UK
  - **Lana Del Rey**: US
  - **Ariana Grande**: US, UK, **DE**
  - **Lady Gaga**: US, UK, **DE**
  - **The Weeknd (XO Store)**: US, UK
  - **Charli XCX**: US, **EU**
- **Wytwórnie i sklepy butikowe / regionalne (`mode: "filtered"`)**:
  - **US / UK**: `Interscope Records`, `Republic Records`, `The Sound of Vinyl UK & US`, `Vertigo Vinyl`, `Newbury Comics`, `Turntable Lab`, `Graffiti Records`, `Get On Down`, `Fat Beats`, `Mondo`, `Crash Records`, `1-2-3-4 Go! Records`, `Plaid Room Records`, `Assai Records`, `Recordstore UK`, `Polydor UK`.
  - **EU / DE / PL / CA / AU**: `The Circle DE`, `Bravado DE`, `Platenzaak NL`, `Vinyl Collector FR`, `Universal Music PL` (`muzyka.sklep.pl`), `UMusic Canada`, `The Sound of Vinyl AU`.
- **Globalny radar newsów i zapowiedzi RSS (`mode: "news_vinyl"` → `📰 ZAPOWIEDŹ / NEWS O DROPIE`)**:
  - **Google News RSS**: Pop (EN), Hip-Hop/Rock (EN), **DE/EU (`vinyl / schallplatte / lp`)** — z odcinaniem nazwy wydawcy po ostatnim ` - `, żeby nazwa portalu nie wywoływała fałszywych alertów.
  - **Portale muzyczne**: `SuperDeluxeEdition`, `BrooklynVegan`, `Stereogum`, `Pitchfork News`, `The Second Disc`, `NME Music`.
- **Wyłączone (`"enabled": false`)**: `r/VinylReleases` RSS (HTTP 404).

### A co z dropami ogłaszanymi na Instagramie?
Instagram nie udostępnia otwartego RSS i blokuje automaty, więc **najlepsza darmowa strategia to połączenie dwóch warstw**:
1. **Ten bot** odpytuje bezpośrednio regionalne sklepy (US, UK, DE, FR, NL, PL, CA, AU) + Google News EN/DE — często łapie produkt w sklepie **zanim** albo dokładnie wtedy, gdy pojawi się post na Instagramie.
2. **Dzwoneczek na Instagramie** (wszystkie posty + Stories) włączony wyłącznie dla Twoich **5–10 ulubionych artystów** (np. Olivia Rodrigo, Taylor Swift, Sabrina Carpenter, Lana Del Rey) jako darmowe uzupełnienie.

---

## 🚨 Rodzaje alertów

- `🚨 ULTRA HYPE` — rzadkie wydania (`signed`, `signiert`, `liquid`, `zoetrope`, `test pressing`, `numbered`, `obi`, `/100–/1000`, `vault`, `pop-up`, `ivc`, `one-step`, `direct-to-acetate`, `blue room`, Blood Records / Bad World / Third Man).
- `🔥 GORĄCY DROP` — nowy dostępny winyl topowego artysty.
- `♻️ RESTOCK` / `🚨 ULTRA HYPE • ♻️ RESTOCK` — wyprzedany wcześniej winyl wrócił na stan (`available: False → True`).
- `👀 PRE-DROP / NOWY PRODUKT (CHWILOWO BRAK)` — zupełnie nowy winyl pojawił się jako niedostępny w oficjalnym sklepie artysty lub w wytwórni limitowanej.
- `📰 ZAPOWIEDŹ / NEWS O DROPIE` — świeży artykuł z prasy muzycznej lub Google News (EN/DE) zapowiadający drop winyla artysty Tier-1.

---

## 🚀 Szybki start i Telegram

1. Instalacja:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. Test na żywych danych (bez wysyłki i bez zapisu `state.json`):
   ```powershell
   .\.venv\Scripts\python.exe main.py --dry-run
   ```
3. Skopiuj `.env.example` jako `.env` i uzupełnij `TELEGRAM_BOT_TOKEN` (od `@BotFather`) oraz `TELEGRAM_CHAT_ID` (od `@userinfobot`, pamiętaj kliknąć `/start` w swoim bocie).
4. Przetestuj wysyłkę:
   ```powershell
   .\.venv\Scripts\python.exe main.py --test-notify
   ```
5. Tryb snajperski (np. co 30 s przed spodziewanym dropem):
   ```powershell
   .\.venv\Scripts\python.exe main.py --watch --interval 30
   ```
6. **GitHub Actions 24/7**: wypchnij repozytorium na publiczny GitHub (bez `.env`), dodaj sekrety w **Settings → Secrets and variables → Actions**, ustaw *Read and write permissions* w *Workflow permissions* i uruchom workflow pierwszy raz ręcznie (cichy baseline zapisze `state.json`).
