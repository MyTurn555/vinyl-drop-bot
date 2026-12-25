# 💿 vinyl-drop-bot

Kompletny, modułowy i **w 100% darmowy** bot w Pythonie monitorujący **61 zweryfikowanych źródeł** na całym świecie (**US, UK, DE, FR, NL, PL, CA, AU** + globalny radar newsów, **Google News RSS EN/DE** oraz dedykowany **Urban Outfitters Vinyl Radar**).

Nastawiony ściśle pod **rynek polski i europejski** (Pop / Pop-Alt + **Nu-Metal & Rock** jak Linkin Park, Deftones, System Of A Down, Slipknot, Korn, BMTH, My Chemical Romance, Paramore; **rap** tylko dla absolutnych graili!). Zero spamu zwykłymi winylami, zero ubrań/litografii/plakatów/CD, priorytet dla **`✍️ SIGNED`** i **`✨ NIETYPOWY WINYL`**.

---

## ⚡ Dwa tryby pracy (jak łapać dropy znikające w < 1 minutę?)

1. **Tryb snajperski `--watch` (NAJSZYBSZY — co 30 sekund)**
   ```powershell
   .\.venv\Scripts\python.exe main.py --watch --interval 30
   ```
   - Odpytuje równolegle **50 sklepów Shopify + Świat Książki GraphQL + 10 kanałów RSS** z cache `ETag / HTTP 304 Not Modified`.
2. **Darmowe 24/7 na GitHub Actions (`*/5 * * * *`)**
   - Darmowe zabezpieczenie w chmurze co ok. 5–10 minut na zapowiedzi, pre-dropy i restocki.

---

## 🌍 Monitorowane źródła (50 Shopify + Świat Książki PL GraphQL + 10 RSS)

- **Polskie sklepy (PL, PLN — tryb `filtered`, żeby nie spamować zwykłymi wydaniami sklepowymi)**:
  - **Świat Książki PL** ([sources_swiatksiazki.py](file:///d:/Antigravity/Vinyle/sources_swiatksiazki.py)) — publiczne API GraphQL (kategoria winyle `155`: przedsprzedaże + nowości). Z uwagi na szeroki katalog masowy działa w trybie `filtered`: powiadamia **wyłącznie**, gdy pojawi się autograf, RSD, numerowany nakład lub nietypowe tłoczenie!
  - **MusicDrop PL (Universal)** (`musicdrop.pl`, Shopify HTTP 200, tryb `filtered`).
- **Oficjalne sklepy Nu-Metal / Rock (`mode: "official_artist_vinyl"`)**:
  - `Linkin Park`, `Deftones` (US & EU/UK), `System Of A Down`, `Twenty One Pilots`, `Paramore`, `My Chemical Romance` + `Revolver Magazine` & `Warner Music EU` (`mode: "filtered"`).
- **Rap (`ultra_only_artists`)**: Travis Scott, Kendrick Lamar, Frank Ocean, Tyler, the Creator, Kanye West, Playboi Carti, MF DOOM, Mac Miller, Taco Hemingway, PRO8L3M — **ignorowani** dla zwykłych wydań; alert leci WYŁĄCZNIE dla ekstremalnych graili (`signed`, `liquid`/`filled`, `zoetrope`, `shaped`/`die-cut`, `hologram`, `test pressing`, `obi`, `/100–/500`, Blood Records / Bad World / Third Man). Pure hip-hop sklepy (`Get On Down`, `Fat Beats`) wyłączone.
- **Ultra-limitowane wytwórnie (`mode: "artist_only"`)** — tylko artyści Tier-1 (`🚨 ULTRA HYPE`), z dopasowaniem także po `url_slug`:
  - `Third Man Records UK & US`, `Blood Records`, `Bad World`.
- **Oficjalne regionalne sklepy topowych artystów (`mode: "official_artist_vinyl"`)**:
  - **Olivia Rodrigo** (US, UK, DE), **Taylor Swift** (US, UK, DE, FR), **Sabrina Carpenter** (US, UK), **Billie Eilish** (US, UK), **Lana Del Rey** (US), **Ariana Grande** (US, UK, DE), **Lady Gaga** (US, UK, DE), **The Weeknd** (US, UK), **Charli XCX** (US, EU).
- **Wytwórnie i sklepy butikowe / regionalne (`mode: "filtered"`)** — wymagają artysty Tier-1 + **realnego słowa rzadkości lub autografu** (już bez ogólnych słów typu `limited`/`exclusive`/`collector`, które puszczały zwykłe płyty!):
  - **US / UK**: `Interscope Records`, `Republic Records`, `The Sound of Vinyl UK & US`, `Vertigo Vinyl`, `Newbury Comics`, `Turntable Lab`, `Graffiti Records`, `Get On Down`, `Fat Beats`, `Mondo`, `Crash Records`, `1-2-3-4 Go! Records`, `Plaid Room Records`, `Assai Records`, `Recordstore UK`, `Polydor UK`.
  - **EU / DE / CA / AU**: `The Circle DE`, `Bravado DE`, `Platenzaak NL`, `Vinyl Collector FR`, `UMusic Canada`, `The Sound of Vinyl AU`.
- **Urban Outfitters Vinyl Radar (`gnews-urban-outfitters`)** + **Globalny radar newsów RSS (`mode: "news_vinyl"`)**:
  - Bezpośrednie odpytywanie `urbanoutfitters.com` zwraca **HTTP 403 (ochrona anty-botowa)**, dlatego UO jest monitorowane przez dedykowany kanał **Google News RSS dla ekskluzywnych dropów winyli UO** (łapie też zbiorcze dropy typu *Singles Day*).
  - Pozostałe kanały: Google News Pop (EN), Hip-Hop/Rock (EN), DE/EU (`vinyl / schallplatte / lp`), `SuperDeluxeEdition`, `BrooklynVegan`, `Stereogum`, `Pitchfork News`, `The Second Disc`, `NME Music`.
- **Wyłączone (`"enabled": false`)**: `r/VinylReleases` RSS (HTTP 404).

---

## 🚨 Rodzaje alertów (priorytet dla `✍️ SIGNED` i `✨ NIETYPOWY WINYL`)

- `✍️ SIGNED • ✨ NIETYPOWY • 🚨 ULTRA HYPE` / `✍️ SIGNED • 🚨 ULTRA HYPE` / `✍️ SIGNED • ♻️ RESTOCK` — winyle **z podpisem / autografem** (EN/DE/FR/PL, w tym zestawy `+ signed art card`).
- `✨ NIETYPOWY WINYL • 🚨 ULTRA HYPE` / `✨ NIETYPOWY • ♻️ RESTOCK` / `✨ NIETYPOWY • 👀 PRE-DROP` — **nietypowe / kolekcjonerskie tłoczenia** (`liquid`/`blood`/`sand`/`glitter`/`sequin`/`petal`/`confetti-filled`, `shaped` / `heart-shaped` / `star-shaped` / `butterfly-shaped`, `die-cut`, `zoetrope`, `hologram`, `glow-in-the-dark`, `lenticular`, `scented`, `laser-etched`, `tiny vinyl` / `3-inch` / `4-inch`, `lathe-cut`, `flexi-disc`, `direct-to-acetate`, `pop-up`, `double/parallel groove`).
- `🚨 ULTRA HYPE` — pozostałe bardzo rzadkie edycje (`test pressing`, `numbered`, `obi`, `/100–/1000`, `limited to`, `vault`, `ivc`, `one-step`, Blood Records / Bad World / Third Man).
- `🔥 GORĄCY DROP` — nowy dostępny winyl artysty Tier-1 (np. na Świat Książki PL / MusicDrop PL lub w oficjalnym sklepie artysty).
- `♻️ RESTOCK` — wyprzedany wcześniej winyl wrócił na stan (`available: False → True`).
- `👀 PRE-DROP / NOWY PRODUKT (CHWILOWO BRAK)` — nowy winyl wrzucony jeszcze jako niedostępny.
- `📰 ZAPOWIEDŹ / NEWS O DROPIE` — świeży artykuł z prasy muzycznej, Google News EN/DE lub **Urban Outfitters Vinyl Radar**.

---

## 🚀 Szybki start i Telegram

1. Instalacja:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. Podgląd na żywych danych (bez wysyłki i bez zapisu `state.json`):
   ```powershell
   .\.venv\Scripts\python.exe main.py --dry-run
   ```
3. Skopiuj `.env.example` jako `.env` i uzupełnij `TELEGRAM_BOT_TOKEN` oraz `TELEGRAM_CHAT_ID`.
4. Test powiadomień:
   ```powershell
   .\.venv\Scripts\python.exe main.py --test-notify
   ```
5. Tryb snajperski na dropy < 1 min:
   ```powershell
   .\.venv\Scripts\python.exe main.py --watch --interval 30
   ```
6. **GitHub Actions 24/7**: wypchnij kod na publiczny GitHub (bez `.env`), ustaw sekrety `TELEGRAM_BOT_TOKEN` i `TELEGRAM_CHAT_ID` oraz uprawnienie *Read and write permissions*.
