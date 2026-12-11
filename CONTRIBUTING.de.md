# Mitarbeit an Sunflow

[English](CONTRIBUTING.md) · **Deutsch**

Danke fürs Mithelfen. Sunflow ist ein privates Projekt seines Maintainers (@Zwer2k); diese Regeln
halten `main` lauffähig und die Versionsgeschichte sauber.

## Pull Requests

- `main` wird nur über Pull Requests geändert. Arbeite auf einem eigenen Branch (in diesem
  Repository oder einem Fork), pushe ihn und öffne einen Pull Request gegen `main`. Nie direkt auf
  `main` pushen, nie auf den Branch eines anderen committen, außer auf Bitte.
- Ein Thema je Pull Request. Kleine werden schneller durchgesehen.
- Fülle die Vorlage aus: was sich für Nutzer ändert, wie du getestet hast, was offen bleibt.
- Jeder Pull Request bringt eine Changelog-Datei `changelog.d/<name>.<art>.md` mit (Art `feature`,
  `fix`, `breaking` oder `docs`, auf Englisch, was Nutzer bemerken). Siehe
  [changelog.d/README.md](changelog.d/README.md). Ein Pull Request ohne Changelog-Eintrag bekommt das
  Label `no changelog`.
- Nie eine Version von Hand ändern (`sunflow_app_edge/config.yaml`, `sunflow_app/config.yaml`,
  `backend/pyproject.toml`, `backend/sunflow/__init__.py`, `custom_components/sunflow_ems/manifest.json`)
  und nie in `sunflow_app/CHANGELOG.md` schreiben: Das erledigen die Workflows Edge und Release.
- Commits in einem offenen Pull Request nicht nachträglich ändern, zusammenfassen oder neu aufsetzen:
  Wer durchsieht, folgt der Historie. Konflikte löst ein Merge von `main` in deinen Branch.
- Nie lokale Daten committen: `sunflow log/`, `sunflow export/`, `sunflow-export/`, Tokens, Schlüssel
  oder persönliche Daten (Adressen, Koordinaten, Namen, Seriennummern).

## Prüfungen

Bevor du einen Pull Request öffnest:

- `backend/.venv/bin/pytest tests -q` läuft durch (alle Tests).
- Neues Verhalten hat Tests; Tests ohne Verzweigungen (parametrisiert mit `pytest.param(..., id=...)`)
  und mit Typangaben an allen Parametern.
- Der Workflow **Validate** läuft bei jedem Pull Request: `changelog`, `hacs`, `hassfest` und `image`.
  Alle müssen vor einem Merge grün sein.
- Für den EEBUS-Dienst (`eebus/`): `go vet ./...`, `go test ./...` und `gofmt -l .`; siehe den
  Abschnitt in [CLAUDE.md](CLAUDE.md).

## Mergen und Versionen

| Pull Request | Wer mergt | Wann |
|---|---|---|
| Deine eigene Änderung | der Maintainer | nach Durchsicht, alle Prüfungen grün |
| Eine Änderung des Maintainers oder eines Assistenten in seinem Auftrag | der Maintainer, oder der Assistent, wenn der Maintainer es erlaubt hat | alle Prüfungen grün |
| „Edge X.Y.Z“ (vom Workflow Edge) | nur der Maintainer oder auf seine Bitte | wenn eine Version an Sunflow Edge gehen soll |
| „Sunflow X.Y.Z“ (vom Workflow Release) | nur der Maintainer | wenn eine stabile Version erscheint |

Wie Edge- und stabile Versionen entstehen, steht in der [README](README.md#releasing) und in
[changelog.d/README.md](changelog.d/README.md).

## Code und Texte

- Generisch bauen: Wissen über Geräte und Integrationen gehört in Profile und Schemas, nicht in
  `if integration == …`-Zweige. Alles, was einem Gerät fehlen kann, ist optional.
- Vorzeichen: Speicher + = Laden, Netz + = Bezug. Leistung in W, Energie in Wh, Zeiten in UTC.
- Nie ohne Zustimmung des Besitzers an echte Geräte schreiben; Gerätetests laufen als Probelauf.
- Texte der Oberfläche stehen im Code auf Deutsch, mit englischer Übersetzung in
  `frontend/src/locales/en/` oder `backend/sunflow/locales/en.json`. Die Dokumentation gibt es auf
  Deutsch (`docs/`) und Englisch (`docs/en/`).
- Ins Log der App kommt, was Nutzer brauchen (Fehler, Umgehungen, Zustandswechsel), einmal beim
  Beginn und einmal beim Ende; nie Tokens oder persönliche Daten.
- Code nur aus lizenzverträglichen Projekten übernehmen (MIT, BSD, Apache-2.0, ISC) und deren
  Hinweise erhalten; siehe [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Alle Regeln, nach denen auch KI-Assistenten arbeiten, stehen in [CLAUDE.md](CLAUDE.md).

## Assistenten

Änderungen mit Hilfe eines KI-Assistenten sind willkommen; ein Mensch sieht jede Änderung durch und
steht für sie ein. Ein Assistent öffnet keine Issues, Kommentare oder Pull Requests von sich aus und
schreibt nichts in fremde Issues oder Pull Requests, ohne dass der Maintainer den Text gesehen hat.
