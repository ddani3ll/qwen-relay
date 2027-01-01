# Qwen Relay v3

Prywatna kolejka GitHub Issues do obsługi lokalnej Ollamy i testów Guardian Intelligence. To repozytorium zawiera wyłącznie narzędzie. Nie publikuj tutaj zadań ani wyników.

## Sterowanie z telefonu

Na Kali sprawdź konto i adres Ollamy według instrukcji poniżej. Zatrzymaj stary monitor i uruchom z katalogu repozytorium:

```bash
python3 -B -m unittest -q && python3 -B relay_v3.py
```

Pozostaw jeden proces na jednym komputerze. W prywatnym [Guardian-Monitor](https://github.com/TraceGuardianUK/Guardian-Monitor/issues) znajdź **Guardian status** z napisem Monitor v3 i świeżą godziną UTC. Kontrola odbywa się co minutę, dłuższe operacje opóźniają kolejny cykl. CPU i RAM dotyczą Kali. VRAM oznacza pamięć przypisaną modelowi przez Ollamę. Brak pomiaru obciążenia GPU i CPU hosta Windows.

Utwórz nowe zgłoszenie jako właściciel kolejki.

| Dokładny tytuł | Opis | Po potwierdzeniu |
| --- | --- | --- |
| RELAY START | np. `qwen4-codex:32k` | Ładuje zainstalowany model na 10 minut i wybiera go dla kolejki tekstowej po weryfikacji w ps. |
| RELAY STOP | dokładna nazwa modelu | Zwalnia model. Jeśli był wybrany, pauzuje kolejkę tekstową. |
| RELAY TEST | zostaw pusty | Testuje kopię lokalnego kodu w bubblewrap. Udostępnia wyłącznie zbiorczy wynik. |

1. Sprawdź operację, nazwę lub skrót wersji w komentarzu. Jeśli się zgadzają, skopiuj sam tekst `ZATWIERDZAM ...` jako nowy komentarz w tym samym zgłoszeniu w ciągu 15 minut. Nie edytuj komentarza. Aby anulować, zamknij przed zatwierdzeniem.
2. Poczekaj na komentarz z wynikiem. Po wygaśnięciu, zmianie wersji lub edycji zadania zamknij zgłoszenie i utwórz nowe. Nieobsługiwane nazwy, PR, cudze zgłoszenia i wątki ze 100 komentarzami są pomijane. Przy przerwaniu sprawdź stan przed ponowieniem. Lokalny zapis próby zapobiega automatycznemu powtórzeniu po restarcie. Nie usuwaj katalogu stanu.
3. Pierwszy start v3 wstrzymuje kolejkę tekstową do wyboru modelu. Wybór przeżywa restart i wygaśnięcie modelu w pamięci. Następne QWEN CHECK, TASK lub DRAFT mogą go załadować ponownie. Te trzy zadania działają bez dodatkowego kodu, w tym wcześniejsze otwarte zadania. Przed START przejrzyj kolejkę. STOP nie przerywa trwającej odpowiedzi.

Domyślna lista lokalna to `qwen4-codex:32k,qwen4:35b-a3b`. Możesz przed startem ustawić `QWEN_RELAY_MODELS` na listę zaufanych nazw GGUF z tagami oddzielonych przecinkami bez spacji. Wybieraj modele tekstowe obsługujące ustawienia kolejki (32K, think=false). Relay sprawdza tagi i skróty lokalne. Nie instaluje modeli. Używaj zaufanego serwera Ollama w trybie lokalnym. Testy wymagają zaufanego projektu, .venv i działającego bwrap. Brak izolacji oznacza brak uruchomienia testów.

Kod potwierdzenia chroni przed przypadkowym wykonaniem. Każdy z dostępem do konta właściciela może też zatwierdzać. To nie jest drugi składnik logowania. Nie udostępniaj konta ani tokenów. Skrypt nie wykonuje poleceń powłoki z Issues. Zatrzymasz go przez Ctrl+C.

## Tryb zgodności v2

### Uruchomienie na Kali

Potrzebujesz Pythona 3.11+, GitHub CLI z dostępem do zgłoszeń jako `ddani3ll` i modelu `qwen4-codex:32k`. Katalog `~/Projects/Guardian-Intelligence` musi istnieć. Kod znajduje się w tym repozytorium. Kolejka pozostaje w [Guardian-Monitor](https://github.com/TraceGuardianUK/Guardian-Monitor/issues).

1. Sprawdź konto poleceniem `gh auth status`.
2. Jeśli Ollama działa na hoście Windows, ustaw w terminalu `export QWEN_RELAY_URL=http://ADRES_HOSTA:11434`, zastępując ADRES_HOSTA adresem z zaufanej sieci lokalnej. Domyślnie używany jest adres 127.0.0.1. Ruch HTTP nie jest szyfrowany.
3. Zatrzymaj poprzedni monitor za pomocą Ctrl+C. Obie wersje współdzielą blokadę i katalog wyników.
4. Uruchom `python3 qwen_relay.py`. Zostaw terminal otwarty. Ctrl+C zatrzymuje proces.

### Kolejka

Utwórz zgłoszenie na koncie właściciela w prywatnym Guardian-Monitor. Użyj dokładnego tytułu z tabeli. Zadanie wpisz w opisie, do 4000 znaków.

| Tytuł | Wynik |
| --- | --- |
| QWEN CHECK | Oczekuje OK i zamyka zgłoszenie po udanym teście. |
| QWEN TASK | Zapisuje odpowiedź lokalnie i zamyka zgłoszenie. Dla nowego zadania utwórz nowe zgłoszenie. |
| QWEN DRAFT | Zapisuje szkic lokalnie i dodaje go jako komentarz do recenzji. Zgłoszenie pozostaje otwarte. |

Co pięć minut skrypt sprawdza do 100 ostatnio aktualizowanych otwartych zgłoszeń i PR. Pomija PR i wpisy innych autorów. Panel Guardian status podaje czas UTC, stan załadowania modelu oraz rozmiary i daty modyfikacji dwóch monitorowanych plików. Wyniki pozostają w `~/.local/state/guardian-monitor/`.

## Granice działania

Model otrzymuje tekst zadania. Skrypt nie wykonuje odpowiedzi w powłoce, nie edytuje kodu projektu i nie wdraża zmian. Recenzja i akceptacja są ręczne. Do recenzji podawaj numer zgłoszenia i identyfikator wersji szkicu.

Używaj wyłącznie danych syntetycznych. Opisy i opublikowane komentarze są widoczne dla osób z dostępem do kolejki. Filtr szkiców wykrywa tylko część informacji wrażliwych. Nie umieszczaj sekretów ani danych osobowych w zadaniach.

## Testy offline

Uruchom `python3 -m unittest -v` z katalogu repozytorium. Testy zastępują GitHub i Ollamę atrapami i używają tymczasowego katalogu wyników.

## Recenzja kodu i testów Guardian Intelligence

Moduł `review.py` działa obok monitora. Uruchamiaj go na Kali z katalogu qwen-relay, tylko dla zaufanego projektu. Nie przyjmuje poleceń z GitHuba ani od modelu.

| Polecenie | Działanie |
| --- | --- |
| `python3 review.py` | Lokalny podgląd raportu, bez kontaktu z GitHubem. |
| `python3 review.py --send` | Jednorazowy test i wysłanie do prywatnego Guardian-Monitor. |
| `python3 review.py --send --watch` | Pierwsza kontrola od razu, potem co 5 minut. Ctrl+C kończy pracę. |

Tryb jednorazowy uruchamia lokalny kod testów z uprawnieniami użytkownika. Tryb ciągły używa programu bubblewrap (`bwrap`) z wyłączoną siecią i ograniczonym widokiem plików. Wymaga działających przestrzeni nazw użytkownika, systemowego Pythona z /usr i środowiska .venv w katalogu projektu. Gdy izolacja jest niedostępna, raport może zawierać diff ze statusem INCOMPLETE. Testy nie są wtedy ponawiane bez izolacji w trybie ciągłym.

- Raport zawiera różnice względem HEAD dla guardian/ingestion.py i tests/test_ingestion.py, w tym zmiany w indeksie i nowe pliki. Przed pierwszym commitem bazą jest pusty zbiór. Nowy plik będzie widoczny w całości. Brak różnic oznacza brak zgłoszenia.
- Testy pytest działają na tymczasowej kopii modułów Pythona, testów i wybranych plików konfiguracyjnych, bez kopiowania bazy i raportów. Limit wynosi 120 sekund. Wtyczki zewnętrzne nie są automatycznie ładowane. Kod i wyniki nie są przekazywane Ollamie.
- Zgłoszenie GUARDIAN REVIEW zawiera identyfikator kopii i zbiorcze wyniki z JUnit XML. Nie zawiera surowych logów. CHECK wymaga sprawdzenia, INCOMPLETE oznacza brak pełnego wyniku. Raport nie potwierdza objęcia testami każdej funkcji.
- Skrypt wstrzymuje raport przy zmianie kopii podczas testów, dowiązaniach, niektórych wzorcach sekretów lub różnicy większej niż 48 000 bajtów. Filtr nie wykrywa wszystkich danych wrażliwych. Przed włączeniem wysyłki przejrzyj zawartość obu plików.
- Lokalny znacznik i porównanie ostatnich 100 zgłoszeń ograniczają duplikaty. Decyzję podejmij po recenzji, podając numer zgłoszenia i wersję. Akceptacja nie wykonuje zmian ani wdrożeń.
