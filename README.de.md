# Agent usage ledger

[English](README.md) · [简体中文](README.zh-CN.md) · Deutsch

Ich nutze dieses Tool, um Fehler zu finden, die eine Tagessumme verdecken kann, etwa einen Task-Zähler, der um Mitternacht zurückgesetzt wird. Es prüft jeden Request gegen die laufenden Zähler seines Tasks und gibt dann Tagessummen in UTC aus. Das Event-Format und die Beispieldaten sind synthetisch.

## Ausführen

Die folgenden Befehle habe ich mit Python 3.9 und 3.14 unter macOS getestet. Sie nutzen nur die Standardbibliothek. Im Wurzelverzeichnis des Repositorys ausführen.

```sh
python3 count_usage.py events.jsonl
```

Die fünf Zeilen der Eingabe beschreiben vier verschiedene Requests. Entfernt man das Duplikat und ordnet jeden Request seinem UTC-Datum zu, ergeben sich diese zwei Zeilen.

```csv
date,input,cached,uncached,output,total
2040-04-15,18,6,12,4,22
2040-04-16,12,5,7,5,17
```

Diese von Hand berechneten Zeilen liegen in `expected.csv`. Dieser Befehl vergleicht den Bericht damit.

```sh
python3 count_usage.py --check expected.csv events.jsonl
```

Er gibt `OK: 2 UTC days match expected.csv` aus. Ich kann mehrere Eingaben in einem Lauf übergeben. Ein Dateiname mit der Endung `.gz` schaltet die gzip-Dekomprimierung ein. Die Felder und die Rechnung beschreibe ich in [den Abrechnungsregeln](accounting.md).

## Einen Zählfehler reproduzieren

```sh
python3 count_usage.py examples/midnight-reset.jsonl
```

Der Task hat vor Mitternacht 8 Input-Tokens verbraucht und nach Mitternacht 2. Beim zweiten Request zeigt sein Gesamtzähler 2. Der Befehl endet mit Status 1 und nennt das Feld in Zeile 2.

```text
error: examples/midnight-reset.jsonl:2: reset-02 cumulative.input: expected 10, got 2
```

Der Fehler geht auf die Standardfehlerausgabe. Das Programm gibt eine Tagestabelle erst aus, wenn jeder Request die Prüfung besteht.

## Tests und Grenzen

```sh
tests/run.sh
```

Die Offline-Tests brauchen eine POSIX-Shell und Python. Mit `PYTHON` kann ich einen anderen Interpreter wählen.

Ich nutze das für vollständige Task-Verläufe, die in den Speicher passen. Die Prüfung erkennt einen Reset oder eine fehlende Sequenznummer. Wenn beide gelieferten Zähler im selben Fehler übereinstimmen, kann sie trotzdem bestehen. Getestet habe ich nur mit synthetischen Daten.
