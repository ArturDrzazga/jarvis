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
- Test end-to-end z zapisem przeszedł pomyślnie
- Opcja 6 "Utwórz zadanie z opisu"
  - jedno zdanie → Friday (tylko odczyt) przygotowuje szkic: tytuł i treść (draft_task, odpowiedź w JSON)
  - Jarvis pokazuje szkic i pyta "Zapisać zadanie? (t/n)"; zapis do tasks/ tylko po "t"
  - tytuł oczyszczany ze znaków niedozwolonych w nazwach plików; istniejące zadanie nie jest nadpisywane (sufiks " (2)")
- Opcja 7 "Tryb rozmowy"
  - pętla: zdanie → szkic zadania → "Zapisać zadanie? (t/n)"
  - "t" oznacza zapis zadania i od razu uruchomienie Fridaya (z pytaniem o tryb zapisu, jak w opcji 5)
  - raport w terminalu i w Obsidianie (Jarvis/Friday/)
  - błędy nie przerywają rozmowy; "exit" lub "koniec" wraca do menu
  - "szukaj: ..." lub "research: ..." uruchamia research; "rozwiń" pokazuje sekcję ostatniego researchu
  - bez prefiksu zdanie zawsze jest zadaniem (brak automatycznej klasyfikacji)
- Opcja 8 "Research w internecie" (moduł research.py)
  - osobny agent z dostępem tylko do WebSearch i WebFetch (bez plików, Bash i ustawień projektu)
  - odpowiedź po polsku w JSON: digest + pełny raport
  - digest (do ok. 500 tokenów): bezpośrednia odpowiedź, 3-7 kluczowych faktów, źródła, poziom pewności
  - użytkownik widzi digest; "rozwiń" pokazuje jedną wybraną sekcję pełnego raportu, nie cały raport
  - raport do Obsidiana: <OBSIDIAN_VAULT_PATH>/Jarvis/Research/"Research - <temat> <data>.md"
    (zapytanie, digest i pełny raport)
  - te same zasady co dla raportów Fridaya: data w nazwie, sufiks " (2)", brak nadpisywania
  - bez vaultu: komunikat, pełny raport dostępny przez "rozwiń" do końca sesji
- Pamięć sesji (moduł session_memory.py)
  - jedna notatka na uruchomienie: notes/session-YYYY-MM-DD-HHMM.md (notes/ jest w .gitignore)
  - plik tworzony przy pierwszym zdarzeniu; sesja bez zdarzeń nie zostawia pliku
  - wpisy zapisywane od razu, bez pytania: zadania, research (z digestem), decyzje użytkownika
    (zapis zadania, tryb zapisu Fridaya, każde zatwierdzenie/odrzucenie zapisu Fridaya), wyniki Fridaya
  - "## Podsumowanie sesji": co ustaliliśmy, co zrobiliśmy, otwarte pytania, następne kroki
  - podsumowanie pisze agent bez żadnych narzędzi; gdy zawiedzie, powstaje z listy wpisów
  - aktualizowane przy wyjściu z trybu rozmowy i przy zamknięciu Jarvisa (także Ctrl+C);
    sekcja jest zastępowana, wpisy przebiegu zostają
- Aktualne menu: 1-4 notatki i zadania, 5 Friday na zadaniu, 6 zadanie z opisu,
  7 tryb rozmowy, 8 research, 9 wyjście
- Testy przechodzą (180)

## Następne kroki
- Ręczna próba opcji 6, 7, 8 i podsumowania sesji
  (odpowiedź w JSON, WebSearch i agent podsumowujący przy logowaniu przez subskrypcję)
- Rozszerzenie o kolejne agenty (mail, kalendarz)
- Ewentualnie LangGraph dla złożonych przepływów
- Zawężenie obsługi błędów agentów w CLI do konkretnych typów wyjątków SDK
