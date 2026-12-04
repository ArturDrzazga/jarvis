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
- Tryb zapisu Fridaya (agent.py) — pierwsza wersja, zastąpiona polityką uprawnień (niżej)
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
- Notatka dzienna (moduł session_memory.py; zastąpiła wcześniejszą notatkę na sesję)
  - jeden plik na dzień w vaultcie Obsidiana: <OBSIDIAN_VAULT_PATH>/Jarvis/Dziennik/YYYY-MM-DD.md
    (wcześniej notes/YYYY-MM-DD.md; plików do przeniesienia nie było)
  - folder Jarvis/Dziennik/ tworzony przy pierwszym wpisie
  - bez OBSIDIAN_VAULT_PATH notatka dnia jest wyłączona: jeden komunikat przy starcie, wpisy z tego
    uruchomienia nie są zapisywane, /end-day informuje, że notatka nie jest dostępna
  - struktura: "# Dziennik — YYYY-MM-DD", "## Przebieg" z wpisami "- [HH:MM] [rodzaj] tekst",
    "## Podsumowanie dnia"
  - plik tworzony przy pierwszym wpisie dnia; kolejne uruchomienia Jarvisa tego dnia dopisują do niego;
    po północy wpisy trafiają do pliku nowego dnia
  - wpisy zapisywane od razu, bez pytania: zadania, research (z digestem), decyzje użytkownika
    (zapis zadania, tryb zapisu Fridaya, każde zatwierdzenie/odrzucenie zapisu Fridaya), wyniki Fridaya
  - "## Podsumowanie dnia" powstaje tylko po komendzie /end-day (w menu lub w trybie rozmowy),
    nie przy każdym wyjściu z sesji
  - obejmuje wszystkie wpisy z całego dnia (wszystkie uruchomienia): co ustaliliśmy,
    co zrobiliśmy, otwarte pytania, następne kroki
  - podsumowanie pisze agent bez żadnych narzędzi; gdy zawiedzie, powstaje z listy wpisów
  - kolejne /end-day tego samego dnia zastępuje sekcję, wpisy przebiegu zostają
  - stare notes/session-*.md zostają bez konwersji
- Retencja starych plików (moduł retention.py)
  - uruchamiana na końcu sesji: przy wyjściu z trybu rozmowy lub z Jarvisa, raz na uruchomienie
    (nie przy starcie, nie po Ctrl+C); nie tworzy podsumowania dnia
  - szuka plików starszych niż RETENTION_DAYS (zmienna środowiskowa, domyślnie 30;
    niepoprawna wartość lub < 1 → ostrzeżenie i 30)
  - tylko pliki tworzone przez Jarvisa: Jarvis/Dziennik/YYYY-MM-DD.md, notes/session-*.md,
    Jarvis/Friday/"Raport Fridaya - *.md", Jarvis/Research/"Research - *.md"; ręczne notatki nietknięte
  - wiek liczony z daty w nazwie pliku; pliki z dzisiaj i bez daty w nazwie nigdy nie są usuwane
  - usuwanie tylko po zatwierdzeniu: lista plików i pytanie "Usunąć? (t/n)" (zgodnie z JARVIS_RULES.md)
  - decyzja i "Usunięto N plików starszych niż N dni." zapisywane w notatce dnia
  - bez OBSIDIAN_VAULT_PATH: czyszczone tylko notes/session-*.md, vault pominięty z komunikatem
- Dodano JARVIS_RULES.md: stałe zasady pracy Jarvisa i Fridaya (autoryzacja, uprawnienia, Git, jakość kodu)
- Polityka uprawnień Fridaya (moduł permissions.py, egzekwowana w agent.py)
  - tryb tylko do odczytu domyślnie; tryb zapisu po "t" na pytanie o zapis, ważny do końca przebiegu;
    tryb zapisu dodaje Write, Edit i Bash
  - strefy automatyczne: odczyt całego repozytorium; w trybie zapisu tworzenie i edycja w tasks/ i notes/
  - strefy wymagające zatwierdzenia (każda akcja osobno): zapis poza tasks/ i notes/ (kod, konfiguracja,
    dokumentacja); każde polecenie systemowe z kategorią: usuwanie, instalacja, testy, commit, inne
  - strefy zabronione (także po zatwierdzeniu): wszystko poza repozytorium; .env i .env.*, *.pem, *.key,
    id_rsa*, .claude/settings.local.json, .git/, .ssh/; nazwy z secret, token, password, passwd,
    credential, apikey, api_key; git push (push robi tylko użytkownik lub Jarvis)
  - komunikat: co, plik lub polecenie, dlaczego, opis od Fridaya (jeśli jest), status
    ("automatycznie" / "wymaga zatwierdzenia" / "zablokowane"); odmowa = brak akcji i informacja
  - egzekwowanie: hook PreToolUse sprawdza każde wywołanie (także odczyty), a zapisy i polecenia
    zawsze przechodzą przez zatwierdzanie (can_use_tool); nic nie jest wstępnie dozwolone
  - automatyczne zapisy, blokady i decyzje trafiają do notatki dnia
  - ograniczenia: Grep po całym repo polega na .gitignore (w nim jest .env); w poleceniach Bash
    blokowane są tylko jawne wskazania zabronionych plików, dlatego każde polecenie wymaga zatwierdzenia
- Aktualne menu: 1-4 notatki i zadania, 5 Friday na zadaniu, 6 zadanie z opisu,
  7 tryb rozmowy, 8 research, 9 wyjście; komenda /end-day = zamknięcie dnia
- Testy przechodzą (296)
- Uwaga: OBSIDIAN_VAULT_PATH ustawiona przez setx jest widoczna dopiero w nowym terminalu;
  Jarvisa uruchamiaj z terminala otwartego po jej ustawieniu

## Status na 2026-12-04
- JARVIS_RULES.md skrócony (szczegóły w sekcji „Zasady pracy” niżej)
- Zdarzenia agentów (moduł events.py): Event(kind, agent, text, data), subscribe/emit
  - final_result emituje: start („Friday pracuje”, „Research szuka”), każde narzędzie
    (nazwa i cel: plik, wzorzec, polecenie, zapytanie), koniec z użyciem tokenów albo błąd
  - dziś odbiorcy: wydruk w terminalu i notatka dnia; w przyszłości HUD
  - wadliwy odbiorca nie przerywa pracy agenta
- Pomiar tokenów: po każdej sesji agenta wpis [tokeny] w notatce dnia
  (wejście, cache odczyt/zapis, wyjście, tury, czas)
- Narzędzia MCP Jarvisa (moduł tools.py, serwer w procesie „jarvis”): draft_task, run_friday, run_research
  - cienkie nakładki na logikę menu (cli: draft_and_save, ask_friday_write, friday_on_task,
    research_and_save): te same pytania t/n, polityka Fridaya, raporty w Obsidianie, wpisy w notatce dnia
  - każdy agent ma własne ClaudeAgentOptions; wywołania w wątku roboczym (asyncio.to_thread)
  - run_friday(task_title, write): przy write=true pytanie t/n przed startem; bez „t” tylko odczyt
  - raport Fridaya dla Jarvisa przycięty do 8000 znaków (+ ścieżka; bez vaulta pełny raport w terminalu)
  - narzędzia wykonują się po kolei (threading.Lock), żeby pytania w terminalu się nie nakładały
- Profile uprawnień (permissions.py: Profile, friday_profile, jarvis_profile, decide_for)
  - Friday bez zmian; decide() = nakładka na profil Fridaya
  - Jarvis: repozytorium i <vault>/Jarvis/ (reszta vaulta zablokowana); zapis i Bash zawsze możliwe
    po zatwierdzeniu każdej akcji; po „t” na starcie automatycznie tasks/, notes/ i Jarvis/ w Obsidianie,
    ale Jarvis/Dziennik/ zawsze po zatwierdzeniu; push zablokowany; mcp__jarvis__* dozwolone
  - komunikat o pushu: „<agent> nigdy nie wykonuje pusha; push wykonuje wyłącznie użytkownik”
- Tryb „Jarvis (beta)” (moduł beta.py, opcja 9 menu; Wyjście = 10)
  - jedna trwała sesja ClaudeSDKClient (Jarvis pamięta rozmowę); opcja 7 bez zmian
  - własny krótki prompt + treść JARVIS_RULES.md wczytywana z pliku; setting_sources=[]
  - narzędzia: Read, Glob, Grep, Write, Edit, Bash (pod profilem Jarvisa) + 3 narzędzia MCP
  - env: MCP_TOOL_TIMEOUT=1800000 (30 min), ENABLE_TOOL_SEARCH=false
  - zdarzenia „Jarvis myśli”, narzędzia, [tokeny] po każdej turze; rozmowa w notatce dnia
  - exit/koniec = powrót do menu i sprzątanie na końcu sesji; /end-day działa jak w opcji 7
- Testy przechodzą (352)

## Zasady pracy — szczegóły (JARVIS_RULES.md)
- 2026-12-04: JARVIS_RULES.md skrócony do krótkiej listy reguł (ok. 2000 znaków);
  szczegóły i uzasadnienia są tutaj
- W trybie „Jarvis (beta)” treść JARVIS_RULES.md trafia do promptu systemowego Jarvisa raz na sesję;
  Friday dostaje tylko konkretne zadanie, bez powtarzania zasad
- Autoryzacja: wyłącznie logowanie przez subskrypcję claude.ai; jeśli funkcja wymaga klucza API,
  agent zatrzymuje się i wyjaśnia ograniczenie zamiast prosić o klucz
- Role: Jarvis rozumie polecenie, tworzy zadania, deleguje pracę i skraca wyniki dla użytkownika;
  Friday czyta kod, analizuje, tworzy i edytuje pliki zgodnie z przydzielonymi uprawnieniami
- Polityka uprawnień Fridaya: pełny opis stref, komunikatów i ograniczeń w sekcji „Status na 2026-12-02”
- Przebieg zmian: pełna treść lub diff → zatwierdzenie → zapis plików → testy (np.
  `pytest tests/test_nazwa.py`) → propozycja commita w konwencji Conventional Commits →
  zgoda → commit; push wymaga osobnej zgody
- Gdy testy nie przechodzą, problem naprawia się przed zaproponowaniem commita
- Research: użytkownik domyślnie widzi digest, a nie pełny raport; szczegóły na żądanie („rozwiń”)

## Następne kroki
- Test ręczny trybu „Jarvis (beta)” (lista poniżej), potem decyzja o zastąpieniu opcji 7
- Ręczna próba opcji 6, 7, 8, komendy /end-day i czyszczenia na końcu sesji
  (odpowiedź w JSON, WebSearch i agent podsumowujący przy logowaniu przez subskrypcję)
- Ręczna próba polityki uprawnień z prawdziwym Fridayem: automatyczny zapis w notes/,
  pytanie przy zapisie w kodzie i przy poleceniu, blokada .env i pusha
- Rozszerzenie o kolejne agenty (mail, kalendarz)
- Ewentualnie LangGraph dla złożonych przepływów
- Zawężenie obsługi błędów agentów w CLI do konkretnych typów wyjątków SDK

### Test ręczny Jarvis (beta)
Nowy terminal, ustawione OBSIDIAN_VAULT_PATH.
1. Start: opcja 9, „n” na automatyczny zapis; odpowiedź na „cześć”; w notatce dnia „rozmowa” i [tokeny]
2. Pamięć: drugie pytanie odwołuje się do pierwszego
3. Tool search: „jakie masz narzędzia?” — od razu draft_task, run_friday, run_research
4. Research: run_research, zdarzenia Researchu, digest wraca do Jarvisa, raport w Jarvis/Research/
5. Szkic: draft_task, pytanie t/n; po „t” zadanie zapisane, Friday nie startuje sam
6. Friday tylko odczyt: raport bez pytania o zapis (chyba że write)
7. Friday z zapisem: pytanie „Pozwolić Fridayowi na zapis plików? (t/n)” przed startem, potem zatwierdzenia
8. Jarvis bez „t”: zapis w notes/ i pytest wymagają zatwierdzenia; git push i .env zablokowane
9. Jarvis z „t”: notes/ i Jarvis/Research/ automatycznie; Jarvis/Dziennik/ z pytaniem; inny folder vaulta zablokowany
10. Hook dla MCP: brak pytań o zgodę na same narzędzia mcp__jarvis__*
11. Długi Research albo Friday (>1 min) bez błędu limitu czasu
12. /end-day tworzy podsumowanie; „koniec” wraca do menu i proponuje sprzątanie
13. Ctrl+C zamyka Jarvisa bez sprzątania
