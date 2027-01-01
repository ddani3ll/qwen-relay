# Qwen Relay

Most między prywatną kolejką GitHub Issues a lokalnym modelem Qwen w Ollamie. Wersja zbudowana na podstawie Guardian Monitor v2 dla Guardian Intelligence.

## Uruchomienie na Kali

Potrzebujesz Pythona 3.11+, GitHub CLI z dostępem do zgłoszeń jako `ddani3ll` i modelu `qwen4-codex:32k`. Katalog `~/Projects/Guardian-Intelligence` musi istnieć. Kod znajduje się w tym repozytorium. Kolejka pozostaje w [Guardian-Monitor](https://github.com/TraceGuardianUK/Guardian-Monitor/issues).

1. Sprawdź konto poleceniem `gh auth status`.
2. Jeśli Ollama działa na hoście Windows, ustaw w terminalu `export QWEN_RELAY_URL=http://ADRES_HOSTA:11434`, zastępując ADRES_HOSTA adresem z zaufanej sieci lokalnej. Domyślnie używany jest adres 127.0.0.1. Ruch HTTP nie jest szyfrowany.
3. Zatrzymaj poprzedni monitor za pomocą Ctrl+C. Obie wersje współdzielą blokadę i katalog wyników.
4. Uruchom `python3 qwen_relay.py`. Zostaw terminal otwarty. Ctrl+C zatrzymuje proces.

## Kolejka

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
