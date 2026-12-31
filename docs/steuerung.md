# Steuerung übernehmen

**Deutsch** · [English](en/control.md)

Nach der Einrichtung plant Sunflow nur. Die Geräte regeln weiter selbst, und Sunflow zeichnet im
Schattenbetrieb auf, was es anders gemacht hätte (Analyse → Schattenbetrieb). Sieht der Plan für
dich stimmig aus, gibst du die Steuerung frei.

## Einschalten

Unter **Einstellungen → Sunflow steuert** (auch mit einem Klick auf den Zustand oben, z. B. „Vorschau“):

1. Jedes steuerbare Gerät hat einen eigenen Schalter: Speicher,
   Wallboxen, Warmwasser, eigene Verbraucher und Wechselrichter, die abregeln können. Eine Wärmepumpe
   steht ebenfalls in der Liste; Sunflow regelt sie im Modus „Lernen + Regeln“, den du auf ihrer Seite
   wählst ([mehr](einstellungen.md#wärmepumpe)).
2. Die Geräte einschalten, die Sunflow steuern soll.
3. Den Hauptschalter einschalten und bestätigen.

Sunflow schreibt erst, wenn Hauptschalter **und** Geräteschalter an sind. Ein Speicher braucht
dazu einen bestandenen [Gerätetest](installation.md#3-gerätetest). Unter jedem Gerät steht, was
Sunflow gerade damit tut und warum, dazu Fehler und Warnungen; beim Speicher auch das aktuelle
Netz-Ziel. Dieselbe Zeile („Jetzt: …“) steht in der [Steuerung](bedienung.md#steuerung) am Gerät selbst.

Den Hauptschalter gibt es auch in Home Assistant (Entität „Sunflow steuert“), ebenso einen
Schalter je Gerät. Siehe [Sunflow-Integration](integration.md).

## Was Sunflow tut

Sunflow setzt den Plan jede Minute um. Was du änderst, wirkt gleich: Sobald der neue Plan da ist
(einige Sekunden), folgen die Geräte, ebenso wenn ein Auto angesteckt oder die Steuerung ein- oder
ausgeschaltet wird.

- **Speicher**: Sunflow setzt die geplante Aktion um, etwa Eigenverbrauch, Halten,
  Laden aus dem Netz oder begrenztes Laden bzw. Entladen. Beim Sofar geschieht das
  leistungsgenau über das Fenster des Passivmodus. Geplant wird nur, was das Gerät kann (siehe
  [Unterstützte Geräte](geraete.md)).
  Eine geplante Teilentladung ist Energie für die Viertelstunde: Jede Minute verteilt Sunflow,
  was davon noch übrig ist, gleichmäßig auf den Rest der Viertelstunde. So bleibt der Netzbezug
  ruhig; brauchte das Haus bisher weniger, darf der Speicher danach etwas mehr. Das gilt nur für Geräte,
  deren Entladegrenze im RAM liegt (Sofar-Passivmodus); Geräte, die sie im Flash speichern,
  behalten die feste Grenze des Plans.
- **Wallbox**: In den geplanten Viertelstunden wird geladen, sonst gesperrt. Beim PV-Überschuss
  folgt der Ladestrom der Sonne. Wallboxen, die es können (z. B. go-e), schaltet Sunflow bei Bedarf
  zwischen 1 und 3 Phasen um.
- **Mehr oder weniger Sonne als geplant**: Sunflow richtet sich nach dem, was der Zähler jetzt
  zeigt. Mehr Sonne bekommt der oberste Verbraucher der Prioritäten bis zu seiner größten Leistung,
  dann der nächste. Weniger Sonne fehlt zuerst in der Einspeisung, dann bei den Verbrauchern unter
  dem Hausspeicher, beim untersten zuerst. Verbraucher über dem Speicher behalten ihre Leistung, solange
  die Sonne für sie reicht; der Speicher lädt dann weniger. Was der Plan aus dem Netz oder dem Speicher
  vorsieht (z. B. günstige Nachtstunden), bleibt unabhängig von der Sonne.
- **Wolken**: Reicht die Sonne nicht für die kleinste Leistung, läuft der Verbraucher noch drei
  Minuten damit weiter, bevor Sunflow ihn anhält. Danach startet er wieder, wenn die Sonne zwei Minuten reicht.
- **Überschuss, den der Plan nicht erwartet hat**: Liegt die PV-Prognose daneben und geht Strom ins
  Netz, laden Wallbox und Verbraucher mit Strom oder Leistungsstufen trotzdem, sobald der
  Überschuss zwei Minuten anhält und sie noch Energie brauchen. Die Reihenfolge der Prioritäten und
  ihre Bedingungen gelten auch hier. Hat ein Verbraucher eine Speicher-Bedingung (z. B. Auto ab
  50 % Hausspeicher) und ist sie erfüllt, oder steht er über dem Speicher, zählt auch die
  Ladeleistung des Speichers als Überschuss: Dann lädt das Auto vor dem Speicher.
- **Warmwasser und eigene Verbraucher**: ein- und ausschalten oder Leistungsstufe bzw. Strom
  setzen, wie geplant.
- **PV abregeln**: nur bei freigegebenen Anlagen und nur, wenn Einspeisen kostet (negative
  Vergütung oder über der netzdienlichen Grenze). Eine Grenze, die der Wechselrichter schon hatte
  (z. B. 70 % vom Netzbetreiber), überschreitet Sunflow nie und stellt sie danach wieder ein; solange
  sie nicht lesbar ist, wartet das Abregeln. Lädt nach Plan auch ein Speicher an einem anderen
  Wechselrichter, bleibt für ihn genug PV übrig. Nimmt er sie nicht, wird sie nach fünf Minuten
  abgeregelt und ihm nach einer Stunde wieder angeboten. Solange abgeregelt wird, steht das oben auf der
  Seite „Steuerung“.

Werte, die das Gerät dauerhaft im Flash speichert (z. B. Betriebsmodus), schreibt Sunflow nur,
wenn sie sich ändern, und höchstens so oft am Tag, wie das Profil erlaubt.

## Rückgabe und Absicherung

- **Abschalten**: Wird ein Gerät oder der Hauptschalter ausgeschaltet, bekommt das Gerät gleich seinen
  vorherigen Zustand zurück: Speicher auf Eigenverbrauch und in seinen vorherigen Modus, Wallbox mit
  ihrem vorherigen Strom und Phasenmodus, evcc in seinen vorherigen Modus, eine PV-Begrenzung wird
  aufgehoben. Eigene Verbraucher ohne eigene Regelung (Heizstab, Steckdose) gehen aus. Antwortet ein
  Gerät gerade nicht, steht bei ihm „Noch nicht zurückgegeben“ mit dem, was es noch tut; Sunflow versucht
  es jede Minute wieder. Das gilt auch für ein Gerät, das du entfernst oder abschaltest: Die Einstellungen
  sagen dann, dass es noch offen ist. Eine Wärmepumpe behält, was zuletzt geschrieben wurde; hatte Sunflow sie
  ausgeschaltet, gibt es sie wieder frei.
- **Kein aktueller Plan**: Ist der Plan älter als 30 Minuten oder wird die App beendet, stellt
  Sunflow Speicher auf Eigenverbrauch, überlässt Wallboxen ihrer eigenen Logik und schaltet eigene
  Verbraucher aus. Von Hand wieder eingeschaltet, bleiben sie an.
- **Ladestand des Speichers nicht lesbar**: Verbraucher folgen bis zu sechs Stunden lang dem letzten Plan, der
  Speicher arbeitet im Eigenverbrauch. Kommt oder geht dabei ein Auto, regelt die Wallbox selbst.
- **Ohne steuerbaren Speicher** gibt es keinen Plan: Wallboxen laden nach ihrer eigenen Logik, eigene
  Verbraucher lässt Sunflow, wie sie sind. „Pause“ gilt immer, auch ohne Plan.
- **Netzzähler meldet nichts Neues**: Manche Zähler liefern nur alle paar Minuten einen Wert. So lange ändert
  Sunflow Ladeleistung und PV-Grenze nicht weiter nach oben oder unten. Zeigt der Zähler zehn Minuten lang
  genau denselben Wert, gilt er als ausgefallen, und Sunflow richtet sich nur nach dem Plan.
- **Watchdog**: Antwortet die App zehn Minuten lang nicht, gibt die Sunflow-Integration in Home
  Assistant die Geräte selbst zurück und meldet das unter „Reparaturen“ ([mehr](integration.md#watchdog)).
- **Home Assistant nicht erreichbar**: Geräte, die Sunflow direkt anspricht (Modbus, HTTP), bekommen nach
  30 Minuten ihre eigene Regelung zurück.
- **Befehl kommt nicht an**: Zeigt Home Assistant ein Gerät als nicht verfügbar, sagt Sunflow das am
  Gerät und versucht es jede Minute wieder. Wallboxen, die manche Schalter nur mit angestecktem Auto
  anbieten, melden ohne Auto keinen Fehler. Zieht ein angehaltenes Gerät nach fünf Minuten noch Strom,
  hält Sunflow es noch einmal an und warnt.
- **Andere Steuerungen**: Steuert evcc gerade selbst den Hausspeicher (jeder Speichermodus außer
  „Normal“), pausiert Sunflow, auch beim Beenden der App: evcc behält ihn. Wird eine
  Wallbox auch an anderer Stelle gesteuert (Automation, Zeitplan), schalte das dort aus; fremde
  Änderungen stehen im Protokoll.
- **Neustart des Wechselrichters**: Beim Sofar liegen die Steuerwerte nur im RAM. Nach einem
  Neustart ruht der Speicher, bis Sunflow die Werte in der nächsten Minute wieder schreibt.

## Protokoll

**Steuerung → Protokoll** zeigt jeden Befehl, den Sunflow an gesteuerte Geräte schickt: Zeit,
Aktion, Leistung, Grund, die geschriebenen Werte und Fehler, die Home Assistant meldet (z. B. eine
Modbus-Exception). Ein Fehler, der jede Minute wiederkommt, steht nur einmal da. Dazu jeder Schreibvorgang
an die Wärmepumpe (Aktion „Wärmepumpe“, mit Wert und Grund); auch nach ihr lässt sich filtern.

Ändert jemand anderes einen Stellwert an einem gesteuerten Gerät, z. B. in der App des
Herstellers, in einer Automation, einer anderen App (z. B. Node-RED) oder in Home Assistant, steht das
ebenfalls im Protokoll, mit dem, was Home Assistant über den Auslöser weiß. Das Protokoll reicht 14 Tage zurück und ist im
Datenexport enthalten.

## Geänderte Einstellungen

**Steuerung → Geänderte Einstellungen** zeigt jede Änderung an den Einstellungen und jeden Eingriff
in der Steuerung mit Zeit, altem und neuem Wert, zum Beispiel eine andere Strategie oder Ladegrenze.
Damit lässt sich später klären, warum Sunflow an einem Tag anders gearbeitet hat. Dabei steht, ob
die Änderung aus einer Aktion in Home Assistant, von einem KI-Assistenten oder von Sunflow selbst
kam (gelernte Werte, abgelaufene Eingriffe); ohne Zusatz kam sie aus der Oberfläche.

Die Liste beginnt mit der Version, die sie einführt, und reicht 90 Tage zurück. Von großen Werten wie der
Grundstücks-Szene steht nur da, dass sie sich geändert haben. Sie ist im Datenexport enthalten.

## Vorübergehende Eingriffe

Strategie, Betriebsart und Ziel der Verbraucher lassen sich in der [Steuerung](bedienung.md#steuerung)
für eine Weile ändern, ohne die Einstellungen anzufassen. Aus Home Assistant geht das mit den
Aktionen `sunflow_ems.set_strategy` und `sunflow_ems.set_consumer`.

Jeden Speicher kannst du dort für die gewählte Dauer **halten** (er gibt nichts ab, PV darf ihn
weiter laden) oder **selbst regeln** lassen (Sunflow schickt nur „Automatik“, der Speicher arbeitet
im eigenen Eigenverbrauch). „Nach Plan“ hebt das wieder auf.
Speicher, die sich nicht halten lassen (GoodWe, Growatt), bieten „Halten“ nicht an.
