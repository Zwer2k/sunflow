# Sunflow – Roadmap

Sammlung sinnvoller Erweiterungen, grob nach Nutzen geordnet. Noch nichts davon ist zugesagt.

## Leitlinien

- **Erst vergleichen, dann planen.** Ein neues Modell läuft zuerst im Schattenbetrieb neben dem
  bisherigen. Unter Analyse zeigt Sunflow, welches näher an der Messung lag. Planen wird erst damit,
  wenn es nachweislich besser ist.
- **Nichts ist Pflicht.** Zusätzliche Quellen wie Präsenz, Kalender oder Feiertage verbessern die
  Prognose. Ohne sie arbeitet Sunflow wie bisher.
- **Einfach vor komplex.** Erst physikalisch sinnvolle Merkmale und robuste Statistik. Aufwändige
  Modelle (Gradient Boosting, neuronale Netze) erst, wenn Monate an Daten vorliegen und der
  Vergleich zeigt, dass sie sich lohnen.
- **Kleine Hardware.** Training und Planung müssen auf einem Raspberry Pi laufen.

## Stand heute

| Bereich | Heute |
|---|---|
| PV-Prognose | Korrekturfaktor je Dachfläche, Stunde und Bewölkung (3 Klassen), neuere Tage zählen mehr (Halbwertszeit 30 Tage); Korrektur nach Sonnenstand (Test, abschaltbar); Verschmutzung einer Fläche (Schnee, Laub) im Vergleich mit den anderen |
| Hausverbrauch | Regression aus Uhrzeit, Wochentag und Temperatur, ab 14 Tagen Daten |
| Auto | Verbrauch je Stunde (Werktag und Wochenende), Ankunft und Abfahrt aus Steckzeiten oder Anwesenheit; Ladestand zwischen den Meldungen aus der Wallbox-Energie, Ladewirkungsgrad gelernt |
| Warmwasser | Verbrauch je Stunde (Werktag und Wochenende) |
| Speicher | Wirkungsgrad und Eigenverbrauch aus den Energiezählern |
| Planung | Gemischt-ganzzahlige Optimierung über bis zu 96 h; optimal für die gegebene Prognose. Der Ladestand des Plans von 6 h vorher wird zum Vergleich aufgezeichnet |

## 1. PV über das Jahr lernen

1. **Verschattung nach Sonnenstand statt nach Uhrzeit** (höchste Priorität). Je Dachfläche ein
   Korrekturfeld über Sonnenhöhe und -richtung, berechnet aus dem Standort von Home Assistant, mit
   Glättung zwischen benachbarten Feldern. Was im Herbst bei 20° Sonnenhöhe gelernt wurde, gilt im
   Frühjahr wieder; die Uhrzeit-Faktoren müssen nicht jedes Jahr neu lernen. Daten: Prognose je
   Fläche und Messung je String liegen in der Aufzeichnung seit dem 24.10.2026 vor, also auch
   rückwirkend nutzbar. Fehlt ein Feld noch, gilt der heutige Faktor.
   *Umgesetzt (0.75.29) als „Nach Sonnenstand korrigieren (Test)“: plant für Flächen mit mindestens
   60 Tagen, wenn der Backtest besser ist.*
2. **Wetter mit mehr Merkmalen**: Modultemperatur (Leistung steigt bei Kälte), Diffus- und
   Direktanteil, wo die Quelle sie liefert. Bewölkung als Zahl statt drei Klassen.
3. **Schnee auf den Modulen erkennen**: Nach Schneefall bei Frost liefert die Anlage trotz Sonne
   fast nichts. Sunflow erkennt das an Messung, Temperatur und Niederschlag und senkt die Prognose,
   bis die Module wieder liefern. Sonst plant es tagelang mit PV, die nicht kommt.
   *Teilweise umgesetzt (0.78.28): Bricht eine Fläche gegenüber den anderen ein, plant Sunflow sie
   mit dem geringeren Anteil. Liegt Schnee auf allen Flächen, fehlt noch der Vergleich, dafür
   braucht es Temperatur und Niederschlag.*
4. **Unsicherheit lernen**: Statt nur Solcast p10 die eigene Fehlerverteilung je Wetterlage, Fläche
   und Vorlauf lernen. Die Planung kann damit gezielt vorsichtig sein, wenn die Prognose bei dieser
   Wetterlage oft danebenliegt.
   *Erster Schritt umgesetzt (0.80.56): Abweichung ganzer Tage vom Plan des Vorabends, für Puffer und
   Platz für mehr Sonne. Offen: je Wetterlage.*
5. **Langzeitverlauf je String**: Leistung über Monate bei klarem Himmel vergleichen und
   Verschmutzung oder Alterung erkennen, z. B. die Empfehlung „String 2 liefert 8 % weniger als im
   Vorjahr – Module reinigen?“.
   *Teilweise umgesetzt (0.78.28): Laub, das sich nach einem Säubern sammelt, erkennt Sunflow im
   Vergleich mit den anderen Flächen. Alterung über Jahre und die Empfehlung fehlen noch.*
7. **Laub und Schnee nach Jahreszeit erwarten**: Aus den Episoden der Historie je Fläche und
   Kalenderwoche lernen, wie wahrscheinlich Verschmutzung ist und wie schnell Laub nach dem Räumen
   zurückkommt, und das für die kommenden Tage einplanen, statt erst nach drei schlechten Tagen zu
   reagieren. Erst im Schattenbetrieb. *Schritt 1 umgesetzt (0.78.59): Unter Analyse listet
   „Verschmutzung in der Historie“ die Episoden der ganzen Historie mit Tiefe und Frost.
   Schritte 2–4 umgesetzt (0.78.60) im Schattenbetrieb: Erwartung je Monat und Wiederkehr nach dem
   Räumen, täglicher Vergleich mit dem aktuellen Stand, Hinweis auf Schnee auf allen Flächen aus
   Frost, Helligkeit und Ertrag. 0.78.63: Hinweis auf Schneefall aus der Wetterprognose. Offen: in die Planung übernehmen, sobald
   der Vergleich es trägt.*
6. **Konfiguration prüfen** *(erster Schritt umgesetzt, 0.78.63: Ausrichtung und Neigung aus Solcast
   werden angezeigt, und Sunflow fragt nach, wenn die Fläche deutlich früher oder später im Sonnenlauf
   liefert als prognostiziert)*: Passt die gemessene Kurve einer Fläche zu Ausrichtung und Neigung in
   Solcast/Forecast.Solar? Ein Hinweis, wenn etwa eine Ost-Fläche als Süd eingetragen ist.

## 2. Verbrauch mit Kontext

1. **Anwesenheit**: Zahl der Personen zu Hause (`person`, `device_tracker`), optional Präsenzmelder.
   *Umgesetzt für `person`: die Zahl wird aufgezeichnet, genutzt wird sie, um ein leeres Haus zu
   erkennen (Punkt 4).* Offen: ein Verbrauch je Zahl der Personen, wenn genug aufgezeichnet ist.
2. **Kalender**: Arbeit, Homeoffice, Urlaub aus einer Kalender-Entität; Ereignisse in der Zukunft
   gehen direkt in die Prognose ein (z. B. „Urlaub ab Freitag“). *Umgesetzt, auch rückwirkend gelernt.*
3. **Feiertage und Ferien**: Integration *Workday*, Schulferien als Kalender. *Umgesetzt.*
4. **Urlaub automatisch erkennen**: Ist tagelang niemand zu Hause, plant Sunflow mit dem
   Grundverbrauch statt mit dem gewohnten Alltag. *Umgesetzt.*
5. **Die nächsten Stunden genauer**: Der Verbrauch der letzten Stunden als Eingang
   (Kurzfristprognose); bringt viel für die nächsten 1–3 Stunden, wenig für den Tag danach.
   *Umgesetzt (gelernt, wie lange eine Abweichung anhält; nur wenn es an der Aufzeichnung besser trifft).*
6. **Wärmepumpe**: Verbrauch aus Außentemperatur und Heizgradtagen, später ein einfaches
   Wärmemodell des Hauses, damit Sunflow die Wärmepumpe in günstige oder sonnige Stunden schieben
   kann.
   *Umgesetzt: Vorlaufregelung mit gelernter Heizkurve und Hausmodell (0.82.19); das Vorheizen wird
   nur angezeigt.* Offen, auf Basis der neuen Regelung: SG-Ready und PV-Überschuss (mit 0.82.19
   entfallen, kommen wieder), weitere Hersteller, Vorheizen ausführen.
7. **Verbraucher, die nur gemessen werden**: Herd, Waschmaschine, Trockner, Spülmaschine mit
   eigenem Leistungssensor als Typ „Nur messen“. Sunflow lernt je Gerät, wann und wie viel es
   läuft, und den Grundverbrauch ohne diese Geräte; die Geräte gehen als eigene Erwartung in die
   Prognose ein. Später Hinweise wie „Waschmaschine jetzt starten – die nächsten 2 h Überschuss“,
   mit Fernstart (z. B. Home Connect) als verschiebbare Last.
   *Umgesetzt: Die Geräte gehen einzeln in die Verbrauchsprognose ein, wenn sie damit an den letzten
   Tagen besser trifft; je Gerät einschaltbar die günstigste Startzeit eines typischen Laufs, auch in
   Home Assistant; Fernstart je angefordertem Lauf; Restlauf eines gerade laufenden Geräts.*

## 3. Auto und Warmwasser

1. **Wahrscheinlichkeiten statt Einzelwerte**: „Fährt mit 70 % vor 8 Uhr weg“. Die Planung lädt
   dann so, dass es mit hoher Wahrscheinlichkeit reicht, ohne immer vom frühesten Fall auszugehen.
   *Umgesetzt: Geplant wird mit der Zeit, vor der das Auto höchstens an einem von fünf Tagen wegfährt.*
   Offen: ob es an diesem Tag überhaupt fährt.
2. **Fahrten aus dem Kalender**: Ein Termin mit Ort ergibt Abfahrt und nötigen Ladestand.
   *Umgesetzt mit Strecke oder Ladestand im Termin oder einer Zone aus Home Assistant als Ort.*
   Offen: beliebige Adressen (braucht einen Kartendienst, nur mit Einwilligung).
3. **Ladekurve lernen**: Wie stark das Auto kurz vor voll die Leistung drosselt, und der
   Wirkungsgrad je Strom und Phasenzahl.
   *Umgesetzt: die Drosselung je 5 % ab 70 % Ladestand, und der Verlust als Anteil plus fester
   Verbrauch, was die Abhängigkeit von Strom und Phasen abbildet.*
4. **Ladestand ohne Sensor schätzen**: Aus geladener Energie und gelerntem Verbrauch, für Autos
   ohne Integration.
   *Umgesetzt an Wallboxen, die Sunflow steuert.*
5. **Legionellenschutz**: Die wöchentliche Aufheizung auf 60 °C zum günstigsten Zeitpunkt
   einplanen.

## 4. Speicher

1. **Kapazität und Alterung (SoH)** aus Ladestandsänderung und geladener Energie über Monate; die
   Planung nutzt die tatsächliche Kapazität.
   *Erster Schritt umgesetzt im Schattenbetrieb: nutzbare Kapazität je Monat aus Lade- und
   Entladeläufen über mindestens 30 % Ladestand (geometrisches Mittel, unabhängig vom Wirkungsgrad),
   unter Analyse und per MCP, ohne den Eigenverbrauch des Speichers. Die Planung nutzt sie, sobald drei Monate übereinstimmen;
   ein eigener Wert geht vor.*
2. **Wirkungsgrad je Leistung**: Bei kleinen Leistungen sind die Verluste anteilig hoch (z. B.
   DC/DC-Wandler je Modul). Sunflow meidet dann sehr kleine Lade- und Entladeleistungen, wo sie sich
   nicht lohnen.
   *Umgesetzt fürs Laden: fester Ladeverlust aus den Aufzeichnungen gelernt, der Plan lädt aus dem
   Netz gebündelt. Kleinen PV-Überschuss einzuspeisen statt zu laden lohnt sich an der
   Testanlage nicht: bei 81 W Ladeverlust erst unter etwa 120 W, in zehn Wochen rund 2 kWh. Beim
   Entladen war dort auch nichts zu gewinnen: der Wechselrichter zieht dann weniger.*
3. **Temperatur**: Im Winter begrenzen manche Speicher die Ladeleistung; aus den Messwerten lernen
   und einplanen. Braucht Messwerte einer Anlage, deren Speicher das tut: An der Testanlage kam bis −5 °C
   die geplante Leistung an.

## 5. Preise und Netz

1. **Zeitvariable Netzentgelte (§ 14a EnWG, Modul 3)**: Netzentgelt je Zeitfenster als Aufschlag
   auf den Bezugspreis.
   *Umgesetzt: Standard-, Hoch- und Niedrigtarif mit Zeitfenstern je Quartal unter Tarif &
   Prognose; der Unterschied zum Standardtarif zählt in Planung, Preisverlauf und Kosten, bei
   festem Preis wie bei dynamischen Tarifen.*
2. **Solarspitzengesetz**: Bei negativen Preisen keine Vergütung, bei Neuanlagen ohne
   Smart-Meter-Gateway 60 % Einspeisegrenze; beides in der Planung berücksichtigen.
   *Umgesetzt: das Vergütungsmodell „Solarspitzengesetz“ (keine Vergütung bei negativem
   Börsenpreis) und die „Feste Einspeisegrenze“ unter Planung: mehr als sie speist der Plan nicht
   ein, PV darüber gilt als verloren, und der Speicher hält dafür Platz frei.*
3. **Preisprognose verbessern**: Statt Mittel der letzten zwei Wochen ein Modell aus Wochentag,
   Uhrzeit sowie Wind- und PV-Prognose (Energy-Charts), für die Stunden nach den veröffentlichten
   Preisen.
   *Umgesetzt mit der Wind- und Sonnenprognose von Open-Meteo (nur mit Freigabe): Im Rückblick auf 2026
   rund 30 % weniger Fehler als mit dem üblichen Verlauf. Der Wochentag allein brachte nichts. In AT,
   CH und NL waren es 13 bis 25 % weniger, in FR 8 bis 14 %; andere Gebotszonen sind nicht geprüft, dort
   entscheidet der Vergleich der letzten Tage.*

## 6. Messen, was es bringt

1. **Rückblick**: Was haben Prognosefehler gekostet, und wie viel hätte ein besseres Modell
   gespart? Rechnet den Plan mit den tatsächlichen Werten nach.
   *Umgesetzt (0.80.58): Unter Analyse jeder Tag tatsächlich, ohne Steuerung und mit perfekter
   Vorhersage (mit und ohne Strategie); Restenergie bewertet mit dem gemessenen Folgetag.*
2. **Modellvergleich als Grundgerüst**: Mehrere Prognosemodelle parallel im Schattenbetrieb, mit
   Fehler je Modell unter Analyse; Grundlage für alle Punkte oben.
3. **Verschattungskarte**: Je Dachfläche eine Grafik über Sonnenhöhe und -richtung, wo die Anlage
   weniger liefert als prognostiziert.
4. **Entscheidungen erklären**: „Warum lädt Sunflow jetzt aus dem Netz?“ mit den Gründen aus dem
   Plan (Preisunterschied, erwarteter Bedarf, fehlende PV).
   *Umgesetzt für Netzladung (0.80.58): in der Planung je geplanter Ladung, aufgezeichnet beim Start
   der Ladung für den Rückblick. Halten und begrenztes Entladen: in der Planung je Zeitraum, mit dem,
   wofür die Energie bleibt (Verbraucher, teurere Stunden, Puffer, Planende).*

## 7. Betrieb und Pflege

1. **Datenlücken sichtbar machen**: Hinweis, wenn ein Sensor dem Lernen dauerhaft Lücken liefert
   (z. B. der Ladestand des Autos), mit dem, was dadurch nicht gelernt werden kann.
   *Umgesetzt für Sunflows eigene Aufzeichnung als Empfehlung unter Analyse. Kurze Aussetzer (bis 3 h)
   von PV-Strings und laufenden Verbrauchern lernt Sunflow nicht mehr als 0 W. Ohne Batterie
   zeichnet Sunflow Messwerte, Prognose, Wetter und Preis ebenfalls auf, damit die PV-Prognose auch
   dort lernt.*
2. **Gelernte Modelle sichern**: Export und Import enthalten auch gelernte Faktoren, damit ein Umzug
   nicht von vorn beginnt.
   *Umgesetzt: PV-, Last- und Speichermodelle entstehen sofort aus der importierten Aufzeichnung neu, der
   Rest (Autos, Akkus an Steckdosen, String-Zähler) kommt mit der Konfiguration mit.* Was aus dem Verlauf
   von Home Assistant gelernt wird, braucht diesen Verlauf.
3. **Aufzeichnung über Jahre**: Die Statistik liest die Aufzeichnung monatsweise. Ältere Viertelstunden zu
   Stunden zu verdichten lohnt sich nicht: Ein Jahr braucht rund 30 MB, und die Ladevorgänge der Statistik
   würden ungenauer.
4. **Integration übersetzen**: Eintragstitel und Gerätemodelle der Home-Assistant-Integration auf
   Englisch.
5. **CI**: Image bei jedem Push probeweise bauen (ohne Veröffentlichung); GitHub Actions auf
   Node.js 24 heben.
6. **Verbindungsabbrüche beim Schreiben**: An einer Sofar-Anlage bricht die Modbus-Verbindung beim
   Schreiben (Register 0x1187) in Abständen von 21 Minuten oder einem Vielfachen davon ab, der
   nächste Versuch eine Minute später gelingt.
   *Wahrscheinliche Ursache: der Ethernet-Adapter (Waveshare RS485) startete sich nach dem Vierfachen
   seiner „Keep Alive Time“ selbst neu (gemessen: alle 246 s bei 60 s, alle 485 s bei 120 s); Schreiben
   scheiterte, wenn es in einen Neustart fiel.* Mit einem neuen Adapter prüfen.

## 8. Grundstück als 3D-Modell

Die Seite „Grundstück“ (seit 0.80.67 auf Edge) zeigt das Haus mit Dächern, PV-Feldern,
Zäunen, Bäumen und Geräten in echten Maßen und echter Ausrichtung, mit den Live-Werten. Sie
rechnet Verschattung und eine Ertragsschätzung je Modul; in die Prognose geht das erst, wenn der
Vergleich mit den Messwerten es stützt (8.4). Alle Einstellungen kommen aus
einem Schema mit Beschreibung und Ebene (Regler im Editor oder „Erweitert“). Ein Assistent
bearbeitet die Szene über den bestehenden MCP-Server, wenn der Nutzer das unter „Darf ändern“
freigibt; das gilt auch für externe Agenten. Ein eigener Agent in Sunflow nutzt denselben Weg.

1. **Gebäudeteile**: Gauben, Anbauten und Winkelhäuser, Fenster und Türen frei setzbar,
   Vorlagen für Materialien und Baustile.
   *Umgesetzt: Anbauten, Dachaufbauten, Öffnungen, Materialien, Vorlagen, Stile; Wandhöhe bis
   zur Traufe oder Höhe je Etage, Attika auf Flachdächern; Balkone und Markisen (8.10).*
2. **Grundstück**: freie Umrissform statt Rechteck, Straße und Einfahrt, Gelände mit Gefälle.
   *Umgesetzt: Umriss mit Rand je Kante, ein gleichmäßiges Gefälle, Straße mit
   Gehwegen, Wege als Linienzug, Terrasse, Teich, Beet. Flächen mit eigenem Belag, eigener Höhe und
   eigenem Gefälle formen das Gelände: Geländestufen mit Stützmauer oder Böschung, Hänge, Senken.
   Treppen und Rampen verbinden zwei Höhen von selbst. Freies Gelände aus Höhenpunkten und
   Höhenlinien (Rampen, Wälle): der Boden geht durch alle und verläuft dazwischen weich
   (Thin-Plate-Spline) oder geradlinig (Dreiecke), gleich gerechnet in Backend und Oberfläche;
   Flächen ohne eigene Höhe werden an Stufen sauber geschnitten. Offen: Höhen aus einem
   Geländemodell (DGM) oder GPS-Spur übernehmen (externer Dienst, nur mit Freigabe).*
3. **Mehrere Grundstücke**: Stehen die Geräte auf mehreren Grundstücken, hat jedes seine Szene
   mit eigenem Standort.
   *Umgesetzt: bis zu 12 Szenen als Reiter, auch über MCP; Standort (GPS) je
   Grundstück aus Home Assistant, einer Zone, eigenen Koordinaten oder vom Gerät in der Hand.
   Lernen und Planung rechnen den Sonnenstand einer Prognosefläche am Standort des Grundstücks,
   auf dem ihre PV-Felder stehen, sonst an dem von Home Assistant.*
4. **Verschattung je Modul**: aus der Szene im Browser (Strahlen gegen alle Objekte) eine Karte
   je Modul über Sonnenhöhe und -richtung, mit und ohne Laub; Vergleich mit der gelernten
   PV-Korrektur nach Sonnenstand und der Verschattungskarte (6.3). Später dieselbe Rechnung im
   Backend für die Prognose.
   *Umgesetzt: Berechnung im Browser im Raster der gelernten Korrektur (5° × 10°),
   Module nach Verlust eingefärbt, Karte je PV-Feld neben der gelernten Korrektur, im Backend
   gespeichert mit Merker „veraltet“, über MCP lesbar. Abgleich mit den Messwerten in Zahlen, im
   Schattenbetrieb: die tiefsten und die höchsten Sonnenstände werden testweise aus dem Lernen
   herausgehalten und mit dem üblichen Faktor der Fläche und mit der Verschattung der Szene
   vorhergesagt (Kachel unter Analyse, `scene` in `get_pv_sun`). Für nie
   gemessene Sonnenstände braucht die Planung die Szene nicht: Das tägliche Lernen deckt die
   Nachbarfelder mit ab, im simulierten Jahr lagen unter 0,1 % der geplanten Energie außerhalb.
   Offen: ob die Szene neuen Flächen in den ersten 60 Tagen hilft, bevor die Korrektur nach
   Sonnenstand plant (`plane_power` liefert den Anteil einer Fläche je Sonnenstand).
   Das Himmelslicht rechnet die Szene mit: Strahlen über die Himmelshälfte jedes Moduls zeigen,
   wie viel diffuses Licht Gebäude, Bäume, Gelände und Horizont nehmen; Ertrag, Monatswerte und
   Kappung ziehen es ab (Spalte „Himmel“ in der Tabelle, `sky_lost` je Modul).*
5. **Elektrik der Module**: Bypass-Dioden und Teilverschattung je String, Optimierer je Modul,
   Kappung am Wechselrichter, Alterung der Module.
   *Umgesetzt: je Modul drei Zellfelder mit Bypass-Diode (Halbzellen oder volle
   Zellen), Strings in Reihe mit den Optimierern, die sie haben; je String der Jahresverlust nur
   durch Licht, wie verschaltet, ohne und mit Optimierern überall. Sonnenstand für jeden Tag und
   jede Uhrzeit wählbar, die Module zeigen dann ihren Schatten zu diesem Zeitpunkt. Kappung am
   Wechselrichter (seine höchste AC-Leistung, über ein klares Jahr gerechnet) und Alterung der
   Module nach Einbaujahr in der Ertragsschätzung. Strings mit unterschiedlichen Modultypen: der
   String führt einen Strom (Impp je Modul, sonst geschätzt), stärkere Module werden gebremst oder
   schwächere überbrückt.*
6. **Umgebung**: Horizont aus gelernten Daten oder von Hand, Bodenreflexion (Albedo) für
   bifaziale Module und den PV-Zaun, Schnee je PV-Feld statt pauschal.
   *Umgesetzt: der Horizont ist im Editor je Himmelsrichtung einstellbar und zählt
   in der Verschattung; die Ertragsschätzung rechnet das vom Boden zurückgeworfene Licht und bei
   einem bifazialen PV-Zaun die Rückseite mit, samt ihrer Verschattung durch die Szene; Schnee liegt nur
   auf den Feldern der Flächen, für die Sunflow ihn erkennt; die Rückstrahlung nach dem Belag rings
   um jedes Feld; die Rückseite bifazialer Module auf Gestellen (zu 60 %); der Horizont als
   Vorschlag aus den gelernten Daten (wo bei klarem Himmel alle Flächen dunkel bleiben).*
7. **Bedienung**: Szene exportieren und importieren, einklappbare Beschriftungen, Maße und
   Abstände in der Draufsicht anzeigen, mehrere Objekte zusammen auswählen, Dokumentation der Seite.
   *Umgesetzt: Editor mit Symbol-Palette, Platzieren per Klick, Anfassern für
   Größe und Drehung, Draufsicht, Raster, Wiederholen, Zoom mit zwei Fingern; Szene als Datei
   sichern und laden; Maße am gewählten Objekt und an den Kanten des Grundstücks; Anleitung der
   Seite (`docs/grundstueck.md`); Abstände vom gewählten Objekt zum nächsten und zum Rand;
   Schilder per Klick einklappbar; mehrere Objekte mit Strg/Cmd zusammen auswählen, verschieben und
   entfernen.*
8. **Anlage planen**: PV-Felder vor dem Kauf oder vor einer Erweiterung durchspielen.
   *Umgesetzt: Felder als „geplant“ markieren (heller gezeichnet, ohne Live-Werte),
   Modultyp, Maße, Anzahl, Reihen und Lage wählen, den Block auf der Fläche ziehen, Gestelle mit
   Neigung, Richtung, Reihenabstand und mehreren Modulen übereinander; mit der
   Verschattung je Feld kWp und eine grobe Ertragsschätzung in kWh, getrennt nach vorhanden und
   geplant. Klimadaten des Standorts von PVGIS (Europäische Kommission), wenn der Nutzer es
   ausdrücklich freigibt: Ertrag je kWp jeder Fläche und der Horizont aus dem Geländemodell.
   Ertrag je Monat; Eigenverbrauch, Autarkie und Ersparnis gegen den gemessenen Verbrauch des
   letzten Jahres, mit und ohne geplante Felder, Speichergröße zum Durchspielen, Amortisation aus
   den Kosten; Speichergröße, bis zu der sich jede kWh lohnt, und die Kappung anderer
   Wechselrichtergrößen.*
9. **Mehr Objekte**: Wärmepumpe, beliebige Home-Assistant-Entitäten an Objekte binden, die
   Szene klein in der Live-Ansicht.
   *Umgesetzt: Wärmepumpe als Außeneinheit (Verbraucher), jedes Objekt an eine Entität aus Home
   Assistant gebunden, deren Zustand sein Schild zeigt; eine Markise folgt ihrer `cover`-Entität.
   Die Szene als Ansicht „Grundstück“ im Energiefluss der Live-Ansicht, gezeichnet nur, solange sie
   gewählt und zu sehen ist.*
10. **Balkone und Markisen**: Balkon als Bauteil an der Fassade (statt behelfsweise als Carport),
    auf Stützen oder auskragend, mit Geländer in verschiedenen Arten (Stäbe, Glas, Lochblech,
    Mauerbrüstung) und eigener Höhe. Eine Markise daran oder an der Wand, ohne Stützen: frei
    auskragend mit Neigung und Ausfall, ein- und ausgefahren gezeichnet und in der Verschattung
    berücksichtigt.
    Später steuerbar über eine Home-Assistant-Entität (`cover`): ihre Stellung aus Home Assistant
    zeigen, und Sunflow könnte sie nach Sonnenstand und Wetter selbst fahren (Wind- und
    Regenschutz zuerst, nur mit Freigabe des Nutzers).
    *Umgesetzt: Balkon (auskragend oder auf Stützen, Geländer aus Stäben, Glas, Lochblech, Brüstung)
    und Markise (an der Wand, Ausfall, Neigung, wie weit ausgefahren, gestreift), beide mit
    Schatten; die Stellung einer Markise aus ihrer `cover`-Entität; Steuerung nach Sonne, Wind und Regen
    (aus, Probelauf, an), Wind und Regen zuerst, ein Handgriff hat einige Stunden Vorrang.*
11. **Schönere Bäume**: mehr Äste, einstellbar (Zahl, Ansatzhöhe, Spreizung), und eine
    gleichmäßigere, rundere Laubkrone statt weniger grober Flächen; Kronenform wählbar (rund,
    oval, kegelförmig, säulenförmig). Im Winter bleiben die Äste sichtbar. Die Verschattung
    rechnet weiter mit der Krone als Körper und ihrer Lichtdurchlässigkeit.
    *Umgesetzt: Kronenform (oval, rund, kegel-, säulenförmig), Zahl und Spreizung der Äste mit
    Zweigen, runde Krone mit Laubbüscheln; die Verschattung nimmt die Krone als Körper ihrer Form.*
12. **Haus von innen: Fenster, Räume, Licht**: sehen, wie hell es im Haus ist und was die Module den
    Fenstern nehmen (etwa ein Vordach aus PV-Modulen über den Fenstern darunter). In Stufen, nach der
    zweiten und der vierten wird an einem echten Haus geprüft:
    1. **Fenster frei gestalten**: jede Form (Rechteck, Bogen, rund, spitz, Schräge, eigener Umriss),
       in einer Fassadenansicht gezogen, Vorlagen, Flügel und Sprossen, auch an Anbauten.
       *Umgesetzt. Offen: Fenster direkt in der 3D-Szene ziehen.*
    2. **Licht je Fenster**: Sonnenstunden und Himmelslicht je Monat, mit und ohne geplante Module,
       mit ein- und ausgefahrener Markise, die Tiefe der Laibung zählt mit.
       *Umgesetzt, auch für Dachfenster und Gauben. Offen: Prüfung an einem echten Haus.*
    3. **Räume**: eine Etage beginnt als ein Raum und wird mit Wänden geteilt; Innentüren, Durchgänge,
       Treppenöffnungen. Ansicht einer Etage: Dach und obere Etagen ausgeblendet, ihr Schatten bleibt.
       *Umgesetzt: Grundriss je Etage mit Räumen, Wänden, Türen, Durchgängen und Treppen, Maße zum Eintippen,
       ein Bild vom Bauplan zum Nachzeichnen darunter; die Etage räumlich, mit der Sonne auf dem Boden.
       Auch das Dachgeschoss: Höhenlinien, Wohnfläche, Kniestock, waagerechte Decke. Offen: Dachgeschoss von Anbauten;
       Keller siehe Stufe 5.*
    4. **Licht im Raum**: Sonnenflecken auf dem Boden mit dem Zeitregler, eine Helligkeitskarte und die
       Sonnenstunden je Raum. Eine Näherung zum Vergleichen, kein Nachweis.
       *Umgesetzt: zwei Pläne ohne und mit den geplanten Modulen, Sonnenkalender je Raum, Helligkeit nach Monat,
       Uhrzeit und Himmel (trüb, sonnig), auch mit ausgefahrener Markise und mit Rollläden (ein Regler oder die Stellung aus Home Assistant), auch im Dachgeschoss durch Giebelfenster,
       Dachfenster und Gauben. Offen: Prüfung
       an einem echten Haus, Helligkeit auf dem Boden der 3D-Ansicht, Lichtdurchlass des Glases und der
       Module, Rollläden in der 3D-Ansicht.*
    5. **Unterkellerung**, in drei Teilen, jeder für sich nutzbar:
       1. **Keller anlegen**: beim Gebäude „Unterkellert“ einschalten, mit Raumhöhe und eigener Stärke der
          Außenwände. Im Grundriss kommt links vom EG der Reiter „UG“ dazu, mit denselben Werkzeugen wie in jeder
          Etage; Wände lassen sich vom EG übernehmen. Ein Teilkeller entsteht mit den Wänden: ein Raum wird als
          „nicht unterkellert“ markiert. Treppen führen vom UG ins EG. „Ins Haus sehen“ zeigt das UG, der Boden
          ringsum ist dafür ausgeblendet.
          *Umgesetzt.*
       2. **Kellerfenster und Lichtschächte** : Fenster und Türen im UG in der Fassadenansicht, mit der Linie des
          Geländes. Liegt ein Fenster tiefer als der Boden davor, bekommt es einen Lichtschacht (Breite, Tiefe,
          Gitterrost), der auch in der Szene zu sehen ist. Am Hang liegt es frei. Lichtschächte, Lichthöfe und
          Außentreppen sind frei einstellbar: Maße, Form, Schräge, Wände, Boden, Abdeckung, Geländer, Stufen.
          *Umgesetzt.*
       3. **Licht im Keller**: Gelände, Schacht und Rost nehmen Licht weg, bei Fenstern und bei Räumen. Ohne
          Fenster ist ein Kellerraum dunkel und verfälscht die Liste der anderen Räume nicht.
          *Umgesetzt.*

       Im Modell ist der Keller die Etage −1 (eine Kelleretage reicht), so bleiben gespeicherte Szenen, wie sie
       sind. Höhe des Hauses und Verschattung der Module ändern sich nicht.
    6. **Räume mit Bereichen aus Home Assistant verbinden** (Temperatur, Licht, Rollläden,
       Fensterkontakte), nur zur Anzeige.
       *Umgesetzt, auch Rollläden in der Lichtberechnung. Offen: Schalten aus der Ansicht, Werte im Grundriss.*
    7. **Später**: Möbel.

    Nur Häuser mit Räumen werden hohl gebaut, Nachbarhäuser bleiben Quader; an der Verschattung der
    Module ändert sich nichts. Der Grundriss ist privat: abschaltbar für Export und MCP.
