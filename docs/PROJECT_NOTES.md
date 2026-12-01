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

## Następne kroki
- Opcja menu: "Uruchom Fridaya na zadaniu"
- Integracja Jarvis → Friday przez SDK
- Decyzja o uprawnieniach Fridaya do zmian w plikach (obecnie tylko odczyt)
