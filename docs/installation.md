# Installation und Einrichtung

**Deutsch** · [English](en/installation.md)

## Voraussetzungen

- Home Assistant OS oder Supervised (für Apps, früher „Add-ons“), ab Version 2026.10.
- Die Integrationen deiner Geräte sind in Home Assistant eingerichtet, z. B. `solax_modbus` für
  den Wechselrichter, `goecharger_mqtt` für die Wallbox, Solcast oder Forecast.Solar für die
  PV-Prognose und eine Integration für den Strompreis. Welche Sunflow kennt, steht unter
  [Unterstützte Geräte](geraete.md) und [Strompreise](strompreise.md).
- Einige Geräte ohne Integration (z. B. Victron GX) bindet Sunflow direkt per Modbus TCP an.

Home Assistant ist nicht zwingend: Als eigener Prozess gestartet, ohne `SUNFLOW_HA_TOKEN` (siehe
[README](../README.md#development)), arbeitet Sunflow nur mit Geräten, die du direkt anbindest. Meldungen
über eine fehlende Verbindung entfallen dann. Verläufe und Lernen aus der Datenbank von Home Assistant
gibt es so nicht; der Standort kommt aus dem Grundstück, die Zeitzone vom Rechner.

## App installieren

1. In Home Assistant **Einstellungen → Apps → App-Store → ⋮ → Repositories** öffnen und
   `https://github.com/Zwer2k/sunflow` hinzufügen.
2. **Sunflow** installieren.
3. Die App starten und „In Seitenleiste anzeigen“ einschalten. Sunflow öffnet sich im Panel.

Updates erscheinen wie bei jeder App, sobald eine neue Version veröffentlicht ist.

### Integration installieren (optional)

Die Sunflow-Integration bringt die gelernte PV-Prognose ins Energie-Dashboard und Sensoren für
eigene Automationen. In HACS nach **Sunflow** suchen, installieren und Home Assistant neu
starten. Danach bietet Home Assistant sie unter **Einstellungen → Geräte & Dienste** als gefunden
an, und auch über „Integration hinzufügen“ verbindet sie sich ohne Eingabe mit der laufenden App.
Läuft keine App, weist sie darauf hin. Details: [Sunflow-Integration](integration.md).

### Sunflow oder Sunflow Edge

Im Repository gibt es zwei Apps:

- **Sunflow**: die veröffentlichten Versionen. Für den normalen Betrieb.
- **Sunflow Edge**: der aktuelle Entwicklungsstand, mit jeder Änderung ein Update. Zum Testen
  neuer Funktionen; der Supervisor baut sie auf dem Gerät, das dauert einige Minuten.

Starte nur eine der beiden. Laufen beide, steuert keine von ihnen, bis eine gestoppt ist.

Zum Wechseln in der bisherigen App unter **Analyse → Schattenbetrieb** „Daten exportieren“,
die andere App installieren und starten, die bisherige stoppen und in der neuen „Export importieren“
mit **Mit Konfiguration** wählen. Die Steuerung bleibt danach aus, bis du sie unter
[Steuerung](steuerung.md) wieder einschaltest. Den Schlüssel des MCP-Servers erzeugst du in
der neuen App neu.

## Einrichtung Schritt für Schritt

Beim ersten Start führt Sunflow in fünf Schritten durch das Nötige: **Integrationen**, **Geräte**,
**Gerätetest**, **Tarif & Prognose** und **Übersicht**. Oben zeigt ein Balken, wie weit du bist; mit
**Weiter** geht es zum nächsten Schritt. Die übrigen Bereiche (Bilanzprüfung, Optimierer, Fahrzeuge,
Laden, Wärmepumpe, Verbraucher, Planung, Anzeige) gehören nicht zur ersten Einrichtung: Die Übersicht
verlinkt sie, und nach dem Abschluss erreichst du jeden Bereich direkt über die Seitenleiste der
Einstellungen. Die Abschnitte unten folgen der Reihenfolge dieser Seitenleiste.

Nur „kein Gerät“ blockiert die Einrichtung. Fehlen Strompreis, PV-Prognose oder
Einspeisevergütung, warnt Sunflow und rechnet mit Ersatzwerten (fester Preis, nur
Eigenverbrauch).

### 1. Integrationen

![Integrationen](images/settings-integrations.png)

Sunflow listet die Integrationen in deinem Home Assistant, die es kennt, mit den gefundenen
Geräten; nicht verwendete blendet „Nicht verwendete anzeigen“ ein. Hake an, was Sunflow nutzen
soll. Als verwendet gilt eine Integration, sobald ein Gerät oder ihre Optimierer übernommen sind.
Abwählen entfernt nach einer Rückfrage alles, was aus ihr übernommen ist, samt Einstellungen; in
Home Assistant ändert sich nichts. Das Etikett sagt, was möglich ist:

- **Unterstützt · steuerbar**: Sunflow kann messen und steuern.
- **Unterstützt · nur lesen**: Sunflow misst und plant. Steuern ist für diese Geräte nicht
  vorgesehen oder noch nicht geprüft.
- **Unterstützt · Optimierer**: liefert nur Modul-Optimierer.

Außerdem findest du hier:

- **Gerät direkt anbinden …** für Geräte ohne Home-Assistant-Integration (Modbus TCP).
- **Sunflow-Integration in Home Assistant**: welche PV-Prognosen ins Energie-Dashboard gehen,
  dazu Adresse und Schlüssel zum Einrichten von Hand. Siehe [Sunflow-Integration](integration.md).
- **MCP-Server für KI-Assistenten**: siehe [MCP-Server](mcp.md).

### 2. Geräte

![Geräte](images/settings-devices.png)

Bei der ersten Einrichtung geht es Gerät für Gerät: Zuerst wählst du aus, welche der gefundenen
Geräte Sunflow kennen soll („Auswahl“), dann prüfst du jedes auf einer eigenen Seite („Gerät 2 von 4“)
und übernimmst es mit **Übernehmen und weiter**; **Überspringen** lässt es weg. Zum Schluss legst du
unter **Fehlt etwas?** bei Bedarf Zähler und Verbraucher von Hand an. Hörst du mittendrin auf, geht es
beim nächsten offenen Gerät weiter. Später stehen unter **Geräte** eine **Übersicht** mit einer Zeile je
Gerät, je Gerät eine eigene Seite und **Neu gefunden** für Geräte, die noch nicht übernommen sind; ab
zwölf Geräten gruppiert das Untermenü sie nach Kategorie.

Für jedes Gerät der gewählten Integrationen schlägt Sunflow ein Profil vor und zeigt die Live-Werte.
Prüfe, ob sie zu dem passen, was deine Anlage gerade tut, etwa ob Laden positiv und Entladen
negativ erscheint. Dann:

- **Übernehmen** nimmt das Gerät in Sunflow auf. Die Kategorie (Wechselrichter, Speicher,
  Zähler, Wallbox, Wärme, Verbraucher) wird dabei festgehalten.
<details><summary>Beispiel: Wechselrichter mit Speicher (Sofar)</summary>

![Sofar mit Live-Werten, Bilanz und Kenndaten](images/device-sofar.png)

</details>

- **Kenndaten** ergänzen, was Sunflow nicht messen kann: nutzbare Kapazität (ohne eigenen Wert misst
  Sunflow sie nach einigen Monaten selbst, wenn der Speicher Lade- und Entladezähler hat), Mindest-Ladestand,
  höchste Lade- und Entladeleistung, Wirkungsgrad, Eigenverbrauch des Speichers (BMS und Wandler
  im Leerlauf; ohne eigenen Wert lernt Sunflow ihn einmal am Tag aus den Energiezählern), bei der Wallbox Phasen und Ströme, beim
  Warmwasser Volumen und Tagesbedarf. Felder mit „eigener Wert“ überschreiben den Vorschlag des
  Profils; „zurücksetzen“ nimmt wieder den Vorschlag.
- **Entitäten zuordnen** (Expertenmodus) ändert Entität, Einheit, Faktor oder Vorzeichen einer Rolle.

<details><summary>Beispiel: Wallbox (go-e) mit Zuordnung der Entitäten und Phasenumschaltung</summary>

![go-e mit Rollen, Entitäten und Kenndaten](images/device-wallbox-entities.png)

</details>

- **aktiv** schaltet ein Gerät aus, ohne seine Einstellungen zu verlieren, z. B. um zwischen
  dem evcc-Ladepunkt und der go-e direkt zu wechseln.
- **Entfernen** (unter den Kenndaten, bei deaktivierten Geräten unten im Rahmen) nimmt ein Gerät
  mit allen Einstellungen aus Sunflow heraus. War es das letzte der Integration, gilt diese danach
  als nicht verwendet. Übernommene Geräte, die Home Assistant nicht mehr meldet (gelöscht, Integration
  nicht mehr unterstützt oder Profil passt nicht mehr), stehen ganz unten unter „Weitere übernommene
  Geräte“ und lassen sich dort entfernen.
- **Eigene Verbraucher**: Geräte, die Sunflow nicht selbst erkennt (Schalter, Leistungsstufen
  oder Ziel-Stromstärke), legst du unten auf der Seite an.
- **Optimierer**: Hat eine gewählte Integration Modul-Optimierer, steht unter „Wechselrichter“
  eine Karte mit „von Sunflow nutzen“. Siehe [Optimierer](optimierer.md).

### 3. Gerätetest

Für jedes steuerbare Gerät mit Speicher prüft ein kurzer Test, ob die Befehle ankommen und die
Vorzeichen stimmen:

1. 20 s den Ausgangszustand messen (nur lesen).
2. Falls nötig in den Steuermodus des Wechselrichters schalten (einmaliger Flash-Schreibzugriff).
3. 60 s Laden oder Entladen begrenzen oder sperren, oder mit 500 W laden bzw. entladen – je nachdem, was
   der Speicher gerade tut und was er kann (ohne einstellbare Leistung mit voller Leistung).
4. Prüfen, ob der Speicher in die erwartete Richtung folgt.
5. Zurück auf Eigenverbrauch und in den vorherigen Modus, 30 s beobachten.

Bei Abbruch oder Fehler setzt Sunflow sofort zurück. Pausiere vorher Automationen anderer
Systeme, die dieselben Werte schreiben. Manche Speicher lassen sich nur prüfen, während sie laden oder
entladen; der Test sagt es dann. Erst mit bestandenem Test lässt sich die
[Steuerung](steuerung.md) für das Gerät einschalten. Reine PV-Wechselrichter brauchen keinen Test.

### 4. Bilanzprüfung

![Bilanzprüfung](images/settings-site.png)

Hier legst du fest, wie die Geräte zusammenhängen. Ein Beispiel: Ein zweiter Wechselrichter wird
vom ersten als „PV extern“ mitgemessen, dann zählt Sunflow seine Leistung nicht doppelt. Unter
**Messquellen** wählst du, welches Gerät Netz und Hausverbrauch liefert. „Automatisch“ nimmt
einen eigenen Zähler am Stromzähler (z. B. Tibber Pulse) vor dem Wechselrichter. Die Liste zeigt
zu jeder Quelle den aktuellen Wert.

Für den **Hausverbrauch** hast du drei Möglichkeiten:

- **Ein Gerät:** Der Wechselrichter oder ein Zähler liefert den Wert. Bei einem Wechselrichter hakst du
  an, welche weiteren Wechselrichter und Speicher Sunflow dazuzählt, weil er sie nicht mitmisst. Was er
  über „PV extern“ schon misst, zieht Sunflow ab; der Wert stimmt also auch, wenn diese Messung ausfällt.
  Nur die Energiebilanz rechnet mit den Zählern des Wechselrichters, dort fehlt die Energie des Ausfalls.
- **Aus PV, Netz und Speicher berechnet:** Sunflow nimmt PV plus Netzbezug minus Ladeleistung, mit
  allen Wechselrichtern. Die Wandlungsverluste stecken dann im Hausverbrauch.
- **Eigener Sensor:** mit „Verbrauchszähler von Hand“ ein eigener Zähler oder ein Template-Sensor; er
  hat bei „Automatisch“ Vorrang.

„Automatisch“ rechnet auch dann selbst, wenn der Wechselrichter einen anderen nicht mitmisst („wird
zusätzlich gemessen von“ steht auf „niemandem“): Sein Hausverbrauch wäre um dessen Leistung zu
niedrig. Die Wahl gilt für Live, Verlauf, Aufzeichnung, Energiebilanz und Lastprognose.

Die Gegenprobe vergleicht die Messwerte miteinander und meldet, ob die Bilanz aufgeht.

### 5. Optimierer, Fahrzeuge, Laden, Verbraucher

Diese Bereiche brauchst du nur, wenn du die Geräte hast. Sie sind unter
[Einstellungen](einstellungen.md) beschrieben.

### 6. Tarif & Prognose

![Tarif und Prognose](images/settings-sources.png)

- **Bezugspreis:** der Sensor deines Tarifs. Sunflow liest den Preisverlauf, wo die
  Integration ihn anbietet. Bei reinen Börsenpreisen kommen Aufschlag und Mehrwertsteuer dazu.
  Siehe [Strompreise](strompreise.md).
- **PV-Prognose:** Ordne jede Prognosefläche (Solcast, Forecast.Solar) dem Wechselrichter zu,
  an dem ihre Module hängen. Gibt es eine Dachfläche bei mehreren Anbietern, nutze sie nur
  einmal, sonst zählt sie doppelt. Mit „Gemessen von“ lernt Sunflow eine Fläche einzeln
  (z. B. Verschattung am Vormittag).
- **Einspeisevergütung:** je Wechselrichter fest (EEG) oder dynamisch (Direktvermarktung).

### 7. Planung und Anzeige

Strategie des Hausspeichers, Ladegrenze, Notstrom-Reserve, Verschleißkosten und mehr: siehe
[Einstellungen → Planung](einstellungen.md#planung) und [So plant Sunflow](planung.md).

### 8. Übersicht

![Übersicht](images/settings-summary.png)

Die Übersicht fasst alle Geräte, den Tarif und die Prognose zusammen und zeigt, ob noch etwas
fehlt. Mit **Einrichtung abschließen** ist sie fertig. Sunflow plant ab jetzt im Hintergrund,
steuert aber noch nichts. Das schaltest du unter [Steuerung](steuerung.md) ein, wenn der Plan
für dich stimmig aussieht.

## Daten umziehen

Unter **Analyse → Schattenbetrieb** lädt „Daten exportieren“ eine ZIP-Datei mit Aufzeichnung,
Konfiguration, Steuerungsprotokoll und aktuellem Plan herunter. „Export importieren“ führt die
Aufzeichnung in eine andere Installation zusammen; **Mit Konfiguration** übernimmt auch die
Einstellungen, **Nur Aufzeichnung** lässt sie, wie sie sind.
Zur Aufzeichnung gehören die Zeitabschnitte mit Plan und Messung, die Erwartungen des Plans und der
PV-Verschmutzung sowie aus evcc importierte Ladevorgänge; Einträge mit demselben Zeitpunkt werden durch
die aus dem Export ersetzt. PV- und Lastprognose, Speicher und Wärmepumpe lernt Sunflow daraus gleich
nach dem Import neu. **Mit Konfiguration** kommt auch mit, was nicht in der Aufzeichnung steht:
Ladeverluste und Ladestand der Autos, die Energie je Ladung von Akkus an schaltbaren Steckdosen und die
Zähler der PV-Strings. Abfahrtszeiten, Warmwasser und Verbraucher lernt Sunflow aus dem Verlauf von Home
Assistant; er ist nicht im Export. Schlägt der Import fehl, bleibt die Aufzeichnung, wie sie war.
Schlüssel (Integration, MCP) sind nicht im Export. Für die Anbindung einer Wärmepumpe enthält der Export eine
Diagnose der Geräte, die nach Wärmepumpe aussehen: ihre Entities mit Zuständen und Einstellbereichen und
deren Verlauf der letzten 7 Tage – keine anderen Geräte von Home Assistant.

Ändert ein Update den Aufbau der Aufzeichnung, legt Sunflow vorher eine Kopie `shadow.v<n>.db` im
Datenordner der App an (wie `config.v<n>.json` für die Konfiguration). Mit ihr lässt sich zu der
älteren Version zurückkehren. Sunflow behält nur die Kopie des letzten Updates. Lässt sich keine Kopie
anlegen (z. B. Speicher voll), stellt Sunflow trotzdem um und meldet es in der Einrichtungs-Zusammenfassung.
