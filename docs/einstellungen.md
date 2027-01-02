# Einstellungen

**Deutsch** · [English](en/settings.md)

Die Einstellungen sind in Bereiche gegliedert; beim ersten Start führt Sunflow der Reihe nach
durch sie (siehe [Installation und Einrichtung](installation.md)). Ungespeicherte Änderungen
eines Bereichs bleiben erhalten, wenn du zu einem anderen wechselst.

**Suchen und springen** (Lupe in der Menüleiste, **Strg+K**; auf dem Handy der Knopf über der
Liste) findet eine Einstellung nach ihrem Namen, nach anderen Wörtern dafür („Akku“, „Notstrom“,
„Tibber“, „Einspeisegrenze“) und trotz Tippfehlern, außerdem deine Geräte nach Namen. Ein Treffer
öffnet den Bereich, scrollt zur Einstellung und hebt sie kurz hervor. Mehr dazu unter
[Bedienung](bedienung.md).

**Expertenmodus** (unter „Anzeige“ oder über „Suchen und springen“) zeigt zusätzlich je Rolle Entität, Einheit, Faktor,
Vorzeichen, Nachkommastellen, Abfrageintervall und RAM/Flash. Diese Werte werden als
Abweichung vom Profil gespeichert. Der Browser merkt sich den Schalter.

## Integrationen, Geräte, Gerätetest, Bilanzprüfung

Beschrieben unter [Installation und Einrichtung](installation.md).

## Optimierer

![Optimierer](images/settings-optimizers.png)

Quellen, Anordnung auf dem Dach und Zuordnung der Modul-Optimierer: siehe [Optimierer](optimierer.md).

## Fahrzeuge

![Fahrzeuge](images/settings-vehicles.png)

Was das Auto ist, unabhängig von der Wallbox:

- **Name**, **Akkukapazität (nutzbar)** und **Ladewirkungsgrad**.
- **Ladestand**: der Sensor aus der Integration des Autos. **Zwischen den Meldungen berechnen**
  (standardmäßig an): Viele Autos senden ihren Ladestand nur ab und zu, z. B. ein Fiat 500e über
  die Cloud. Dazwischen zählt Sunflow dazu, was die Wallbox seitdem in dieses Auto geladen hat.
  Mit jeder neuen Meldung vergleicht Sunflow die Rechnung mit dem echten Wert und lernt, wie viel
  der Energie an der Wallbox im Akku ankommt (zunächst der Ladewirkungsgrad, dann gelernt, die
  letzten etwa 60 kWh zählen). Gelernt wird nur aus Meldungen nach mindestens 1,5 kWh, nicht bei
  100 % und nicht, wenn das Auto zwischendurch gefahren ist. Berechnete Werte stehen mit „≈“, die
  Karte des Fahrzeugs zeigt die letzte Meldung, was seitdem geladen wurde und was gelernt ist.
  Aus Ladungen mit verschiedener Leistung (ab 6) trennt Sunflow außerdem den anteiligen Verlust vom
  festen Verbrauch beim Laden und plant mit beidem statt mit den eingestellten Werten.
- **Ohne Sensor mitrechnen**: für Autos ohne Integration. Hört das Auto an der von Sunflow gesteuerten
  Wallbox von selbst auf zu laden (10 Minuten ohne Leistung trotz Freigabe), gilt es als voll. Von dort
  zählt Sunflow, was geladen wird. Den Verbrauch je Stunde unterwegs lernt es von voll zu voll; nach
  drei solchen Abständen zieht es ihn ab, vorher ist der Ladestand nach einer Stunde Fahrt unbekannt
  und zählt beim nächsten Anstecken von leer (das Auto lädt dann bis voll).
  Mit **Ladestand jetzt eintragen** setzt du ihn selbst. Lade ab und zu ganz voll, damit die Rechnung
  stimmt.
- **Angesteckt / zuhause** (optional, z. B. ein `device_tracker`): Damit lernt Sunflow, wann das
  Auto üblicherweise heimkommt und wegfährt, und plant es ein, sobald es zu Hause ist. Ohne
  Sensor gelten die Steckzeiten an der Wallbox.
- **Höchste Ladeleistung** einphasig und dreiphasig (z. B. Fiat 500e: 7,4 kW / 11 kW). Sunflow
  gibt der Wallbox nicht mehr Strom vor, als das Auto nimmt, und plant mit dieser Leistung.
- **12-V-Batterie schützen**: Mit dem Spannungssensor des Autos lädt die Wallbox kurz mit
  kleinstem Strom, wenn die Bordnetzbatterie unter die Grenze fällt (Vorgabe 12,2 V, 5 min
  laden, danach mindestens 60 min Pause). Einzelheiten unter [Unterstützte Geräte](geraete.md).
- **Fahrten aus dem Kalender**: ein Kalender aus Home Assistant, auf Wunsch nur Termine mit einem Text
  im Titel. Sunflow lädt rechtzeitig vor dem Termin: 30 Minuten Vorlauf, bei bekannter Strecke die
  Fahrzeit mit 60 km/h; ein ganztägiger Termin beginnt um 8 Uhr. Wie viel nötig ist, steht im Termin
  („120 km“ für hin und zurück, oder „80 %“) oder ergibt sich aus dem Ort, wenn er den Namen einer
  Zone aus Home Assistant enthält (Luftlinie × 1,3, hin und zurück). Sunflow fragt dafür keinen
  Kartendienst. Der **Verbrauch auf der Straße** rechnet die Strecke in Ladestand um.

Sunflow lernt aus dem Ladestand-Verlauf der letzten vier Wochen, wie viel das Auto je Stunde
verbraucht (Werktag und Wochenende getrennt, ab 14 Tagen mit Daten).

## Laden

![Laden](images/settings-charging.png)

Je Wallbox:

- **Welche Fahrzeuge** hier laden dürfen.
- Je Fahrzeug **Ziel-Ladestand**, **Fertig bis (täglich)**, **Laden** (Kostenoptimal, Nur
  PV-Überschuss oder Schnellstmöglich) und ob der **Hausspeicher ins Auto entladen** darf (aus:
  das Auto lädt nur aus PV-Überschuss oder dem Netz). Diese Werte gelten, wenn das Auto ohne
  Karte erkannt wird (Sensor, Auswahl in der Steuerung, einziges Fahrzeug). Ohne „Fertig bis“ gilt
  die gelernte Abfahrt; ist keine gelernt, lädt Sunflow spätestens zwei Tage nach dem Anstecken
  („Nur PV-Überschuss“ wartet auf die Sonne).
- **Karten** (bei Wallboxen mit RFID): Einem Fahrzeug lassen sich mehrere Karten zuordnen, jede
  mit eigener Nummer, eigenem Namen und eigenen Werten wie oben. Wird eine Karte gescannt, gelten
  ihre Werte, z. B. eine Karte „Urlaub“ mit 100 % bis 7:00 und eine Karte „Alltag“ mit 80 %. Ihr
  Name steht überall dort, wo sonst „Karte 3“ stünde. Eine Nummer gehört an einer Wallbox zu
  höchstens einer Karte. Erkennt Sunflow das Auto ohne Karte und gibt die Wallbox frei, nimmt es
  dafür die erste Karte des Fahrzeugs.
- **Erkennung des Fahrzeugs**: in welcher Reihenfolge Sunflow das angesteckte Auto erkennt
  (Karte an der Wallbox, Auswahl in der Steuerung, Sensor des Fahrzeugs) und ob die Wallbox
  ohne Karte freigibt.

## Wärmepumpe

**Wo was steht:** Die Wärmepumpe steht dort, wo Sunflow auch die anderen Geräte zeigt. Erklärungen sind
Hilfetexte: Das „?“ in der Menüleiste blendet alle ein, das „?“ hinter einer Überschrift oder einem Feld nur
diesen; offen oder zu merkt sich der Browser.

- **Steuerung → Wärmepumpe:** in einem Satz, was gerade passiert (z. B. „Warmwasser läuft – die Raumregelung
  pausiert.“), was Sunflow geschrieben hat oder schreiben würde und, falls der Stellwert noch nicht beim
  Vorlauf-Ziel ist, worauf es wartet; daneben **Modus**, **Raum-Soll**, Raum-Ist, Außentemperatur und
  Vorlauf. Darunter je Wärmepumpe der **Verlauf**: die letzten 6 Stunden, 24 Stunden oder 3 Tage als
  5-Minuten-Mittel. Oben Raum-Ist, die einzelnen Räume und der Raum-Soll – die Antwort auf „läuft es gut?“.
  Darunter Vorlauf, Rücklauf, Vorlauf-Ziel und Stellwert in der Wärmepumpe (Max T-Vorlauf, bei
  „Witterungsgeführt“ ihr Vorlauf-Soll; ein Punkt je Schreibvorgang; bei „Nur Lernen“ gestrichelt, was
  Sunflow geschrieben hätte). Die Skala des Vorlaufs folgt dem Heizkreis; Warmwasser und Abtauen gehen
  darüber hinaus und sind als Bänder markiert, ebenso Sperre, schnelle Änderungen und Kompressorlauf. Jeder
  Schreibvorgang steht im **Protokoll** der Steuerung.
- **Planung → Raumheizung:** der **Spielraum** (Vorheizen bis, Absenken bis) und der Schalter „Hausmodell in
  der Planung“.
- **Analyse → Wärmepumpe:**
  - **Gelernt:** zuerst die Heizkurve als Diagramm (Vorlauf über Außen, Startkurve gestrichelt, die
    beobachteten Stunden als Punkte) mit Griffen zum Ziehen und dem Satz, aus wie vielen Stunden und bei
    welchem Wetter sie gelernt ist, dazu „Lernen neu beginnen“; zugeklappt darunter Startwerte und
    Einzelheiten (Trägheit, Anteil Heizbetrieb, „Raum zuletzt“, Startwerte mit Vorschau). Dann **Dein Haus**:
    was das Hausmodell sagt, in Sätzen – wie viel kälter das Haus ohne Heizung bei 0 °C außen in 12 Stunden
    wird, wie lange 1 K wärmer bei 5 °C außen mit der bisher höchsten Leistung der Wärmepumpe dauert und wie
    viel Wärme Personen, Geräte und Sonne im Mittel bringen. Das Bild darunter zeigt den Raum der nächsten 24
    Stunden, wenn die Heizung aus bliebe oder mit der bisher höchsten Leistung liefe – so sieht man, wie träge
    das Haus ist. Die bisher höchste Leistung ist, was die Wärmepumpe bei dieser Außentemperatur geliefert hat,
    nicht was sie kann; Sunflow merkt sie sich je 3 K Außentemperatur, bis zu einem Jahr.
  - **Einzelheiten der Regelung**, zum Nachsehen, wenn etwas unklar ist: **Wie weit Sunflow absenkt** (ein
    Maßstab, wie weit der Vorlauf über dem Stellwert liegen darf: das normale Schwanken, bis wohin Sunflow
    absenkt, was die Wärmepumpe schon ohne Abschalten überstanden hat und wo sie abschaltet, dazu der Vorlauf
    jetzt; darunter, wann und womit Sunflow sie nach einem Stopp neu startet, und die Tabelle der gelernten
    Werte), **Regelkette** (wie der Stellwert entsteht; ein Klick auf einen Block zeigt seine Einzelheiten),
    **Anlage** (wohin die Wärme gerade fließt), **Schreiben und Schutz** (Budget, ausstehender Wert, letzte
    Schreibvorgänge, Zählung je Tag), **Abschaltungen des Kompressors** und **Kennwerte des Hauses** (das
    Hausmodell mit Herkunft und Test).
- **Statistik → Heizen:** siehe [Bedienung](bedienung.md#statistik).
- **Einstellungen → Wärmepumpe:** nur, was man einmal einrichtet: Räume, schnelle Änderung, Haus,
  Anwesenheit, die Grenzen des Stellwerts und die Totzone („Sparsamer regeln“). Solange weder eine Wärmepumpe noch ein Raum eingerichtet ist,
  steht dort nur, welche Wärmepumpen Sunflow unterstützt und wo du sie übernimmst.

**Modus** (oben beim Raum-Soll), drei Stufen:

- **Aus:** Sunflow regelt nicht, lernt nicht und zeichnet keine Messwerte der Wärmepumpe auf (spart Platz,
  z. B. im Sommer). Das Gelernte (Heizkurve, Hausmodell, Verhalten der Wärmepumpe, Korrektur) bleibt erhalten; danach
  lernt Sunflow mit den älteren Daten weiter.
- **Nur Lernen** (Standard): Sunflow zeichnet auf, lernt und zeigt an, was es schreiben würde, schreibt aber
  nichts an die Wärmepumpe.
- **Lernen + Regeln:** Sunflow schreibt den Stellwert (im EEPROM der Wärmepumpe, im Budget) und die
  Raumthermostat-Sperre an die Wärmepumpe – bei HK-Funktion „Fest“ als Max T-Vorlauf, bei „Witterungsgeführt“
  über die Heizkurve der Wärmepumpe (siehe unten). Geschrieben wird nur, solange der Hauptschalter unter
  Einstellungen → **Sunflow steuert** an ist und keine zweite Sunflow-App läuft; sonst pausiert es, und der
  Grund steht auf der Seite der Wärmepumpe und im Protokoll. Ein Import mit Konfiguration stellt jede
  Wärmepumpe auf Nur Lernen.

Dasselbe Thermostat „Haus“ in Home Assistant kennt nur Heizen/Aus: Aus dort ist **Aus**, Heizen dort kehrt
zu der Stufe zurück, die zuletzt galt (Nur Lernen oder Lernen + Regeln). **Lernen + Regeln** wird nur in
Sunflow eingeschaltet, mit Bestätigung, und geht nur, wenn die Wärmepumpe kompatibel und erreichbar ist,
Messwerte da sind und die HK-Funktion „Fest“ oder „Witterungsgeführt“ ist; vorher andere Regler
abschalten, die diese Werte schreiben. Beim Einschalten übernimmt Sunflow Stellwert und Sperre so, wie die
Wärmepumpe sie gerade hat (eine fremde Sperre bleibt fremd). Der langsame Anteil der Korrektur beginnt bei 0:
Das Vorlauf-Ziel ist von der ersten Minute an Heizkurve plus Raum-Abweichung, egal worauf die Wärmepumpe vorher
stand. Wechselt die HK-Funktion, übernimmt Sunflow die Wärmepumpe neu. Weicht es um mehr als die Totzone (die gemessene Schwankung des Vorlaufs oder eine größere, die du einstellst) vom Stellwert ab, schreibt
Sunflow es, sobald die Regeln es erlauben; jeder
Schreibvorgang steht mit Grund im Journal. Schlägt ein Schreibvorgang fehl, nimmt Sunflow ihn zurück
(Journal) und versucht es nach dem Mindestabstand wieder, bei weiteren Fehlschlägen jeweils doppelt so spät
(höchstens nach einer Stunde); ein Versuch ohne Antwort zählt im Budget, weil der Wert gespeichert sein kann. Etwa eine Minute nach dem Schreiben prüft
Sunflow, ob die Wärmepumpe den Wert übernommen hat: zeigt sie ihn nicht, geht Sunflow vom angezeigten Wert
aus; bleibt der wirksame Vorlauf-Soll im Heizbetrieb darunter, begrenzt die Wärmepumpe selbst (z. B.
T-Vorlauf Tag) – dann die Obergrenze des Stellwerts höchstens auf diesen Wert stellen (beides Warnung im
Journal). Nach **Aus** übernimmt Sunflow wieder wie beim Einschalten. **Zurückschalten** stellt nichts
zurück: Was zuletzt geschrieben wurde, bleibt. Nur wenn Sunflow die Wärmepumpe selbst ausgeschaltet hatte,
gibt es sie wieder frei (Sperre aufgehoben bzw. Vorlauf-Ziel geschrieben) – ebenso bei Modus Aus, einer
Störung, „Sunflow steuert“ aus, beim Beenden der App und wenn die Wärmepumpe entfernt wird. Antwortet die App
nicht mehr, gibt die Sunflow-Integration sie nach zehn Minuten frei ([mehr](integration.md#watchdog)).

**HK-Funktion „Witterungsgeführt“:** Die Wärmepumpe rechnet ihren Vorlauf-Soll selbst aus ihrer Heizkurve und
ihrer Außentemperatur. Sunflow stellt diese Kurve so, dass ihr Vorlauf-Soll dem Stellwert entspricht: Raumsoll 1
= Raum-Soll (geschrieben bei der Übernahme und wenn sich der Raum-Soll ändert), die Steilheit („Heizkurve“) so,
dass bei ihrer Außentemperatur der Stellwert herauskommt (geschrieben, wo bei „Fest“ Max T-Vorlauf geschrieben
würde), Max T-Vorlauf auf die Obergrenze des Stellwerts (bei der Übernahme und wenn sich die Obergrenze ändert).
Zwischen zwei Schreibvorgängen folgt die Wärmepumpe dem Wetter selbst, auch wenn Sunflow ausfällt. Geregelt wird
nur in der Betriebsart **Heizen**: In Automatik 1/2 wechselt die Wärmepumpe zwischen Raumsoll 1–3 und
Absenkung, in Absenken und Abwesend/Urlaub gelten andere Raumsolls – dort schreibt Sunflow nichts. Liegt die
Außentemperatur über der Heizgrenze der Wärmepumpe, schaltet sie den Heizkreis ab; Sunflow zeigt das und ändert
die Heizgrenze nicht. Ist die Heizkurvenadaption an, kann die Wärmepumpe die Heizkurve selbst ändern (Hinweis;
eine solche Änderung meldet Sunflow als fremden Schreiber). Alle drei Werte zählen ins selbe Budget.

**Raum-Soll:** die Raumtemperatur, die Sunflow halten soll (18–27 °C, Schritt 0,1 K), und der Modus; dasselbe
wie das Thermostat „Haus“ in Home Assistant. Daneben das Raum-Ist (gewichtetes Mittel der Räume; ein Raum
zählt nicht, wenn sein Sensor nicht verfügbar ist oder sein Gerät seit über 2 Stunden nichts gemeldet hat – es
zählt auch eine andere Messung desselben Geräts, z. B. die Luftfeuchte, weil manche Integrationen eine
unveränderte Temperatur nicht neu melden – oder er unter 5 °C bzw. über 40 °C zeigt, was nur ein defekter Sensor
oder ein Ersatzwert tut). Kommt ein Raum aus „nicht verfügbar“ mit seinem alten Wert zurück,
zählt er erst ab der ersten echten Meldung (mehr als 5 Minuten später oder ein anderer Wert): Beim Neustart z. B. von
Zigbee2MQTT kommt sonst der zuletzt gespeicherte Wert, nicht gemessen. Räume, die so nicht zählen, lassen
auch Heizkurve, Hausmodell und Verlauf weg, wie beim Lüften.

**Spielraum (Vorheizen bis / Absenken bis):** wie weit die Planung vom Raum-Soll abweichen darf, je 0–3 K
(Start: Vorheizen bis +1,0 K, Absenken bis 0 K). Bei PV-Überschuss oder günstigem Strom darf Sunflow das Haus
bis Raum-Soll + Vorheizen heizen und es bei teurem Strom bis Raum-Soll − Absenken fallen lassen; jede
Abweichung kostet in der Planung etwas (0,05 € je Kelvin und Stunde), ohne Ersparnis bleibt es beim
Raum-Soll. Gespeichert mit dem Raum-Soll; eine Änderung plant sofort neu. Vorerst zeigt die Planung nur, wie
Sunflow vorheizen würde, auch bei **Lernen + Regeln** (siehe [Planung](planung.md#raumheizung)): Der Regler
arbeitet noch gegen den Raum-Soll, nicht gegen das Planziel, und der Speicher- und Verbrauchsplan rechnet nicht
mit einem Vorheizen, das die Wärmepumpe nicht macht. Nur in Sunflow einstellbar, nicht im Thermostat „Haus“.

**Schnelle Änderung (Lüften, Kochen …):** Ändert sich ein Raum innerhalb von 20 Minuten um mindestens
0,8 K – nach unten wie beim Lüften oder nach oben wie beim Kochen –, zählt er vorerst nicht für das
Raum-Ist. Die Raumtemperatur, mit der Sunflow regelt, springt dabei nicht: Was allein der fehlende Raum
ändert, klingt über etwa eine Stunde ab. Die Schwellen gelten in Kelvin, unabhängig davon, ob ein Sensor in
Schritten von 0,1, 0,3 oder 0,5 K meldet; ein einzelner Schritt oder langsames Abkühlen löst nichts aus.
Vorbei ist die Änderung, sobald sich der Raum 30 Minuten lang um höchstens 0,5 K bewegt (der schnelle Teil
der Erholung ist vorbei), spätestens nach 2 Stunden. Danach zählt der Raum wieder, mit seinem Rückstand
oder Überschuss: Nach dem Lüften fehlt Wänden und Möbeln oft noch über Stunden Wärme, die die Heizung
ersetzen soll. Alle fünf Werte sind bei den Räumen einstellbar. Angezeigt werden Räume mit einer
schnellen Änderung und die Änderungen der letzten 24 Stunden.

**Anwesenheit (nur aufgezeichnet):** Personen, Kochen, Baden und Sonne durch die Fenster wärmen das Haus mit;
an einem Tag mit Besuch leicht ein Viertel der Heizwärme. Sunflow zeichnet deshalb je 5 Minuten auf, wie viele
Personen zuhause sind, wie viele Gäste und wie viel jeder PV-String gerade leistet (als Maß für die Sonne).
Bei den Einstellungen unter „Anwesenheit“ wählst du die Personen aus Home Assistant, die zählen (ohne Auswahl
alle); welche Geräte eine Person anwesend machen, legst du in Home Assistant unter Einstellungen → Personen
fest. Gäste kennt Home Assistant nicht: Dafür lässt sich eine Entität mit ihrer Zahl wählen, z. B. ein
Zahl-Helfer. Geregelt wird damit noch nicht; ob es ins Lernen eingeht, wird nach einigen Wochen Daten
entschieden.

**Wärmepumpe:** je Gerät Verbindung und Kompatibilität, Programm, Aktivität, Strategie (HK-Funktion),
Bypass-Ventil, Vorlauf, Rücklauf, wirksamer Vorlauf-Soll und Max T-Vorlauf, eine aktive
Raumthermostat-Sperre oder Störung deutlich hervorgehoben, und ob die Wärmepumpe gültig heizt – sonst
der Grund (z. B. Warmwasser, Nachlauf, Bypass-Ventil). Darunter das **Vorlauf-Ziel** = Heizkurve +
Korrektur.

**Heizkurve:** der Vorlauf, der den Raum beim Raum-Soll hält, abhängig von der Außentemperatur. Sunflow lernt
sie stündlich aus jeder aufgezeichneten Stunde – der Raum muss dafür nicht am Soll liegen: Aus dem gemessenen
Vorlauf (über die Zeit gemittelt; Warmwasser, Abtauen und Pausen zählen als „kein Vorlauf“) und der Drift des
Raums ergibt sich, welcher Vorlauf ihn gehalten hätte. Dabei lernt Sunflow auch die **Trägheit** des Hauses
(Stunden, die der Raum je Kelvin Vorlauf braucht). Das Wissen wird **je Bereich der Außentemperatur** gehalten
(3 K breit): Eine Messung verdrängt nur ältere aus ihrem eigenen Bereich. Was bei Frost gelernt wurde, bleibt
über milde Wochen erhalten und umgekehrt. Bereiche ohne Messungen folgen den Nachbarn und den **Startwerten**
– einer Geraden Vorlauf = Raum-Soll + (Steilheit × (Raum-Soll − Außen) + Verschiebung) ÷ Anteil der Zeit, in der
geheizt wird; sie zählt wie 24 Stunden;
angezeigt wird, aus wie vielen Stunden und bei welchen Außentemperaturen gelernt ist. Gelernt wird ab dem ersten Messwert mit dieser Regelung bzw. ab
„Lernen neu beginnen“; was vorher aufgezeichnet wurde, zählt nicht. Die ersten Beobachtungen gibt es nach
sechs Stunden.

Unter **Gelernt** zeigt ein Diagramm die Kurve über der Außentemperatur, die Startkurve, die beobachteten
Stunden und je Bereich einen **Griff**: Wird es bei einem Wetter zu kalt oder zu warm, ziehst du den Griff
dort nach oben oder unten (auch mit den Pfeiltasten) und übernimmst ihn. Ein gesetzter Punkt ersetzt, was sein
Bereich wusste, wirkt sofort und gilt, bis neue Messungen aus diesem Bereich ihn ablösen (er zählt wie 24
gemessene Stunden). Der Vorlauf, den du setzt, bleibt auch, wenn die Wärmepumpe später länger am Tag heizt. „Eigene
Punkte entfernen“ nimmt sie zurück, „Lernen neu beginnen“ verwirft alles Gelernte
samt Punkten; die Aufzeichnung bleibt. Die Kachel „Raum zuletzt“ sagt, wie der Raum in den letzten 12 Stunden
gedriftet ist und wie weit der Vorlauf über oder unter dem lag, was ihn hält.

Die **Startwerte der Heizkurve** stehen unter Analyse → Wärmepumpe → Gelernt, unter dem Diagramm; die Steilheit im Bereich der Wärmepumpe
(HPSU 0–2,55). Der Block „Heizkurve“ der Regelkette (Einzelheiten der Regelung) zeigt die aktuellen Zahlen. Solange keine Startwerte
gesetzt sind, liest Sunflow die Steilheit einmal aus der Wärmepumpe (HPSU: „Heizkurve“) und merkt sie sich;
die Verschiebung ist dann 0 (die HPSU kennt keine). Ohne Wert der Wärmepumpe gilt der Startwert des
**Heizflächentyps** (Fußboden 0,6, gemischt 1,0, Heizkörper 1,4). „Aus der Wärmepumpe neu einlesen“ holt die
Steilheit erneut, „Gelerntes übernehmen“ macht die gelernte Gerade zum Start. Lernt die Kurve etwas, das der
langsame Anteil der Korrektur schon ausgeglichen hatte, wandert es von dort in die Kurve (das Vorlauf-Ziel
springt dabei nicht); der Rest und jede Änderung von dir wirken sofort. Ein höherer Raum-Soll hebt den Vorlauf
sofort.

**Außentemperatur für die Regelung:** die gemessene Außentemperatur (Mittel über 15 Minuten) plus die
Änderung, die die stündliche Prognose der Wetter-Entität erwartet – je nach Heizflächentyp 3, 2 oder 1 Stunde
voraus (Fußboden, gemischt, Heizkörper), höchstens ±5 K. So heizt Sunflow vor einem Kälteeinbruch früher an
und nimmt vor milder Luft früher zurück. Die Prognose wird alle 30 Minuten gelesen; ohne Prognose zählt nur der
gemessene Wert. Der Block „Außen“ der Regelkette zeigt beides.

**Vorschau:** Sobald das Hausmodell nutzbar ist, zeigt unter den Startwerten ein Diagramm, wie sich der Raum
mit der Heizkurve entwickeln würde – für 1 bis 7 Tage, mit der aktuellen Kurve und mit den gerade eingegebenen
Startwerten (noch nicht gespeichert), dazu der Raum-Soll und wann der Raum ihn erreicht. Gerechnet wird mit dem
**Hausmodell** (siehe unten); links stehen gemessenes Raum-Ist und Modell der letzten 48 Stunden zum Vergleich,
dazu die Genauigkeit im Test. Die Wärme kommt aus dem Vorlauf, den die Kurve verlangt, über den gemessenen
Übergang Wasser → Haus; Außen aus der Wetterprognose. Gerechnet wird nur die Gerade der Heizkurve (Steilheit und
Verschiebung), ohne Korrektur, Sonne und Lüften. Die Vorschau ändert nichts; erst „Speichern“ setzt die
Startwerte. Ohne nutzbares Hausmodell gibt es keine Vorschau.

**Hausmodell:** Das Hausmodell ist die Heizkurve in Kennwerten des Hauses: ein Wärmespeicher (das Haus samt
Estrich bzw. Heizkörpern), sein Wärmeverlust nach außen und die Gewinne (Personen, Geräte, Sonne im Mittel).
Gemessen wird nur eine Größe: wie viel Wärme je Kelvin Vorlauf über dem Raum ins Haus geht (**Übergang**, aus
der Wärme der Wärmepumpe oder eines eigenen Wärmemengenzählers im Heizbetrieb). Alles andere folgt aus der
Heizkurve: **Wärmeverlust** = Übergang × Steilheit, **Gewinne** = − Übergang × Verschiebung, **Wärmespeicher** =
Übergang × Trägheit, **Zeitkonstante** = Wärmespeicher ÷ Wärmeverlust. Heizkurve und Hausmodell können sich so
nicht widersprechen, und jede Zahl ist nachvollziehbar. Ohne Wärmemessung gibt es kein Hausmodell.

Das Modell rechnet den Raum mit der gemessenen Wärme in 5-Minuten-Schritten voraus (bei Warmwasser und Abtauen
keine Wärme fürs Haus). Angezeigt werden die Kennwerte mit ihrer Herkunft, ob sie **plausibel** sind (in
physikalisch möglichen Bereichen, Übergang aus mindestens 24 Stunden Heizbetrieb sicher gemessen), der **Test**
und die letzten 7 Tage gemessen und Modell (alle 24 Stunden ab der gemessenen Raumtemperatur neu gestartet).
Im Test rechnet Sunflow die letzten 24 Stunden mit den Werten voraus, die vor 24 Stunden galten, und vergleicht
mit „Temperatur bleibt“. Neu gerechnet wird stündlich. Die Planung nutzt das Modell je nach Einstellung
**Hausmodell in der Planung**:

- **Automatisch** (Standard): sobald das Modell plausibel ist und im Test besser als „Temperatur bleibt“.
- **Immer:** sobald das Modell plausibel ist.
- **Aus:** nie.

Nutzt die Planung das Modell nicht, heizt sie nicht vor; das Planziel ist der Raum-Soll. Ein Speicher bildet
nicht ab, dass bei Fußbodenheizung eine Vorlaufänderung erst nach Stunden im Raum ankommt; zeigt der Test das,
kommt später eine gelernte Verzögerung dazu.

**Korrektur:** gleicht aus, was die Heizkurve nicht trifft. Die Abweichung des Raum-Ist (Mittel über 15
Minuten) vom Raum-Soll wirkt sofort (Verstärkung, je nach Haus 1–6 K Vorlauf je Kelvin), und ein langsamer
Anteil stellt nach, was dauerhaft bleibt (höchstens ± 6 K). Beide Stärken ergeben sich aus der gelernten
Trägheit des Hauses, anfangs aus dem Heizflächentyp: Das Raum-Ist soll sich dem Soll in einem Sechstel der
Trägheit nähern (6 bis 24 Stunden). Ist der Raum zu warm, fällt das Vorlauf-Ziel ab 0,2 K über dem Raum-Soll
bis zur Untergrenze des Stellwerts bei 0,5 K. Einen neuen Raum-Soll erreichen die Räume in Stunden; was dabei noch fehlt, zählt nicht für den langsamen Anteil. Er ruht, wenn Sunflow nicht heizen kann oder
soll (Sperre, Störung, Programm nicht Heizen, Modus Aus, Gerät nicht erreichbar, kein Raum zählt) – nicht
während Warmwasser, Abtauen oder Pausen des Kompressors. Er gilt für beide HK-Funktionen gemeinsam. Im Modus
„Nur Lernen“ wirkt die Korrektur nicht zurück und kann bis an ihre Grenze laufen.

**Stellwert und Schutz (bei „Nur Lernen“: würde schreiben):** Aus dem Vorlauf-Ziel rechnet Sunflow den Stellwert (Max T-Vorlauf bzw. den Vorlauf-Soll der Heizkurve der Wärmepumpe),
den es schreiben würde, und die Raumthermostat-Sperre – angezeigt mit „würde schreiben“, nichts davon
geht an die Wärmepumpe. Der Stellwert bleibt in den **Grenzen des Stellwerts**, die je Wärmepumpe
einstellbar sind (Mindestens/Höchstens; Höchstens ist zugleich der höchste Vorlauf für Estrich bzw.
Heizflächen). Leer gilt der Startwert des Heizflächentyps (Fußboden 25–40 °C, gemischt 25–50 °C,
Heizkörper 30–55 °C); der Bereich der Entity engt immer weiter ein, bei „Witterungsgeführt“ auch das, was die
Heizkurve der Wärmepumpe bei der jetzigen Außentemperatur hergibt.
Erreicht das Vorlauf-Ziel eine Grenze oder hält der Schutz den Stellwert über dem Vorlauf-Ziel, läuft der
langsame Anteil der Korrektur nicht weiter in diese Richtung. Die Leistung der Wärmepumpe ist keine Grenze:
Was sie leisten kann, hängt vom Wetter ab und ist nicht bekannt.

**Sparsamer regeln (Totzone):** Jeder Schreibvorgang belastet den Speicher (EEPROM) der Wärmepumpe. Sunflow
schreibt das Vorlauf-Ziel erst, wenn es um mehr als die Totzone vom geschriebenen Wert abweicht. Ohne Einstellung
ist das die gemessene Schwankung des Vorlaufs (kleiner zeigt sich eine Änderung im Vorlauf nicht). Unter
Einstellungen → Wärmepumpe lässt sich je Wärmepumpe eine größere Totzone wählen (bis 5 K): weniger
Schreibvorgänge, der Vorlauf liegt dafür weiter neben dem Ziel. Zu jedem Wert steht, was er in den letzten 14
Tagen bewirkt hätte: Regelungen pro Tag (im Mittel und höchstens), wie weit der Vorlauf höchstens neben dem Ziel
lag und etwa wie weit der Raum vom Soll abweicht, bevor Sunflow schreibt (Totzone ÷ Verstärkung der Korrektur).
Die Zahlen sind aus dem aufgezeichneten Vorlauf-Ziel nachgerechnet; Schutzschritte und bei „Witterungsgeführt“
das Nachziehen der Heizkurve kommen dazu, tatsächlich sind es daher etwas mehr. Die Totzone gilt für alle
normalen Schreibvorgänge, auch beim Absenken; Schutzschritte (Wiederanlauf, Nachführen) schreiben ohne sie.

**Schutz vor Abschaltungen:** Eine Wärmepumpe schaltet den Kompressor ab, wenn der Vorlauf zu weit über dem
Soll liegt. Senkt Sunflow den Stellwert zu weit, löst es das selbst aus. Wie weit „zu weit“ ist, steht nicht
im Geräteprofil: Sunflow misst es an Ihrer Anlage.

- Es merkt sich, welchen Abstand zwischen Vorlauf und Stellwert der Kompressor mehrfach **überstanden** hat,
  und senkt den Stellwert nur **in Stufen** innerhalb dieses Abstands. Fällt der Vorlauf, folgt die nächste
  Stufe.
- Steigt der Vorlauf über den erlaubten Abstand, hebt Sunflow den Stellwert an (**Nachführen**). Zwischen
  Absenken und Nachführen bleibt immer Platz für die normale Schwankung des Vorlaufs; der Stellwert pendelt
  also nicht.
- Ist der Raum nicht unter dem Raum-Soll – ein Stopp schadet dann nicht –, **tastet** Sunflow sich etwas
  weiter vor. Schaltet die Wärmepumpe dabei einmal ab, kennt Sunflow die Grenze („Gestoppt bei“) und bleibt
  künftig darunter.
- Ist der Kompressor **aus**, obwohl die Räume Wärme brauchen – egal warum –, hebt Sunflow den Stellwert an,
  bis er wieder läuft (**Wiederanlauf**): sofort, wenn es selbst kurz vorher gesenkt hat, sonst nach der Zeit,
  die die Wärmepumpe für eigene Neustarts braucht (höchstens 5 Minuten).
- Nach einem Start wartet Sunflow 10 Minuten. Während Warmwasser und Abtauen schreibt es nichts; das
  Vorlauf-Ziel schreibt es nur bei gültigem Heizbetrieb (nicht im Nachlauf nach Warmwasser oder Abtauen und
  nicht, solange das Bypass-Ventil noch keine 10 Minuten zu ist).

Solange noch nichts gemessen ist (etwa eine Stunde Dauerlauf), schreibt Sunflow keinen Stellwert („lernt noch“; nur die Raumthermostat-Sperre folgt schon den Räumen) – auch
wenn „Lernen + Regeln“ schon eingeschaltet ist; danach beginnt es von selbst. Was gemessen ist, veraltet nicht
nach dem Kalender; nur neue Beobachtungen ersetzen es. Der Abschnitt **Gelernt** zeigt die Werte (Schwankung,
Überstanden, Gestoppt bei, erlaubter Abstand, Einschaltabstand, Wartezeit vor dem Wiederanlauf) und die Tabelle
**Abschaltungen des Kompressors** mit Art und Abstand jedes Stopps. Weicht der Stellwert vom Vorlauf-Ziel ab,
zeigt der Block **Schutz** in der Regelkette, warum er wartet und bis wann (z. B. „wartet bis 09:05 (kein
gültiger Heizbetrieb: Nachlauf nach Abtauen)“); ein Klick zeigt die Kachel „Stellwert → Vorlauf-Ziel“ mit allen
Gründen.

Ist der Raum zu warm, senkt Sunflow zuerst (siehe Korrektur). Erst wenn der Raum 0,5 K über dem Raum-Soll
liegt, das Vorlauf-Ziel an der Untergrenze ist und der Stellwert nicht weiter herunter kann (untere Grenze oder
erlaubter Abstand erreicht, oder der Kompressor ist aus), schaltet Sunflow die Wärmepumpe aus: über die
Raumthermostat-Sperre, oder – bei einer Wärmepumpe ohne Sperre und mit festem Vorlauf – über den kleinsten
Stellwert, wenn dieser so tief liegt, dass sie sicher aus bleibt. Wieder frei ist sie bei 0,2 K über dem
Raum-Soll – jeder Zustand mindestens 20 Minuten. Eine Raumthermostat-Sperre, die nicht
Sunflow gesetzt hat (von Hand, eine Automation, ein anderer Regler), hebt Sunflow nicht auf: Sie wird im
Bereich Wärmepumpe deutlich angezeigt und im Journal vermerkt, und Sunflow regelt erst wieder, wenn sie
aufgehoben ist. Die kleinste und die bisher höchste Leistung der Wärmepumpe werden ebenfalls aus der Aufzeichnung gelernt; sie werden angezeigt, die höchste begrenzt nur die Planung. Die Tabelle **Schreibvorgänge je Tag** zählt für die letzten 7
Tage die Schreibvorgänge (normal, Wiederanlauf, Nachführen, Sperre an/aus) und die Kompressor-Stopps im
Heizbetrieb – zum Vergleich mit dem Budget von 48 normalen und 24 Schreibvorgängen für Wiederanlauf und
Nachführen je
Tag. Schon bei „Nur Lernen“ gilt dabei der **Mindestabstand** zwischen zwei Schreibvorgängen auf den Stellwert
(aus dem Geräteprofil, bei der HPSU 5 Minuten, für Schutzschritte – Wiederanlauf und Nachführen – 2 Minuten): Die
erste Änderung nach einer Ruhepause geht sofort hinaus, weitere Änderungen in dieser Zeit merkt Sunflow
nur, und nach Ablauf schreibt es den letzten Wert, falls er noch abweicht (ein normaler Wert um mehr als
die Totzone, ein Schutzschritt bei jeder Anhebung). Ein wartender Wert wird als „ausstehend … würde um …
geschrieben“ angezeigt. Ebenso gilt schon bei „Nur Lernen“ das **Budget** (aus dem Geräteprofil, bei der HPSU
48 Schreibvorgänge je Tag, dazu 24 nur für Schutzschritte, höchstens 6 in jeder Stunde; der Tag folgt der
Zeitzone von Home Assistant): Sunflow zählt dafür virtuell aus den aufgezeichneten Schreibvorgängen, der
Zähler für echte EEPROM-Schreibvorgänge bleibt unberührt; bei aktivem Schreiben zählen die echten
Schreibvorgänge aus diesem Zähler. Ist das Tagesbudget erschöpft, wartet ein
normaler Wert („ausstehend … wartet: Tagesbudget erschöpft“) bis zum nächsten Tag; Schutzschritte gehen
über das Notkontingent weiter. Ist auch dieses erschöpft oder die Höchstzahl je Stunde erreicht, wartet
auch ein Schutzschritt (Warnung im Journal). Das Journal vermerkt jede Art
der Erschöpfung einmal am Tag. Die Kachel **Budget heute** (bei „Nur Lernen“ gezählt, was Sunflow schreiben würde) zeigt den Verbrauch des Tages, das
übrige Notkontingent und die letzte Stunde. Die Taste **Jetzt schreiben** überspringt den Mindestabstand
für den ausstehenden Wert (nicht das Budget) und wird bei „Nur Lernen“ nicht angeboten; geht der Wert nicht durch,
steht das darunter und im Journal. Die
Raumthermostat-Sperre zählt nicht ins Budget und nicht zum Mindestabstand: Die HPSU legt diesen Eingang
nicht im EEPROM ab; gegen Takten gilt ihre Mindestdauer.

**Fremde Schreiber:** Ändert sich Max T-Vorlauf (bei „Witterungsgeführt“ auch Heizkurve oder Raumsoll 1) an der Wärmepumpe, ohne dass Sunflow geschrieben hat
(Automation, Skript, Dashboard der Integration, von Hand), meldet Sunflow das als Warnung im Journal – einmal, solange
solche Änderungen aufeinander folgen; weitere zählt es nur. Erst 24 Stunden nach der letzten Änderung gilt
das als beendet (Eintrag im Journal); bis dahin nennt auch die Zusammenfassung der Einrichtung die
Wärmepumpe. Sunflow geht danach vom neuen Wert aus (bei „Nur Lernen“ auch für die gedachten Schreibvorgänge)
und wartet den Mindestabstand ab, bevor es selbst wieder schreibt; fremde Änderungen zählen nicht in sein
Budget.

**Haus:** Raumtemperaturen (einer oder mehrere Sensoren, wahlweise gewichtet, z. B. nach Fläche)
und optional die Wärme ins Haus (z. B. ein Wärmemengenzähler der Heizung, sonst die Wärme der
Wärmepumpe). Der **Heizflächentyp** (Fußbodenheizung, gemischt, Heizkörper; Standard Fußboden) gibt den
Startwert der Heizkurve (solange keine Startwerte gesetzt sind und die Wärmepumpe keinen liefert), den
Startwert für die Trägheit des Hauses (100, 60 bzw. 30 Stunden je Kelvin) und wie weit die Regelung in der
Wetterprognose vorausschaut (3, 2 bzw. 1 Stunde) vor; die gemessenen Daten bleiben erhalten. Die **Außentemperatur** ist wählbar: automatisch (eigener Sensor unter Lernquellen, sonst
der Sensor der Wärmepumpe), der Außentemperatur-Sensor der Wärmepumpe, der Fühler ihres Außengeräts
(HPSU: TA2) oder nur der eigene Sensor. Liefert der gewählte Sensor nichts mehr, steht das oben auf der Seite und im
Journal: Sunflow berechnet dann kein Vorlauf-Ziel und lässt den Stellwert stehen. Sunflow lernt daraus ein einfaches Wärmemodell des Hauses aus den
Stundenwerten der letzten vier Wochen. Stunden, in denen die Wärmepumpe Warmwasser bereitet oder
abgetaut hat, lässt es aus – deren Wärme ging nicht ins Haus. Die Stundenwerte kommen zuerst aus den
Stundenmitteln von Home Assistant; sobald die Aufzeichnung der Wärmepumpe mindestens 7 Tage mit
gültigem Heizbetrieb enthält (je Tag mindestens 1 Stunde), aus deren 5-Minuten-Werten – dann ohne
Stunden mit Warmwasser, Abtauen, Nachlauf oder schnellen Änderungen. Umgestellt wird erst, wenn das Modell daraus
nicht schlechter ist; danach bleibt es dabei. Welche Quelle gilt, steht unter „Gelernt“:

| Gelernt | Bedeutung |
|---|---|
| Zeitkonstante | Stunden, bis zwei Drittel des Unterschieds nach außen weg sind |
| Abkühlung bei 0 °C außen | wie viel Kelvin pro Stunde es bei 20 °C innen ohne Heizung und Sonne verliert |
| Wärmeverlust | Heizleistung je Kelvin Unterschied (nur mit Wärmemessung) |
| Wärmespeicher | Wärme für 1 K wärmer im ganzen Haus (nur mit Wärmemessung) |
| Sonne | Erwärmung bei voller Sonne (mit Helligkeit unter Lernquellen) |

Die letzten zwei Tage hält Sunflow zurück und rechnet sie jeden Tag neu vom Messwert aus; als
zuverlässig gilt das Modell erst, wenn es dabei besser ist als „die Temperatur bleibt gleich“ und
die Werte plausibel sind (ab 7 Tagen). Ein Diagramm zeigt die letzte Woche gemessen und vom Modell
erwartet. Räume, deren Temperatur viel stärker springt als die der anderen (Sonne, Heizkörper,
Fenster am Sensor), werden genannt.

## Verbraucher

![Verbraucher](images/settings-consumers.png)

Standard-Vorgaben für Wallboxen ohne zugeordnete Fahrzeuge, Warmwasser und eigene Verbraucher:

- **Planung**: Kostenoptimal (PV-Überschuss oder günstige Zeiten), Nur PV-Überschuss (nie aus
  dem Netz oder dem Hausspeicher) oder Schnellstmöglich (sofort mit voller Leistung).
- **Ziel**: Ladestand oder Temperatur; leer übernimmt Sunflow den Wert aus evcc. Ein aktiver
  evcc-Ladeplan hat Vorrang.
- **Höchstes Ziel von Hand**: bis zu diesem Wert lässt sich das Ziel in Steuerung und Live
  wählen, auch mit dem Drehregler; Sunflow lehnt höhere Werte ab. Leer: 60 °C beim Warmwasser
  (darüber Verbrühungsgefahr am Wasserhahn), 100 % beim Auto.
- **Auto nicht rechtzeitig fertig:** War es mindestens zwei Stunden vorher angesteckt und steht es zur
  Uhrzeit noch da, lädt es bis zu zwei Stunden so schnell wie möglich weiter; danach gilt die Uhrzeit des
  nächsten Tages. „Nur PV“ lädt auch dann nur mit Sonne.
- **Fertig bis (täglich)**: leer heißt bis zum Ende des Plans bzw. innerhalb von 24 h, bei eigenen
  Verbrauchern mit einem Energiebedarf pro Tag bis Mitternacht.
- **Strom aus dem Hausspeicher**: ob der Speicher in diesen Verbraucher entladen darf.
- **Alternative Wärmequelle** (Warmwasser): Preis je kWh Wärme aus Fernwärme, Gas o. Ä.
  Elektrisch geheizt wird nur, wenn es günstiger ist. Ausnahme: „Sofort“ in der Steuerung heizt trotzdem,
  bis das Ziel erreicht ist.
- **Legionellenschutz** (Warmwasser, aus, bis du ihn einschaltest): heizt den Speicher spätestens nach der
  eingestellten Zahl von Tagen auf die eingestellte Temperatur (üblich: 60 °C, alle 7 Tage). Sobald die Frist im
  Plan liegt, legt Sunflow den Lauf in die günstigsten zusammenhängenden Stunden davor, möglichst mit
  PV-Überschuss, notfalls mit Netzstrom – auch bei „Nur PV-Überschuss“ und mit einer alternativen Wärmequelle.
  Es zählt die gemessene Temperatur: War der Speicher ohnehin so heiß, beginnt die Frist neu. Nach dem Einschalten
  läuft er innerhalb eines Tages zum ersten Mal. Sunflow muss das Gerät steuern, und Thermostat oder Grenze in evcc
  müssen die Temperatur zulassen; wird sie nicht erreicht, steht eine Warnung im Plan. Gemessen wird nur an
  der Stelle des Fühlers, Leitungen heizt Sunflow nicht durch. Über 60 °C droht Verbrühung am Wasserhahn:
  nur mit Mischer einschalten.

Sunflow lernt, wann und wie viel Warmwasser verbraucht wird (je Stunde, Werktag und Wochenende
getrennt, ab einer Woche Daten), und heizt ohne eingestellte Bereitzeit bis zur gewohnten
Hauptverbrauchszeit.
Erwärmt sich der Speicher regelmäßig ohne den eigenen Heizstab (Fernwärme, Gas), lernt Sunflow
die Temperatur, bei der diese Wärmequelle einsetzt; die Temperatur-Prognose fällt nicht darunter.

## Tarif & Prognose

![Tarif und Prognose](images/settings-sources.png)

Bezugspreis, PV-Prognose je Fläche und Einspeisevergütung je Wechselrichter. Siehe
[Installation und Einrichtung](installation.md#6-tarif--prognose) und [Strompreise](strompreise.md).

## Planung

![Planung](images/settings-standards.png)

Wie Sunflow den Hausspeicher plant. Hintergründe stehen unter [So plant Sunflow](planung.md).

| Einstellung | Bedeutung |
|---|---|
| Strategie | Ausgewogen, Möglichst viel PV aufnehmen, Möglichst autark oder Speichernutzung. „Was macht …?“ klappt die Erklärung auf. |
| Ladegrenze im Alltag | Höher lädt Sunflow nur für eine fällige Vollladung. 100 % = keine Grenze. Speicher, die das Laden nicht begrenzen können, nennt die Seite darunter: Dort gilt sie nur für das Laden aus dem Netz. |
| Ladegrenze gilt | „immer“ oder „außer vor Schlechtwetter-Tagen“: Ist in der Vorschau (morgen bis 5 Tage) ein Tag mit weniger PV als Verbrauch, darf kostenloser PV-Strom den Speicher über die Grenze füllen. Aus dem Netz lädt er nur dann darüber, wenn an dem Tag mehr fehlt, als der Speicher zwischen Reserve und Grenze hält. Liegt er abends schon über der Grenze, lädt er in dieser Nacht nicht aus dem Netz. |
| Voll laden alle … Tage | Zum Ausgleichen und Kalibrieren der Zellen, bevorzugt mit PV; reicht sie nicht, im nächsten günstigen Tarif, nach dem am Folgetag nichts eingespeist würde. Leer = nie gezielt. |
| Spätestens nach … aus dem Netz | War der Speicher so lange nicht voll (z. B. im Winter), lädt Sunflow ihn zur günstigsten Zeit aus dem Netz voll. |
| Alterung bei hohem Ladestand | Jede kWh über der Schwelle (Vorgabe 80 %) kostet je Stunde einen kleinen Betrag (Vorgabe 0,1 ct). Sunflow lädt dann möglichst kurz vor dem Bedarf. Abschaltbar. |
| Notstrom-Reserve | Gilt in jeder Strategie: Im Alltag plant Sunflow den Speicher nie unter diesen Stand. Liegt er darunter, lädt Sunflow ihn vorrangig wieder auf, aus dem Netz, wenn das erlaubt ist, unabhängig vom Preis; nur einen Prozentpunkt darunter (z. B. durch den Eigenverbrauch des Speichers) wartet er auf günstigere Stunden. **Bei sicherer Prognose unterschreiten**: tagsüber in der PV-Phase bis zum tiefsten Stand, soweit die pessimistische PV-Prognose (P10) den Speicher am selben Tag sicher wieder auf die Reserve bringt (z. B. große Verbraucher am Morgen ohne sofortigen Netzbezug). Für den Verbrauch rechnet Sunflow dabei 25 % mehr als erwartet; der tiefste Stand ist anfangs 10 %. |
| Hausverbrauch pro Tag | Startwert, solange weniger als 7 Tage Verlauf vorliegen. |
| Großverbraucher ausklammern ab | Stunden mit mehr Hausverbrauch (z. B. Backofen, Sauna) zählen nicht zur Lastprognose. Steuerbare Verbraucher rechnet Sunflow ohnehin heraus. |
| Kurzbezeichnung Speicher | Je Speicher unter Geräte → Speicher, bis 8 Zeichen; erscheint bei mehreren Speichern in Live und Plan. Ohne: das erste Wort des Namens. |
| Verschleißkosten Speicher | Je Speicher unter Geräte → Speicher: direkt in ct/kWh oder aus Anschaffungspreis, Zyklen, Entladetiefe und Restkapazität berechnet; dazu der Schalter „In der Planung berücksichtigen“. Verhindert Zyklen für Kleinstbeträge. |
| Laden aus dem Netz | Erlaubt, wenn es sich rechnet. |
| PV-Prognose anpassen | Lernt aus Messwerten je Stunde und Bewölkung, Details unter Analyse. |
| Nach Sonnenstand korrigieren (Test) | Für Flächen mit Solcast-Historie: Korrektur je Sonnenhöhe und -richtung, aus bis zu zwei Jahren gelernt (einmal am Tag); erkennt Verschattung, die mit der Jahreszeit wandert. Ersetzt die Korrektur nach Uhrzeit für Flächen, deren Modell aus mindestens 60 Tagen gelernt hat und im Backtest besser ist. Backtest und Verschattungskarte unter Analyse. |
| Feste Einspeisegrenze | Mehr lässt die Anlage nicht ins Netz, z. B. 60 % der Modulleistung nach dem Solarspitzengesetz (neue Anlagen ohne Steuerbox). Die Grenze hält der Wechselrichter selbst ein, Sunflow regelt hier nichts. PV darüber geht verloren, wenn sie niemand verbraucht oder speichert: Sunflow hält dafür Platz im Speicher frei, legt Verbraucher in diese Stunden und rechnet nur mit der Einspeisung bis zur Grenze. Der Plan zeigt, was trotzdem verloren geht. Leer: keine. |
| Netzdienlich | Einspeise- und Bezugsspitzen über den eingestellten Grenzen vermeiden, wo es wenig kostet. Ein weiches Ziel, keine harte Grenze. Dazu wahlweise **nach dem Börsenpreis laden und entladen**, auch mit festem Tarif; Kosten und Verschleiß gehen vor, der Börsenpreis wählt nur unter gleich teuren Plänen (siehe [Planung](planung.md#nach-dem-börsenpreis)). |
| Unsichere PV-Prognose | Vorsichtig plant mehr mit dem schlechten Fall der Prognose (Solcast p10). |
| Wetter für die Bewölkung | Wetter-Entität für das Lernen je Bewölkung. |

Alle Änderungen gelten sofort, Zahlen, sobald du das Feld verlässt oder Enter drückst. Danach plant Sunflow neu; „Gespeichert“ bestätigt es kurz.

**Lernquellen** (optional): Zusätzliche Sensoren machen die gelernten Prognosen genauer. Keiner
ist nötig. Sunflow schlägt Sensoren anhand ihrer Geräteklasse oder Einheit vor; die eigenen
Temperaturen von Wechselrichter und Speicher stehen nicht in der Liste. Unter jeder Auswahl steht,
wie weit Home Assistant die Werte zurück aufhebt. Sensoren ohne `state_class` haben keine
Langzeitstatistik, nur den Verlauf des Recorders.

Jede gewählte Quelle wird auf Plausibilität geprüft (bis zu 100 Tage). Werte außerhalb des
physikalisch Möglichen, kurze Ausreißer gegenüber den Nachbarwerten und Werte, die sich
unplausibel lange nicht ändern (hängender Sensor), lässt das Lernen weg; Ausfälle bis 30 Minuten
werden überbrückt, längere bleiben Lücken. Zeiten, in denen Home Assistant selbst nicht
aufgezeichnet hat (erkannt an der Netzleistung), zählen nicht mit, bei Optimierern auch nicht die
Zeit mit der Sonne unter 5° (sie schlafen ohne Licht). Unter der Auswahl steht der
plausible Anteil; unter 80 % ist er hervorgehoben. In Home Assistant ändert sich nichts.

| Quelle | Wofür |
|---|---|
| Außentemperatur | Im Schatten gemessen; Heizanteil am Hausverbrauch und Modultemperatur. Ohne: Temperatur der Wetter-Entität. |
| Luftfeuchte draußen | Mit der Temperatur: Tau und Reif auf den Modulen. |
| Helligkeit oder Einstrahlung | Wie hell es tatsächlich war (lx oder W/m²); trennt Wolken von Verschattung, auch rückwirkend. |
| Niederschlag | Erkennung von Schnee auf den Modulen. |
| Modultemperatur je Dachfläche | Warme Module liefern weniger. Hat die Fläche Optimierer (über ihre Strings zugeordnet), nimmt Sunflow ohne eigene Wahl das Mittel ihrer Temperaturen; sonst aus Außentemperatur und Einstrahlung geschätzt. |

**Besondere Tage** (optional): Kalender und Personen aus Home Assistant, die sagen, wann der
Verbrauch anders ist. Je Kalender wählst du, was seine Termine bedeuten, und auf Wunsch einen Text,
den der Titel enthalten muss: So kann ein Familienkalender mehrere Zeilen haben, etwa „Homeoffice“
und „Urlaub“. Darunter steht, wie viele Tage Sunflow gefunden hat.

| Bedeutung | Wirkung |
|---|---|
| freier Tag | Zählt wie ein Wochenende: Feiertage (Integration *Holiday*), Schulferien, Urlaub zu Hause. |
| Arbeitstag, alle anderen frei | Für den Kalender der Integration *Workday*, der die Arbeitstage enthält. |
| Homeoffice | Eigener gelernter Verbrauch tagsüber. |
| niemand zu Hause | Verbrauch des leeren Hauses. Ist laut Anwesenheit noch jemand da, beginnt die Abwesenheit frühestens in 6 Stunden. |

Termine mit Uhrzeit zählen für einen Tag, wenn sie mindestens 4 Stunden davon abdecken.

Unter **Anwesenheit** wählst du Personen. Sind alle einen ganzen Tag weg, plant Sunflow die nächsten
24 Stunden mit dem leeren Haus, bis jemand zurückkommt. Aufgezeichnet wird nur, wie viele der
gewählten Personen zu Hause sind, ab dem Tag der Auswahl.

## Anzeige

![Anzeige](images/settings-display.png)

- **Wetter in der Live-Ansicht**: für Handy und für Tablet/Computer getrennt ausblendbar. Ist es
  überall aus, fragt Sunflow die Wettervorhersage dafür nicht ab.
- **Seite „Grundstück“**: die Seite mit dem Grundstück als 3D-Szene im Menü zeigen oder ausblenden.
  Ausgeblendet bleibt die Szene gespeichert.
- **Klimadaten von PVGIS**: erlaubt Sunflow, für die Ertragsschätzung auf der Seite „Grundstück“
  den Dienst PVGIS der Europäischen Kommission zu fragen. Gesendet werden der Standort des
  Grundstücks, auf etwa einen Kilometer gerundet, sowie Neigung und Richtung jeder PV-Fläche, und
  nur auf einen Klick dort. Anfangs aus; ohne Haken fragt Sunflow nichts ab.
- **Sprache**: „Wie Home Assistant“ (Standard: Deutsch, wenn Home Assistant auf Deutsch steht, sonst
  Englisch), „Deutsch“ oder „English“. Gilt für die Oberfläche und für Meldungen wie Planhinweise
  und Empfehlungen. Die Seite lädt danach neu.
- **Menü**: Hauptmenü oben (Standard) oder links, Untermenü der Bereiche links (Standard) oder oben (zum
  Aufklappen, als zweite Zeile im Rahmen des Hauptmenüs oder abgetrennt über der Seite), für Tablet und Computer (siehe [Bedienung](bedienung.md)); auf dem Handy steht das Hauptmenü unten. Gilt in
  jedem Browser; mit „nur in diesem Browser“ behält dieser Browser eine eigene Wahl.
  Darunter: Bereiche ausblenden, auf einer Seite zusammenfassen und ordnen (für jeden Browser).
- **Erklärtexte**: „Im Text zeigen“, „Ausblenden – ein ? zeigt sie an ihrer Stelle“ oder „Ausblenden –
  ein ? zeigt sie in einer Spalte rechts“ (siehe [Bedienung](bedienung.md)). Gilt nur für diesen Browser.
- **Farbschema**: „Wie Home Assistant“ (Standard: hell oder dunkel wie das Thema von Home Assistant,
  ohne Home Assistant wie das Gerät), „Hell“ oder „Dunkel“. Gilt nur für diesen Browser.
- **Hausbilder in der Live-Ansicht**: wo die Ansichten „Haus“ und „3D“ Strings, Wechselrichter und
  Verbraucher zeigen. Standard ist überall „Automatisch“: Strings verteilen sich nach den Namen
  ihrer Prognose-Flächen („Nord“, „Carport“ …) auf die Dachflächen, Verbraucher werden nach Art und
  Namen erkannt (Wärmepumpe, Warmwasser, Waschmaschine …). Abweichend wählbar sind je String die
  Dachfläche (oder „nicht zeigen“), welche Anlage auf welchem der beiden Wechselrichterplätze hängt
  und je Verbraucher die Figur (oder „nur im Hausverbrauch“).

## Übersicht

Fasst Geräte, Tarif und Prognose zusammen und markiert, was noch fehlt (siehe
[Installation und Einrichtung](installation.md#8-übersicht)).
