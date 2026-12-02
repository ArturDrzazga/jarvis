# Jarvis — Notatki projektowe

## Data utworzenia projektu
2026-12-01

## Cel
Budowa Jarvisa (osobisty asystent AI, główny koordynator) oraz Fridaya (agent programistyczny podległy Jarvisowi).

## Aktualny status
- CLAUDE.md utworzony
- Friday skonfigurowany

## Status na 2026-12-01

- Utworzono strukturę projektu (jarvis/, tests/)
- Zaimplementowano moduł notes.py (save, load, list)
- Zaimplementowano moduł tasks.py (create, load, list)
- Zaimplementowano moduł cli.py (menu 1-5)
- Utworzono main.py jako punkt wejścia
- Podpięto menu do notes i tasks
- Zaimplementowano moduł agent.py (Claude Agent SDK, run_friday)
- Autoryzacja Fridaya: subskrypcja claude.ai (NIE API), tryb tylko do odczytu
- Próba Fridaya zakończona sukcesem
- Dodano requirements.txt (claude-agent-sdk) i requirements-dev.txt (pytest)
- Dodano .gitignore (env, pycache, IDE, notes/, tasks/)
- Testy przechodzą (35)

## Status na 2026-12-02

- Integracja Jarvis ↔ Friday działa end-to-end
- Dodano test run_friday z mockiem query() (bez faktycznego wywołania SDK)
- Dodano opcję menu 5 "Uruchom Fridaya na zadaniu" (Wyjście przeniesione na 6)
  - wybór zadania z tasks/ po numerze, raport Fridaya wypisywany w terminalu
  - obsługa błędów: brak zadań, nieprawidłowy numer, błąd Fridaya
- Raporty Fridaya zapisywane do Obsidiana (moduł obsidian.py)
  - lokalizacja: <OBSIDIAN_VAULT_PATH>/Jarvis/Friday/ (podfolder tworzony automatycznie)
  - nazwa pliku: "Raport Fridaya - <tytuł> <data>.md", np. "Raport Fridaya - setup 2026-12-02.md"
  - data w nazwie zachowuje historię; kolejny raport z tego samego dnia dostaje sufiks " (2)", " (3)"…
  - istniejące pliki nigdy nie są nadpisywane
  - ścieżka vaultu tylko ze zmiennej środowiskowej OBSIDIAN_VAULT_PATH (nie trafia do repo)
  - brak zmiennej lub błąd zapisu: raport nadal widoczny w terminalu, nic nie trafia do notes/
- Tryb zapisu Fridaya (agent.py)
  - domyślnie tylko odczyt: Read, Glob, Grep
  - z allow_write=True: dodatkowo Write i Edit, wyłącznie w tasks/ i notes/
  - każdy zapis wymaga zatwierdzenia użytkownika w terminalu (domyślna odpowiedź: nie)
  - zapis poza tasks/ i notes/ (np. jarvis/, tests/, .env, poza repo) odrzucany bez pytania
  - Bash i inne narzędzia niedostępne
  - opcja 5 pyta "Pozwolić Fridayowi na zapis plików? (t/n)"; tylko wyraźne "t" włącza zapis
- Testy przechodzą (83)
- Test end-to-end z zapisem przeszedł pomyślnie

## Następne kroki
- Rozszerzenie o kolejne agenty (research, mail, kalendarz)
- Ewentualnie LangGraph dla złożonych przepływów
- Zawężenie obsługi błędów Fridaya w CLI do konkretnych typów wyjątków SDK
