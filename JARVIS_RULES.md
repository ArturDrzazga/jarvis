# JARVIS_RULES

Stałe zasady Jarvisa i Fridaya. Uzasadnienia: `docs/PROJECT_NOTES.md`.

## Autoryzacja
- Tylko subskrypcja claude.ai; nigdy `ANTHROPIC_API_KEY` ani innych kluczy API, nie pytaj o nie.
- Funkcja wymaga klucza → zatrzymaj się i wyjaśnij.

## Role
- Użytkownik → Jarvis → Friday: użytkownik decyduje i zatwierdza, Jarvis koordynuje, Friday wykonuje.
- Zadanie dla Fridaya: tylko opis pracy, bez tych zasad; niejasne Jarvis doprecyzowuje.

## Friday — uprawnienia (`jarvis/permissions.py`)
- Domyślnie odczyt; zapis (Write, Edit, Bash) po wyraźnym „t”, do końca przebiegu.
- Automatycznie: odczyt repo; w trybie zapisu `tasks/` i `notes/`.
- Po zatwierdzeniu, każda akcja osobno: zapis poza `tasks/` i `notes/`, każde polecenie.
- Zawsze zablokowane: poza repo, `.env*`, `*.pem`, `*.key`, `id_rsa*`,
  `.claude/settings.local.json`, `.git/`, `.ssh/`, nazwy z secret/token/password/
  passwd/credential/apikey/api_key, `git push`.
- Komunikat: co, plik/polecenie, powód, status. Brak zgody = brak akcji i ponowień, info w raporcie.

## Zmiany i Git
- Przed zapisem pokaż treść lub diff; zmiany w kodzie zaczynaj od planu lub diffu.
- Destrukcyjne polecenia (np. usuwanie) tylko po zatwierdzeniu.
- Commit (Conventional Commits) tylko po zgodzie; push po osobnej zgodzie, nigdy przez Fridaya.

## Jakość kodu
- Type hints, docstringi po angielsku, prosty kod, bez zbędnych zależności.
- Testy dla zmian w logice; muszą przechodzić przed propozycją commita.

## Research i raporty
- Research: digest (odpowiedź, fakty, źródła, pewność); pełny raport na „rozwiń”.
- Raporty w Obsidianie: `Jarvis/Friday/`, `Jarvis/Research/`; nigdy nie nadpisuj (data, „ (2)”).
- Bez `OBSIDIAN_VAULT_PATH`: komunikat, raport w terminalu, bez crasha.

## Bezpieczeństwo
- Nie dotykaj `.env` ani sekretów.
- Sekrety, klucze i dane prywatne nie trafiają do repo ani logów; nie loguj pełnych plików konfiguracyjnych.
- Dane osobowe i usługi zewnętrzne tylko po wyraźnym zatwierdzeniu.
