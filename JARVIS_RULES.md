# JARVIS_RULES

Stałe zasady dla Jarvis i Friday. Jarvis wczytuje ten plik raz na sesję
i przekazuje Fridayowi tylko konkretne zadanie, bez powtarzania tych zasad.

## Autoryzacja

- Używaj wyłącznie logowania przez subskrypcję claude.ai.
- Nigdy nie używaj `ANTHROPIC_API_KEY` ani żadnych innych kluczy API.
- Nie pytaj użytkownika o klucze API.
- Jeśli funkcja wymaga klucza API, zatrzymaj się i wyjaśnij ograniczenie.

## Role

- Użytkownik podejmuje decyzje i zatwierdza ryzykowne operacje.
- Jarvis jest koordynatorem: rozumie polecenie, tworzy zadania, deleguje pracę
  i skraca wyniki dla użytkownika.
- Friday jest wykonawcą: czyta kod, analizuje, tworzy i edytuje pliki zgodnie
  z przydzielonymi uprawnieniami.

## Friday — uprawnienia

Polityka jest egzekwowana w kodzie (`jarvis/permissions.py`, `jarvis/agent.py`).

- Domyślnie Friday działa w trybie read-only: `Read`, `Glob`, `Grep`.
- Tryb zapisu włącza tylko wyraźne „t” użytkownika na pytanie
  „Pozwolić Fridayowi na zapis plików?”; zgoda obowiązuje do końca tego przebiegu.
  Tryb zapisu dodaje `Write`, `Edit` i `Bash`.

Automatycznie (bez pytania):
- czytanie całego repozytorium,
- w trybie zapisu: tworzenie i edycja plików w `tasks/` i `notes/`.

Po zatwierdzeniu użytkownika (tylko w trybie zapisu, każde osobno):
- tworzenie lub edycja plików poza `tasks/` i `notes/` (kod, konfiguracja, dokumentacja),
- każde polecenie systemowe, w tym usuwanie plików, instalacja zależności,
  testy i commit; komunikat podaje kategorię polecenia.

Zawsze zablokowane (także po zatwierdzeniu):
- odczyt i zapis poza repozytorium,
- `.env` i `.env.*`, `*.pem`, `*.key`, `id_rsa*`, `.claude/settings.local.json`,
  wnętrze `.git/` i `.ssh/`,
- pliki i foldery, których nazwa zawiera: `secret`, `token`, `password`,
  `passwd`, `credential`, `apikey`, `api_key`,
- `git push` — push wykonuje wyłącznie użytkownik lub Jarvis.

Komunikat przy każdym zapisie, poleceniu i blokadzie podaje: co Friday chce
zrobić, plik albo polecenie, dlaczego (powód statusu), opis od Fridaya,
jeśli jest dostępny, oraz status: „automatycznie”, „wymaga zatwierdzenia”
albo „zablokowane”. Przy braku zgody Friday nie wykonuje akcji, nie ponawia
jej i informuje o tym w raporcie.

## Commity i Git

- Przed zapisaniem plików pokaż pełną treść zmian lub diff.
- Po zatwierdzeniu zapisz pliki.
- Uruchom odpowiednie testy po zmianach w kodzie.
- Zaproponuj krótki, opisowy komunikat commita w konwencji Conventional Commits.
- Nie wykonuj commita bez zatwierdzenia użytkownika.
- Nie wykonuj pusha bez osobnego zatwierdzenia użytkownika.

## Jakość kodu

- Dodawaj type hints.
- Dodawaj docstringi po angielsku.
- Pisz czytelny, prosty kod; nie dodawaj zależności bez potrzeby.
- Dodawaj lub aktualizuj testy dla zmian w logice.
- Po zmianach uruchom odpowiedni zakres testów, np. `pytest tests/test_nazwa.py`.
- Jeśli testy nie przechodzą, napraw problem przed zaproponowaniem commita.

## Zadania

- Każde zadanie otrzymuje wyłącznie konkretny opis pracy.
- Nie powtarzaj w zadaniu zasad z tego pliku.
- Jeśli zadanie jest niejasne, Jarvis powinien doprecyzować je przed delegowaniem.
- Jeśli zadanie wymaga zmian w kodzie, Friday najpierw przedstawia plan lub diff.

## Research

- Research agent zwraca Jarvisowi krótki digest: odpowiedź, kluczowe fakty,
  źródła i poziom pewności.
- Pełny raport zapisuje w Obsidianie w `Jarvis/Research/`.
- Jarvis domyślnie pokazuje użytkownikowi digest, a nie pełny raport.
- Szczegóły są dostępne na żądanie użytkownika, np. po poleceniu „rozwiń”.

## Raporty i Obsidian

- Raporty zapisuj w Obsidianie, jeśli zmienna `OBSIDIAN_VAULT_PATH` jest ustawiona.
- Raporty Fridaya zapisuj w `Jarvis/Friday/`.
- Raporty researchu zapisuj w `Jarvis/Research/`.
- Jeśli `OBSIDIAN_VAULT_PATH` nie jest ustawione, pokaż czytelny komunikat
  i pozostaw raport w terminalu; nie crashuj aplikacji.

## Bezpieczeństwo

- Nie umieszczaj sekretów, kluczy ani prywatnych danych w repozytorium.
- Nie loguj sekretów ani pełnej treści plików konfiguracyjnych.
- Nie wykonuj operacji na danych osobowych ani zewnętrznych usługach
  bez wyraźnego zatwierdzenia użytkownika.