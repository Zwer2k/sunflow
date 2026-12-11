# Sunflow – Hinweise für Agenten

Energiemanagement für Home Assistant: Python-Backend (App/Add-on), Lit-Frontend, schlanke
HA-Integration `sunflow_ems`, Geräteprofile. Aufbau siehe `README.md` („Repository layout“).

## Vor der Arbeit lesen

- **Wärmepumpe, Heizung, Vorlauf, Räume, Hausmodell:** zuerst `design/heat_pump.md` – die
  verbindliche Spezifikation, kompakt halten (keine Historie, keine Umsetzungsdetails, kein Widerspruch zum
  Code). Geräteanbindung (Integration Daikin Heat Pump Control, Profil, Kompatibilität): `design/heat_pump_device.md`.
- **Gespeicherte Daten (SQLite, `config.json`, Migrationen):** `design/datenhaltung.md`.
- **Umsetzung der Wärmepumpen-Regelung:** in der Reihenfolge von `heat_pump.md` Abschnitt 17 (offene
  Punkte und Umsetzungsstand) – nicht stillschweigend entscheiden, sondern nachfragen.
- **Geräte und Profile:** `schema/profile.schema.json`, vorhandene Profile unter `profiles/`,
  `docs/geraete.md`.
- **Verhalten für Nutzer:** `docs/` (Deutsch) und `docs/en/` (Englisch) beschreiben, wie Sunflow sich
  verhält. Änderungen am Verhalten dort in beiden Sprachen nachziehen.

## Grundsatz: korrekte Berechnung vor zusätzlichen Regeln

Ziel ist eine nachvollziehbare, möglichst korrekte Berechnung. Regeln, die nicht dokumentiert sind
oder in vielen Abhängigkeiten zusammenwirken, führen zu verfälschten Messwerten und ungewolltem Verhalten.

- **Jede Regel steht im Design.** Filter, Schwellen, Mindestmengen und Sonderfälle in Berechnungen
  (Lernen, Regelung, Planung) gibt es nur, wenn das zugehörige Design-Dokument sie beschreibt. Was der
  Code zusätzlich tut, wird nicht stillschweigend ergänzt, sondern dem Nutzer zur Entscheidung vorgelegt
  (Arbeitsliste: `design/heat_pump_undocumented.md`).
- **Eine Bedingung an genau einer Stelle.** Ob ein Messwert gültig ist, entscheidet eine einzige,
  dokumentierte Definition (z. B. „gültiger Heizbetrieb“). Keine zweite, versteckte Prüfung derselben
  Frage an anderer Stelle (im Backend oder im UI).
- **Daten nicht verwerfen, sondern richtig gewichten.** Schwellen, die gültige Daten ganz ausschließen
  (z. B. „erst ab n Werten je Stunde“), verschieben das Ergebnis zu bequemen Fällen. Gültige Werte gehen
  mit ihrem tatsächlichen Gewicht ein.
- **Regeln entfernen statt ergänzen.** Bei jeder Änderung prüfen, ob eine bestehende Regel überflüssig
  ist, sich mit einer anderen überschneidet oder das Ergebnis verfälscht. Solche Regeln werden ausgebaut,
  nicht durch weitere Regeln ausgeglichen.
- **Belegen statt annehmen.** Wirkung einer Regel vor dem Entscheiden mit echten Daten beziffern
  (`heat_pump_samples` über die Sunflow-API, HA-History per MCP) und das Ergebnis mit vorlegen.

## Entwicklung

- Backend: `backend/`, Python ≥ 3.14 laut README, Abhängigkeiten in `backend/pyproject.toml`
  (Extra `dev`: pytest, pytest-asyncio, ruff). Start und Umgebung: README, Abschnitt „Development“.
- Tests: liegen in `tests/` (pytest, `asyncio_mode = auto`, aus `backend/` gestartet:
  `python -m pytest`). Tests laufen ohne Wartezeiten (`sleep`); Zeit wird injiziert. Neue Tests ohne
  Verzweigungen, parametrisiert mit `pytest.param(..., id=...)`, Typangaben an allen Parametern.
- Code, Kommentare und Logtexte auf Englisch; Nutzer-Doku auf Deutsch (`docs/`) und Englisch (`docs/en/`).
- **Mitarbeitsregeln des Projekts: `CONTRIBUTING.de.md` und `CLAUDE.md`** (gelten zusätzlich, bei
  Widerspruch gehen sie vor). Kurz:
  - Nie eine Version von Hand ändern (`sunflow_app_edge/config.yaml`, `sunflow_app/config.yaml`,
    `backend/pyproject.toml`, `backend/sunflow/__init__.py`, `custom_components/sunflow_ems/manifest.json`)
    und nie in `sunflow_app/CHANGELOG.md` schreiben; das machen die Workflows Edge und Release.
  - Jede Änderung bringt ein Changelog-Fragment `changelog.d/<name>.<art>.md` mit (Englisch, was
    Nutzer bemerken; Art `feature`, `fix`, `breaking`, `docs`; siehe `changelog.d/README.md`). Zum
    selben Thema das vorhandene Fragment ergänzen statt ein neues anzulegen.
  - Commits: englische Sätze im Imperativ, ohne Versionsnummer.
  - Konflikte mit `main` per Merge von `main` lösen, nicht per Rebase.
  - Dateien mit ausdrücklichem Pfad stagen, kein `git add -A`/`-u`, kein `git stash`.
- **Branch `heat_pump` (Fork `wrfz/sunflow`):** `sunflow_app_edge/Dockerfile` klont hier
  `wrfz/sunflow`, Branch `heat_pump`, und holt den Kopf des Branches von GitHub, damit „Neu erstellen“
  der Edge-App in Home Assistant den neuen Stand ohne Versionssprung baut. Diese Dockerfile-Änderung
  gehört nicht in einen Pull Request gegen `main`; vorher auf den Stand von `main` zurücksetzen.

## Regeln

- Commits macht der Nutzer selbst; der Agent committet nur auf ausdrückliche Aufforderung.
- Design-Dokumente: keine Messwerte, Daten oder Uhrzeiten vom Nutzersystem als Beispiele; die frühere
  Integration Adaptive Flow Control nicht erwähnen (wird entfernt).
- Keine Geräte ohne Freigabe steuern; Schreibvorgänge in Wärmepumpen-EEPROM sind budgetiert
  (`EepromGuard`, siehe Spezifikation).
