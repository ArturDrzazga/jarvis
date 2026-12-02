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

- Dodano test run_friday z mockiem query() (bez faktycznego wywołania SDK)
- Dodano opcję menu 5 "Uruchom Fridaya na zadaniu" (Wyjście przeniesione na 6)
  - wybór zadania z tasks/ po numerze, raport Fridaya wypisywany w terminalu
  - obsługa błędów: brak zadań, nieprawidłowy numer, błąd Fridaya
- Testy przechodzą (43)

## Następne kroki
- Ręczna próba opcji 5 z prawdziwym Fridayem na przykładowym zadaniu
- Zawężenie obsługi błędów Fridaya w CLI do konkretnych typów wyjątków SDK
- Integracja Jarvis → Friday przez SDK
- Decyzja o uprawnieniach Fridaya do zmian w plikach (obecnie tylko odczyt)
