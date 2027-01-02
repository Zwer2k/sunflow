# Bedienung

**Deutsch** · [English](en/user-interface.md)

Oben wählst du eine der sechs Ansichten: **Live**, **Steuerung**, **Planung**, **Analyse**,
**Statistik** und **Einstellungen**. Auf dem Handy liegen sie mit Symbol und Namen am unteren Rand. Eine Zahl an „Analyse“
zeigt offene Empfehlungen. Dazu kommt **Grundstück**, die 3D-Szene mit eigener Anleitung:
[Grundstück](grundstueck.md).

Steuerung, Planung, Analyse, Statistik und Einstellungen sind in **Bereiche** unterteilt, jeder eine
eigene Seite:

| Ansicht | Bereiche |
|---|---|
| Steuerung | Hausspeicher, je Verbraucher und je Wärmepumpe (mit ihrem Protokoll), Priorität, Protokoll, Geänderte Einstellungen |
| Planung | Überblick, Geplante Steuerung, Steuerbare Verbraucher, Speicher, PV & Verbrauch, Raumheizung, Kosten & Preise |
| Analyse | Empfehlungen, Energiebilanz, Stromkosten, Rückblick, Speicher, PV, Lernen, Wärmepumpe, Technik |
| Statistik | Verlauf, Aufteilung, Verbraucher & Fahrzeuge, Ladevorgänge, Heizen |

Wo die Menüs auf Tablet und Computer stehen, wählst du unter Einstellungen → Anzeige → **Menü**: das
**Hauptmenü** oben (als Leiste) oder links (als Spalte), das **Untermenü der Bereiche** oben oder links
(als Spalte neben der Seite). Stehen beide oben, hast du für das Untermenü drei Möglichkeiten:

- **„oben, zum Aufklappen“**: Es klappt unter dem Eintrag der Ansicht auf, mit der Maus beim Zeigen oder
  Klicken, sonst beim Antippen. Die Seite wechselt erst mit der Wahl eines Bereichs. Auf breiten
  Bildschirmen nennt der Eintrag den geöffneten Bereich.
- **„oben, als zweite Zeile“**: Die Bereiche der geöffneten Ansicht stehen ständig sichtbar unter dem
  Hauptmenü, im selben Rahmen. Ein Klick im Hauptmenü öffnet die Ansicht direkt.
- **„oben, abgetrennt über der Seite“**: Die Bereiche stehen als eigene Leiste über der Seite.

Steht nur das Untermenü oben, bilden die Bereiche Reiter über der Seite. Stehen beide links, klappen die Bereiche in der
Spalte des Hauptmenüs unter der geöffneten Ansicht auf. Ein Hauptmenü links lässt sich mit dem Knopf an
seinem Fuß auf Symbole einklappen (jeder Browser merkt sich das); die Bereiche stehen dann als Spalte
neben der Seite. Die Wahl gilt in jedem Browser; mit „nur in diesem Browser“ behält ein Browser eine
eigene. Auf dem Handy steht das Hauptmenü immer unten und die Bereiche als Zeile über der Seite.

Darunter legt **„Bereiche auswählen, zusammenfassen und ordnen“** das Untermenü jeder Ansicht fest. Ein
Bereich ohne Haken fehlt im Menü; „Suchen und springen“ und Links öffnen ihn weiter. „Sunflow steuert“ ist
unter „Steuerung“ zunächst ausgeblendet, es steht in den Einstellungen. Bereiche lassen sich auf eine Seite
legen: „mit darüber“ stellt einen Bereich unter den vorigen, die Pfeile ändern die Reihenfolge, „Alles auf
eine Seite“ fasst alle zusammen (dann entfällt das Untermenü). So stehen zum Beispiel unter „Planung“ die
Diagramme von Speicher, PV & Verbrauch und Kosten untereinander und zeigen denselben Zeitraum. Einem
zusammengefassten Eintrag kannst du einen eigenen Namen geben. Unter „Steuerung“ hat jeder
Verbraucher und jede Wärmepumpe einen Eintrag; mit „alle auf einer Seite“ stehen sie stattdessen nebeneinander,
je nach Breite in bis zu drei Spalten (einstellbar 1 bis 3), ebenso wenn sie mit anderen Bereichen zusammengefasst sind. Außerdem lässt sich das
Protokoll abwählen, das bei Hausspeicher, Verbrauchern und Wärmepumpen unter der jeweiligen Steuerung steht;
dieselben Einträge zeigt der Bereich „Protokoll“. Das gilt in jedem Browser.

„Raumheizung“ (Planung), „Wärmepumpe“ (Analyse) und „Heizen“ (Statistik) gibt es nur, wenn eine Wärmepumpe
eingerichtet ist.

Die geöffnete Ansicht steht mit ihrem Bereich in der Adresse (z. B. `#/plan/costs`, `#/setup/devices`): Neu laden bleibt auf
der Seite, der Zurück-Knopf des Browsers führt zur vorherigen Ansicht, und eine Seite lässt sich als
Lesezeichen ablegen.

Rechts in der Menüleiste (am PC):

- **Was Sunflow gerade tut**: „Steuert“ (grün – Sunflow steuert Geräte), „Pausiert“ (gelb, der Grund
  steht im Tooltip), „Vorschau“ (Sunflow steuert nichts, die Planung zeigt nur, was es tun würde)
  oder „Offline“ (keine Verbindung zu Home Assistant). Ein Klick öffnet „Sunflow steuert“ mit den Schaltern. Auf dem Handy
  zeigt ein farbiger Punkt am Symbol „Steuerung“ dasselbe.
- **Suchen und springen** (Lupe, **Strg+K** bzw. **⌘K**, oder **/** außerhalb von Eingabefeldern):
  findet Ansichten, die Abschnitte aller Ansichten (z. B. „Protokoll“ unter Steuerung, „Kostenverlauf“
  unter Planung, „Wirkungsgrade“ unter Analyse, „Ladevorgänge“ unter Statistik), Bereiche der
  Einstellungen, einzelne Einstellungen und Geräte – auch mit Tippfehlern und verwandten Wörtern –
  und springt dorthin; der Abschnitt wird kurz hervorgehoben. Von hier lassen sich auch das Farbschema, die
  Erklärtexte und der Expertenmodus umschalten. Pfeiltasten wählen, Enter öffnet, Esc schließt.

Zwei Schalter blenden in allen Ansichten aus, was du nicht mehr brauchst; jeder Browser merkt sich
seine Wahl, beide sind anfangs an. Sie erscheinen nur, wo es etwas auszublenden gibt (Erklärtexte
überall außer Live, Empfehlungen nur unter Analyse), am PC ganz rechts in der Menüleiste, auf dem
Handy ganz rechts in der Zeile mit dem Titel der Ansicht (z. B. „Steuerung“):

- **?** – Erklärtexte (Beschreibungen unter Überschriften und Feldern, „Was macht …?“). An ihrer
  Stelle bleibt ein kleines ?, das genau diesen Text per Klick ein- und wieder ausblendet; gehört der
  Text als Absatz zu einer Überschrift, steht das ? hinter der Überschrift und der Text darunter, auch wenn neben der Überschrift
  Knöpfe stehen (z. B. „Verlauf und Prognose“); Kartentitel in den Einstellungen zählen als
  Überschrift, und hinter ihnen stehen alle Erklärungen der Karte, die zu keinem Feld gehören.
  Aufklappbare Erklärungen („Was macht …?“) öffnet das ? gleich ganz; bei den Strategien steht es
  hinter dem Namen der Strategie, bei Eingabefeldern hinter ihrer Bezeichnung (der Text bleibt
  unter dem Feld). Die eingeklappte Erklärung der aktiven Strategie unter „Steuerung → Hausspeicher“
  bleibt immer sichtbar.
- **Glühbirne** – Empfehlungen unter „Analyse“ und ihre Zahl an „Analyse“.

Unter Einstellungen → Anzeige → **Erklärtexte** lässt sich wählen, wohin ein ausgeblendeter Text
geht: an seine Stelle (wie oben) oder in eine **Spalte rechts**. Dort steht dann die Erklärung zum
zuletzt angeklickten ? und darunter, worum es auf der geöffneten Seite geht. Ab etwa 1280 Pixel Breite
steht die Spalte immer neben der Seite, schmaler fährt sie beim Klick herein, auf dem Handy als Blatt
von unten. Erklärungen mit eigenen Knöpfen oder Links öffnen sich immer an ihrer Stelle.

Hell oder dunkel richtet sich nach dem Design von Home Assistant (im Profil gewählt oder mit der
Sonne wechselnd); allein im Browser geöffnet nach der Einstellung des Geräts.

## Live

![Live](images/live.png)

Der Energiefluss zeigt, was gerade fließt: PV (oben, mit einem Kreis je String), Netz,
Hausspeicher, Haus und die steuerbaren Verbraucher wie Wallbox und Warmwasser. Bewegte Linien
zeigen, wohin die Energie gerade fließt.

Rechts unter dem Energiefluss wählst du die Ansicht, jeder Browser merkt sich seine. Auf dem Handy
ist das ein Knopf mit dem Symbol der aktuellen Ansicht ganz rechts in der Titelzeile „Live“, der die
Auswahl öffnet. Die Zeile unter dem Energiefluss (Verluste), die
Schnellsteuerung und die Tageswerte bleiben auf dem Handy beim Scrollen unten über der Menüleiste
stehen, solange sie höchstens 60 % des Bildschirms brauchen:

- **Diagramm**: die große Grafik mit Strings und bewegten Linien.
- **Balken**: zwei flache Balken „Woher“ (PV, Speicher, Netzbezug) und „Wohin“ (Haus,
  Verbraucher, Speicher, Einspeisung), jeder über die ganze Breite, mit den Werten darunter; der
  Ladestand des Speichers und ob er lädt steht in der Zeile darunter. Passt neben die Schnellsteuerung.
- **Kacheln**: eine kleine Kachel je Teil und Verbraucher mit Leistung, Zustand und Ladestand;
  zeigt auch mehr als vier Verbraucher.
- **Haus**: die Anlage als bewegtes Bild – Sonne (heller und schneller mit mehr PV) oder Mond und
  Sterne, Wolken nach dem Wetter, Module auf dem Dach, Strommast, Speicher mit Füllstand,
  Warmwasserspeicher in seiner Temperaturfarbe, Carport mit Wallbox und Auto. Leuchtende Ströme
  laufen vom Wechselrichter zu jedem Teil, dicker und schneller mit mehr Leistung. „Bewegung
  reduzieren“ im System schaltet die Bewegung ab.
- **3D**: die Anlage als räumliche Zeichnung mit Beschriftungen wie in einem Prospekt. Bis zu vier
  Dachflächen (Hausdach Süd, die Nordseite angedeutet hinter dem First, Anbau, Carport), bis zu
  zwei Wechselrichter mit je bis zu zwei Speichern darunter, Netzanschluss, bis zu zwei Autos mit
  Wallbox unter dem Carport. Die
  Strings kommen über ihre Prognosefläche auf das Dach: Heißt die Fläche z. B. „Nord…“ oder
  „Carport“, landet sie dort, sonst der Reihe nach. E-Bike (hinten in der Nordecke), Wärmepumpe, Warmwasserspeicher,
  Waschmaschine, Trockner und Herd erscheinen nur, wenn sie als Verbraucher mit Leistungsmessung
  eingerichtet sind (erkannt am Namen); die Geräte im Haus sieht man durchs große Fenster.
- **Grundstück**: die 3D-Szene des Grundstücks (Seite „Grundstück“) mit ihren Live-Werten, in deiner
  gespeicherten Ansicht. Sie rechnet am meisten von allen Ansichten, aber nur, solange sie gewählt und
  zu sehen ist; „Bewegung der Energie: sparsam“ beim Grundstück entlastet schwache Geräte.

- **Haus** zeigt den Verbrauch ohne die steuerbaren Verbraucher, darunter „gesamt“ mit ihnen.
- **Speicher** zeigt Leistung, Richtung und Ladestand; der Ring ist der Ladestand. Meldet der
  Speicher Werte je Modul, steht die Anzahl der Module am Kreis, und ein Klick öffnet sie:
  - **Jetzt**: die Module als Turm, jedes mit Ladestand als Füllung. Welche Werte erscheinen
    (Ladestand, Spannung, Strom, Temperatur, Zellspreizung, SOH, Zyklen, Kapazität), lässt sich
    ein- und ausblenden. Markiert werden ein Ladestand, der 10 Prozentpunkte oder mehr vom
    Durchschnitt der Module abweicht, sowie gemeldete Alarme, Schutzabschaltungen und Fehler.
  - **Tagesverlauf**: Ladestand, Strom, Temperatur (wärmster Fühler) und Zellspreizung je Modul
    über einen Tag. Auseinanderlaufende Ladestände zeigen ein Ungleichgewicht, eine wachsende
    Zellspreizung eine schwache Zelle oder fehlendes Balancing.

  Welche Speicher Werte je Modul liefern, beschreiben die Modul-Profile (siehe
  [Geräte](geraete.md#ein-gerät-fehlt-oder-ist-geprüft)); heute Sofar BTS, Huawei LUNA2000 (je Pack) und SolarEdge-Speicher.
  Werte, die eine Integration nicht hat, fehlen einfach.
- **Wallbox** zeigt Ladeleistung und Ladestand des erkannten Autos.
- **PV-Strings**: Die Zahl am Kreis ist die Anzahl der Optimierer. Ein Klick öffnet die
  Modul-Optimierer des Strings mit ihren aktuellen Werten (siehe [Optimierer](optimierer.md)).

  <details><summary>Beispiel: Optimierer eines Huawei-Strings</summary>

  ![Optimierer in der Live-Ansicht](images/live-optimizers.png)

  </details>
- **Wetter**: aktuelle Bedingungen und Vorhersage, umschaltbar zwischen Stunden und Tagen;
  wischen oder mit den Pfeilen blättern. Unter [Einstellungen → Anzeige](einstellungen.md#anzeige)
  lässt es sich ausblenden.
- **Schnellsteuerung** (am PC rechts neben dem Energiefluss, der links 60 % der Breite nimmt; auf dem Handy darunter): je Verbraucher, den du unter Steuerung mit der
  Stecknadel angeheftet hast, eine Zeile mit Leistung, Ladestand und Ladefenster (Beginn des nächsten, Ende des laufenden) und den
  Betriebsarten als kleine Knöpfe: € Kostenoptimal, PV Nur PV, ⚡ Sofort, ⏸ Pause. Jeder
  Verbraucher steht in einer Zeile; passen die Knöpfe bei einem nicht hinein (z. B. auf dem Handy),
  zeigt bei allen ein Knopf die aktuelle Betriebsart und öffnet die Auswahl. Diese Knöpfe sind in
  allen Zeilen gleich breit, ebenso die Ziel-Knöpfe; die Einträge einer Auswahl stehen in einer Zeile. Ein Wechsel gilt bis Mitternacht.
  Ein ⚠ zeigt einen Fehler oder eine Warnung der Steuerung (Text beim Darüberfahren, ausführlich unter Steuerung),
  „nur geplant“ ein Gerät, das Sunflow nicht steuert. Bei „Akku laden“ ohne Steckersensor schaltet 🔌 „jetzt eingesteckt“. An der
  Wallbox zeigt ein Knopf mit Auto-Symbol die Auswahl – „erkennen“ oder das gewählte Fahrzeug –
  und öffnet die Liste; 🎯 zeigt das Ziel (Ladestand oder Temperatur) und öffnet einen
  Drehregler für einen beliebigen Wert bis zum
  [höchsten Ziel von Hand](einstellungen.md#verbraucher), „Standard“ (mit seinem Wert) nimmt die
  Änderung zurück. Ohne
  angeheftete Verbraucher erscheint der Block nicht.
- **Heute** fasst die Energiezähler zusammen: PV erzeugt, verbraucht, Netzbezug, eingespeist,
  Verluste von Wechselrichter und Speicher, Autarkie und Eigenverbrauch. Hat ein Wechselrichter
  keinen eigenen Ertragszähler (oder einen, der wie bei SolarEdge StorEdge auch die Entladung des
  Speichers mitzählt), nimmt Sunflow für PV erzeugt seine eigenen Zähler der PV-Strings aus der
  Integration.
- **Verluste Wechselrichter/Speicher** (unter dem Energiefluss, Mittel der letzten Minuten):
  Bilanz aus PV, Netz und Speicher minus gemessenem Hausverbrauch, also Wandlungsverluste und
  Eigenverbrauch der Geräte. Unter **Heute** enthält der Wert auch den Eigenverbrauch des
  Speichers (aus dem Ladestand) und keine Zählerabweichung; die steht als eigene Kachel daneben. Das Energie-Dashboard von Home Assistant zählt sie zum Hausverbrauch;
  deshalb zeigt es mehr Verbrauch und mehr Autarkie als Sunflow. Nur mit einem Verbrauchszähler
  bzw. einer Verbrauchsmessung.

<img src="images/live-mobile.png" alt="Live auf dem Handy" width="300">

## Steuerung

![Steuerung](images/control.png)

Hier greifst du in den Plan ein. Strategie, Ziel und Speichermodus gelten vorübergehend, danach
gilt wieder der Standard aus den Einstellungen. Beim Hausspeicher legt **Eingriffe gelten** fest,
wie lange: bis Mitternacht, 4 Stunden oder bis auf Weiteres. Bei einem Verbraucher erscheint nach
einer Änderung oben im Rahmen eine eigene kleine Auswahl. An einer Wallbox gilt eine Änderung
zunächst **bis Ladeende**, also bis das Auto abgesteckt wird, sonst bis Mitternacht. Die Schalter
unter „Sunflow steuert“, die Priorität und ein ausgewähltes Fahrzeug (bis zum Abstecken) gelten
dauerhaft. Nach jeder Änderung plant Sunflow sofort neu und setzt den neuen Plan gleich um; solange es
rechnet, steht neben der Überschrift „Plant neu …“.

An Speicher und Verbrauchern zeigt die Zeile **„Jetzt: …“**, was Sunflow gerade damit tut, warum und seit
wann, darunter Fehler und Warnungen. Steht dort **„Nur geplant“**, steuert Sunflow das Gerät nicht: weil die
Steuerung ausgeschaltet ist oder dem Gerät noch etwas fehlt; der Link daneben führt zur richtigen Stelle.
Ließ sich ein Gerät nach dem Ausschalten noch nicht zurückgeben, steht darunter „Noch nicht zurückgegeben“ mit
dem, was es noch tut.
Begrenzt der Plan gerade die PV (z. B. bei negativem Strompreis), steht das ganz oben.

- **Wärmepumpe**: was sie gerade tut, Modus (Aus, Nur Lernen, Lernen + Regeln), Raum-Soll und der Verlauf
  von Räumen und Vorlauf; ihre Schreibvorgänge stehen im Protokoll (siehe
  [Einstellungen](einstellungen.md#wärmepumpe)).
- **Sunflow steuert** (unter Einstellungen → Sunflow steuert, auf Wunsch auch hier): Hauptschalter und Schalter je Gerät, dazu der Zustand jedes Geräts.
  Ausführlich unter [Steuerung übernehmen](steuerung.md).
- **Hausspeicher**: Strategie für den Zeitraum (Ausgewogen, PV aufnehmen, Autarkie,
  Speichernutzung; auf dem Handy kurz: Ausgewogen, PV, Autark, Speicher).
  „Was macht …?“ klappt die Erklärung der Strategie auf.
- **Verbraucher**: je Wallbox, Warmwasser oder eigenem Verbraucher die Betriebsart
  (Kostenoptimal, Nur PV, Sofort, Pause) und das Ziel (Ladestand oder Temperatur): Standard,
  eine Vorwahl oder über „±“ ein beliebiger Wert mit dem Drehregler (ziehen, Mausrad,
  Pfeiltasten oder −/+, dann „Übernehmen“). Bei der
  Wallbox wählst du das Fahrzeug oder lässt es erkennen; die gescannte Karte steht in Klammern,
  z. B. „Fiat 500e (Karte 1)“. Mit eingerichtetem Sensor siehst du auch die Spannung der
  12-V-Batterie des Autos. Darunter steht, was der Plan vorsieht oder warum nichts eingeplant ist.
  Die **Stecknadel** oben rechts legt die Betriebsarten des Verbrauchers als Schnellsteuerung auf
  Live; für alle Browser und Geräte.
- **Priorität**: Reicht der PV-Überschuss nicht für alle, bekommt der obere Eintrag zuerst.
  Mit **Grenzen** wartet ein Verbraucher, bis höher stehende Speicher einen Stand erreicht haben,
  z. B. Warmwasser erst ab 90 % Hausspeicher. Bis dahin bekommt er keinen PV- oder Speicherstrom,
  nur Netzstrom, wenn der Plan ihn dafür vorsieht. Die Steuerung prüft die Grenzen bei jedem
  Schritt mit den gemessenen Werten, nicht nur mit der Prognose. Grenzen gehen in 1-%-Schritten.
  Eine Grenze auf den Hausspeicher über seiner Ladegrenze (z. B. 100 % bei 98 %) gilt als
  erreicht, sobald er die Ladegrenze erreicht – sonst wäre sie fast nie erfüllt. Ein Auto hält nur
  zurück, solange es angesteckt ist, nicht unterwegs oder nur erwartet. Ein Auto, das angesteckt,
  aber noch nicht erkannt ist (Ladestand unbekannt), hält wartende Verbraucher zurück.
- **Gast an der Wallbox:** In der Fahrzeugauswahl „Anderes Auto (Gast)“ wählen. Die Wallbox regelt dann
  selbst, bis das Auto abgesteckt wird; „Pause“ hält auch dieses Auto an.
- **Protokoll**: was Sunflow an Geräte geschrieben hat, mit Grund und Fehlern, und Änderungen
  von anderer Seite mit ihrem Auslöser. Filter nach Gerät, Zeitraum, „nur fremde Änderungen“
  und „nur Fehler und Warnungen“.
- **Geänderte Einstellungen**: wann welche Einstellung oder welcher Eingriff geändert wurde, mit
  altem und neuem Wert ([mehr](steuerung.md#geänderte-einstellungen)).

<img src="images/control-mobile.png" alt="Steuerung auf dem Handy" width="300">

## Planung

![Planung](images/plan.png)

Links von „jetzt“ stehen gemessene Werte, rechts die Prognose und der Plan.

- **Kopfzeile**: geplante Steuerung jetzt (und was tatsächlich passiert), erwartete Ersparnis
  gegenüber reinem Eigenverbrauch – aufgeteilt in Strom, Ersatzheizung (falls eingestellt) und den
  Wert dessen, was am Planende mehr im Speicher ist –, erwartete Stromkosten und erwarteter
  Ladestand am Planende.
  **Neu berechnen** plant sofort neu.
- **Die nächsten 24 Stunden** als Bild: Sonne, Strompreis und Haushalt, darunter Ladestand, jeder
  steuerbare Verbraucher in einer eigenen Zeile und der Netzbezug. Bis zu vier nummerierte Momente
  nennen, was im Plan am meisten ausmacht. „nur Sonne“ steht nur da, wo währenddessen praktisch nichts
  aus Netz oder Speicher kommt. Überfahren oder Antippen zeigt die Werte der Viertelstunde, die Pfeile
  blättern bis zum Planende. Alles darin ist Prognose und Plan, keine Messung; „Vorschau“ heißt, dass
  Sunflow noch kein Gerät steuert.
- **Hinweise** in Gelb, z. B. wenn eine PV-Prognose nicht so weit reicht wie der Plan.
- **Geplante Steuerung**: die Abschnitte des Plans mit Aktion (Eigenverbrauch, Speicher halten,
  Laden aus dem Netz, Entladen begrenzt …) und Ladestand von → bis.
- **Steuerbare Verbraucher**: je Verbraucher Ziel, Zeitpunkt und was eingeplant ist, oder
  warum nicht.
- **Raumheizung** (mit Wärmepumpe): Planziel der Raumtemperatur im Spielraum um den Raum-Soll und die
  Stromaufnahme der Wärmepumpe, geplant und ohne Planung; als „würde vorheizen“
  gekennzeichnet (vorerst immer), sonst der Grund, warum nicht geplant wird (siehe [Planung](planung.md#raumheizung)).
- **Warum lädt Sunflow aus dem Netz?** Unter dem Ladestand-Diagramm steht zu jeder geplanten
  Netzladung:
  - was eine so geladene kWh mit Verlusten und Verschleiß kostet und was Netzstrom bis zur nächsten
    günstigen Phase kostet (bei „Speichernutzung“ mit deren Aufschlag);
  - was der Speicher bis dahin im Haus deckt und die Sonne nachlädt;
  - was am Ende übrig bleiben soll: Entladegrenze bzw. Notstromreserve und Puffer;
  - was mehr Ladung verhindert: Ladeleistung, voller Speicher, Platz für mehr Sonne – oder dass
    mehr Ladung mehr kosten würde, als sie spart.
- **Warum gibt der Speicher weniger ab, als er könnte?** Darunter steht zu jeder Zeit, in der der
  Plan den Speicher hält oder nur begrenzt entlädt, was stattdessen aus dem Netz kommt, zu welchem
  Preis, und wofür die Energie bleibt:
  - ein Verbraucher (etwa das Auto) soll nicht aus dem Hausspeicher laden;
  - teurere Stunden danach, die der Speicher dann deckt, bis er an der Entladegrenze ist;
  - der Puffer für einen Tag mit weniger Sonne oder mehr Verbrauch als erwartet;
  - die Zeit nach dem Planende;
  - oder dass es keinen Unterschied macht: Der Speicher reicht ohnehin nicht, und der Preis bleibt
    gleich.

  Ein leerer Speicher, der nichts abgeben kann, steht dort nicht, ebenso kurze Pausen bei gleichem
  Preis.

  Die Gründe sind zugeklappt, sichtbar ist je Eintrag seine Überschrift; ein Klick zeigt die
  Erklärung. Ebenso zugeklappt sind darunter die **Annahmen der Planung**: was aus der PV gelernt ist,
  Puffer, Platz für mehr Sonne und der gelernte Verbrauch von Auto und Warmwasser.
- **Verlauf und Prognose**: Diagramme für Ladestand, PV-Erzeugung und Hausverbrauch,
  Netzbezug und Einspeisung, Kostenverlauf und Bezugspreis.
  - Zeitraum 24 h, 48 h oder 7 Tage; mit ‹ › blättern, **Jetzt** springt zurück.
  - Mit der Maus oder dem Finger seitlich ziehen verschiebt alle Diagramme gemeinsam.
  - Ein Klick auf eine Zahl der Leistungsachse skaliert bis dorthin; erneuter Klick zeigt alles.
  - Im Diagramm PV-Erzeugung und Hausverbrauch hebt ein Klick auf einen Eintrag der Legende seine
    Linien hervor, ein zweiter blendet sie aus, damit sich die Skalierung an die übrigen anpasst; ein
    dritter zeigt sie wieder.
  - Ein Klick auf einen Eintrag der Legende im Ladestand-Diagramm zeigt nur diesen in seiner
    Einheit (kWh oder °C) mit seinem Ziel.
  - Gestrichelt ist Prognose oder Plan, durchgezogen ist gemessen. Geschätzte Preise jenseits der
    veröffentlichten sind ebenfalls gestrichelt.
  - Per Häkchen lässt sich die unkorrigierte Prognose der Quelle (Solcast, Forecast.Solar)
    und der Gesamtverbrauch mit steuerbaren Verbrauchern einblenden.

## Analyse

![Analyse](images/analysis.png)

Wie gut stimmen Prognosen und Entscheidungen mit der Wirklichkeit überein?

- **Wärmepumpe** (bei den gelernten Größen): die gelernte Heizkurve mit ihren Startwerten, das Haus in Sätzen
  und die Einzelheiten der Regelung (siehe [Einstellungen](einstellungen.md#wärmepumpe)).
- **Empfehlungen**: Hinweise, wo eine Einstellung nicht zu den Messwerten passt, z. B. ein zu
  hoch angesetzter Warmwasserbedarf oder ein gemessener Wirkungsgrad des Speichers.
  **Öffnen** führt zur Einstellung, **Ausblenden** verwirft den Hinweis.
  Fehlt ein Messwert in den letzten 14 Tagen regelmäßig (mindestens 10 % der Zeit, an drei oder mehr
  Tagen), steht hier auch das, mit dem, was Sunflow dadurch nicht lernen kann: Ladestand von
  Speicher und Auto, Netzleistung, Hausverbrauch, PV-Leistung je Fläche (nur bei Tageslicht) und
  Außentemperatur. Zeiten, in denen Sunflow selbst nicht lief, zählen nicht.
- **Energiebilanz**: Autarkie, Eigenverbrauch, PV, Verbrauch, Netz, Speicher und Wirkungsgrad
  für heute, 7 oder 30 Tage, aus den Energiezählern der Geräte. Dazu die Aufteilung der Verluste:
  - **Im Speicher geblieben**: Inhalt am Ende minus am Anfang, aus dem Ladestand.
  - **Eigenverbrauch Speicher**: geladen, aber weder entladen noch gespeichert, also was BMS und
    Wandler der Module selbst ziehen. Hält Sunflow eine Reserve, wird das immer wieder aus dem
    Netz nachgeladen.
  - **Verluste Wandlung**: Wandlung und Leerlauf der Wechselrichter.
  - **Zählerabweichung**: kommt das Netz aus dem Energie-Dashboard (meist der Hauszähler) und
    der Verbrauch vom Wechselrichter, dessen Netzzähler etwas anderes misst, ist der Unterschied
    kein Verlust. Positiv heißt: der Hauszähler zählt mehr Bezug.

  Der Ladestand kommt in 1-%-Schritten, die Zähler oft in 0,1 kWh; über einen Tag oder länger
  ist die Aufteilung belastbar, über wenige Stunden nicht.
- **Stromkosten**: Nettokosten (Bezug minus Einspeisung) gegenüber „ohne Speicher“ (nur PV) und
  „ohne PV und Speicher“ und die Ersparnis, über 30 oder 90 Tage. „Ohne Speicher“ rechnet je Stunde
  aus den Zählern: Was der Speicher abgab, käme aus dem Netz, was er aufnahm, würde eingespeist oder
  nicht bezogen. Lädt er für den nächsten Tag, kann ein einzelner Tag ohne ihn günstiger aussehen. Die Kacheln zeigen die Summe über den Zeitraum und
  darunter den Durchschnitt pro Tag, das Diagramm jeden Tag einzeln.
  Der Preis je Stunde kommt aus der Statistik der Tarif-Entität; wo sie fehlt oder endet, aus deren
  Zustandsverlauf und danach aus Sunflows eigener Aufzeichnung. Stunden ohne Preis fehlen in den
  Kosten und werden darunter genannt.
- **Rückblick**: jeder vergangene Tag noch einmal gerechnet mit dem, was gemessen wurde – wie er
  lief, **ohne Steuerung** (der Speicher folgt nur Überschuss und Bedarf, über derselben
  Notstromreserve) und **mit perfekter Vorhersage** (der Optimierer kennt PV und Verbrauch des
  Tages). Kosten sind Netzbezug minus Einspeisung plus Verschleiß des Speichers, wie der Plan sie
  bewertet. Was am Tagesende im Speicher bleibt, zählt, was es am gemessenen Folgetag spart; ein Tag
  wird daher erst gerechnet, wenn auch sein Folgetag aufgezeichnet ist (stündlich einige, die
  letzten 30 Tage).
  - **Ohne Steuerung**: was Sunflow gegenüber einem Speicher ohne Steuerung gespart oder gekostet hat.
  - **Prognose und Abweichungen**: tatsächlich minus perfekte Vorhersage mit deiner Strategie – so
    viel hätte eine perfekte Vorhersage höchstens gespart.
  - **Strategie**: perfekte Vorhersage mit deiner Strategie minus perfekte Vorhersage nur nach
    Kosten – was die Strategie bewusst kostet (z. B. der Aufschlag von „Speichernutzung“).

  Ein Klick auf einen Tag zeigt die Begründung seiner Netzladung, wie sie beim Start der Ladung
  geplant war, und was die perfekte Vorhersage geladen hätte. Die Verluste sind die eingestellten
  Wirkungsgrade; verliert der echte Speicher mehr oder weniger, steckt das mit im Unterschied.
- **Speicher planen**: rechnet mit deinen gemessenen Netz- und Speicherwerten und dem Preisverlauf
  der letzten 30 Tage, 90 Tage oder eines Jahres durch, was ein Speicher gespart hätte. Je Variante
  gibst du Kapazität, nutzbaren Anteil, Lade- und Entladeleistung, Wirkungsgrad von Speicher und
  Wechselrichter, Kaufpreis und Zyklen (daraus der Verschleiß) an und ob er **zusätzlich** zum
  vorhandenen oder **statt** seiner arbeiten soll. **Vorhandenen Speicher übernehmen** legt deinen
  Speicher mit seinen Werten an, so kannst du andere Einstellungen (Netzladen, Verschleiß,
  Leistung) rückblickend durchrechnen. Jede Variante wird als reiner
  Eigenverbrauch ohne Steuerung gerechnet und gesteuert wie Sunflow mit den Strategien, die du
  über der Tabelle wählst (Ausgewogen, PV aufnehmen, Autarkie, Speichernutzung; jeder Browser
  merkt sich die Auswahl). Die Strategien kennen Preise und Verbrauch im Voraus – eine Obergrenze,
  die keine Planung erreicht. Verschleiß steckt nicht in den Stromkosten; eine Strategie mit mehr
  Zyklen pro Jahr nutzt den Speicher entsprechend stärker ab. Die Tabelle zeigt Bezug, Einspeisung, Stromkosten,
  Ersparnis gegenüber heute, aufs Jahr hochgerechnet (ohne Jahreszeiten), Zyklen pro Jahr und mit
  Kaufpreis die Amortisation. Mit vorhandenem Speicher steht oben zusätzlich **Ohne Speicher**: das
  Haus, wenn es gar keinen Speicher gäbe. Die Spalte „ggü. ohne Speicher pro Jahr“ zeigt, was dein
  heutiger Speicher und jede Variante gegenüber gar keinem sparen; ein negativer Wert heißt, die
  Verluste kosten mehr, als der Speicher einbringt. Hast du beim Verschleiß deines Speichers einen
  Kaufpreis angegeben, steht bei „Gemessen“ seine Amortisation gegenüber gar keinem Speicher. Mit Stundenwerten ist die Ersparnis etwas zu hoch, weil Bezug und
  Einspeisung innerhalb einer Stunde verrechnet werden. Sunflow steuert dabei nichts.
- **Wirkungsgrade**: Speicher und Wechselrichter über 30 Tage, 90 Tage oder ein Jahr. Liefert ein
  Wechselrichter laut seinen Zählern im Mittel mehr Wechselstrom, als Gleichstrom hineinging, passen
  die Zähler nicht zusammen: Statt einer Kurve über 100 % steht dort ein Hinweis.
- **Kapazität der Speicher (Test)**: für Speicher mit Lade- und Entladezählern die nutzbare
  Kapazität je Monat, aus Läufen über mindestens 30 % Ladestand. Laden zählt die Energie vor den
  Verlusten, Entladen danach; das Mittel aus beiden ist die Kapazität, unabhängig vom Wirkungsgrad.
  Der Eigenverbrauch des Speichers ist herausgerechnet, sonst wirkte er bei langsamem Entladen kleiner.
  Daneben der Anteil an der eingestellten Kapazität (Alterung) und der Wirkungsgrad je Richtung.
  Einmal am Tag wertet Sunflow das letzte Jahr aus. Stimmen von den letzten sechs gemessenen Monaten
  mindestens drei auf 10 % überein, rechnet die Planung mit ihrem Mittelwert (Median) statt mit dem, was
  das Gerät meldet. Weicht er vom gemeldeten Wert unplausibel weit ab (unter 70 % oder über 115 %), gilt der
  gemeldete. Eine in den Kenndaten eingetragene Kapazität geht immer vor; weicht sie um 5 % oder mehr
  ab, erscheint eine Empfehlung.
- **Lernen**: wie gut die PV-Prognose ankommt (gesamt, je Bewölkung, je Stunde, je Fläche) und
  wie weit das Modell für den Hausverbrauch ist. Je Dachfläche setzt „Neu lernen ab heute“ das
  Lernen zurück, z. B. nach einem Baumschnitt. Schnee, Laub und Säubern erkennt Sunflow selbst im
  Vergleich mit den anderen Flächen und zeigt es bei der Fläche an (siehe
  [Planung](planung.md#lernen)).
- **PV je Fläche**: je Dachfläche die gemessenen Strings gegen die rohe Solcast-Prognose, stündlich
  über die letzten 3, 7 oder 14 Tage, und rechts davon die rohe Prognose mit Bandbreite (p10 bis p90)
  und was Sunflow nach dem Gelernten erwartet. Darüber der Anteil: wie viel der Rohprognose
  gemessen wurde und wie viel Sunflow für die nächsten Tage erwartet. Die Planung rechnet je nach
  [PV-Risiko](einstellungen.md#planung) noch etwas vorsichtiger.
- **PV nach Sonnenstand (Test)**: lernt je Dachfläche aus den vergangenen Solcast-Prognosen und den
  gemessenen Strings, wie viel der Prognose je Sonnenhöhe und -richtung ankommt, getrennt nach klar
  und bewölkt. Dazu lernt es, wie weit die Messung bei unsicherer Prognose (p10 weit unter dem
  Mittelwert, etwa bei Hochnebel) Richtung p10 liegt; das nutzt die Planung nur, wo es im Backtest
  besser ist. Die Verschattungskarte zeigt orange, wo weniger ankommt als bei klarem Himmel auf dieser Fläche üblich (Schatten), blau, wo mehr.
  Der Backtest lernt ohne die letzten 3 Wochen und vergleicht auf diesen die Abweichung je Stunde
  mit der Rohprognose und mit der Korrektur nach Uhrzeit. Die Planung nutzt es erst, wenn es unter Einstellungen →
  Planung eingeschaltet ist, und nur für Flächen mit mindestens 60 Tagen und besserem Backtest.
  Liefert eine Fläche mehrere Tage am Stück deutlich weniger als sonst bei diesem Sonnenstand
  (ohne eigene Historie: weniger als die Hälfte der Prognose), erscheint ein Hinweis auf Laub,
  Schnee oder Schmutz; diese Tage lernt Sunflow nicht mit. Liefert eine Fläche mit Modell in den
  letzten Tagen an mindestens zwei Tagen unter 90 % des Gelernten (z. B. Herbstlaub), plant Sunflow mit dieser geringeren
  Leistung und stellt sich von selbst wieder um, sobald sie mehr liefert (alle 3 Stunden geprüft).
  Tage mit Frost bei Tageslicht zählen dafür nicht: Schnee und Reif sind keine Verschmutzung, Schnee
  plant Sunflow eigens ein (siehe Planung).
  „Neu lernen ab heute“ verwirft auch die Historie nach Sonnenstand, deshalb nur nach Baumschnitt
  oder Modultausch, nicht nach dem Säubern.
  Ist für die Fläche die Verschattung aus der 3D-Szene berechnet, zeigt die Kachel
  **Grundstücksmodell für nie gemessene Sonnenstände**, ob die Szene Sonnenstände ohne Messung
  besser trifft als der übliche Faktor der Fläche (Schattenbetrieb, siehe
  [Grundstück](grundstueck.md#vergleich-mit-den-messwerten)).
  **Verschmutzung in der Historie** listet, was Sunflow in der ganzen Historie (bis zu zwei Jahre)
  findet: Zeiträume, in denen eine Fläche gegenüber den anderen deutlich weniger lieferte (plötzlich
  wie bei Schnee, nach und nach wie bei Laub, oder bis zu einer Reinigung), und Tage, an denen bei
  Frost alle Flächen fast nichts lieferten (Schnee auf allen). Dazu der Ertrag in der Zeit als Anteil
  des sauberen Ertrags und die tiefste Außentemperatur (wenn unter Lernquellen gewählt). Nur zur
  Auswertung: Die Planung nutzt die Liste nicht; daraus soll Sunflow später lernen, wann Laub oder
  Schnee zu erwarten ist.
  **Erwartung nach Jahreszeit (Test)** lernt daraus je Fläche und Monat, an welchem Anteil der Tage
  sie verschmutzt war und wie viel sie dann lieferte, und nach wie vielen Tagen Laub nach einer
  Reinigung zurückkam. Daraus folgt der erwartete Anteil des sauberen Ertrags für die nächsten 7 Tage.
  Sunflow hält jeden Tag fest, was es für morgen erwartet, und vergleicht es, sobald gemessen, mit
  dem heutigen Vorgehen (aktuellen Stand beibehalten): „Vergleich“ zeigt die mittlere Abweichung
  beider ab 7 Tagen. Die Planung nutzt es noch nicht. Liegt Schnee auf den Modulen oder ist
  Schneefall angesagt, steht dort derselbe Hinweis wie in der Planung.
  Je Fläche steht außerdem, was in Solcast eingetragen ist (Ausrichtung als Himmelsrichtung,
  Neigung), und ob der gemessene Tagesverlauf dazu passt: Liefert die Fläche bei klarem Himmel
  deutlich früher oder später im Sonnenlauf als prognostiziert (ab 15°), fragt Sunflow, ob die
  Ausrichtung stimmt. Verschattung am Morgen oder Abend verschiebt den Wert ebenfalls.
- **Datenbestand fürs Lernen**: wie weit Home Assistant zurück aufhebt, woraus Sunflow lernen
  kann: Verlauf in voller Auflösung (Aufbewahrung des Recorders), Langzeitstatistik, Wetter mit
  oder ohne Bewölkung und die vergangenen Solcast-Prognosen. Darunter je Messwert, seit wann er
  vorliegt und wie oft er sich ändert, auch je Optimierer (Leistung und Temperatur je Modul). Geprüft wird höchstens stündlich; **Neu prüfen** fragt sofort.
- **Dauer der Planung**: wie lange die letzten Planungen gedauert haben (bis zu 200 Planungen,
  seit dem letzten Start), gesamt und je Abschnitt: Zustände, Strompreise, PV-Prognose, Wetter,
  Verläufe aus Home Assistant, Lernen, Optimierung. Nach einer Änderung der Einstellungen wartet die
  Ansicht bis zu 20 s auf die neue Planung; der längste Abschnitt zeigt, worauf. Dauert eine Planung
  10 s oder länger, steht das einmal im Log mit dem längsten Abschnitt, und noch einmal, wenn die
  Planungen wieder schneller sind.
- **Schattenbetrieb**: Sunflow zeichnet alle 15 Minuten auf, was es tun würde und was
  tatsächlich passiert ist. Das Diagramm vergleicht den tatsächlichen Ladestand mit dem, den der
  Plan **6 Stunden vorher** erwartet hat (jeder neue Plan startet beim gemessenen Ladestand, der
  jüngste läge deshalb immer fast genau auf der Messung). Werte gibt es ab 0.78.33. Die Tabelle
  zeigt die Abschnitte, in denen die Entscheidung abwich. Hier liegen auch **Daten exportieren**
  und **Export importieren**.
- **PV- und Lastprognose** (Kacheln, letzte 14 Tage): bewertet wird, was vorher bekannt war, nicht
  der Plan der Viertelstunde selbst. Der folgt schon dem bisherigen Tag und läge fast immer
  richtig. Der große Wert ist die Prognose vom **Vorabend**: Den ersten Plan ab 18 Uhr hält Sunflow
  für den ganzen Folgetag fest, denn auf ihm beruhen Entscheidungen wie das Laden aus dem Netz zum
  günstigen Tarif. Darunter steht die mittlere Abweichung je Viertelstunde (und ob die Prognose im
  Mittel zu hoch oder zu niedrig war) für den Vorabend und für den Plan von **6 Stunden vorher**.
  PV zählt nur bei Tageslicht, damit Nächte den Fehler nicht kleinrechnen. Die Lastprognose wird
  ohne steuerbare Verbraucher verglichen. Die Vorabend-Werte gibt es ab 0.80.14.
- **PV-Prognosedienste im Vergleich**: die Rohprognose (vor dem Lernen) vom Vorabend je Dienst
  gegen die gemessene PV aller Flächen. Flächen eines Dienstes, die keinem Wechselrichter zugeordnet
  sind (z. B. Forecast.Solar neben Solcast), ruft Sunflow dafür mit ab, plant aber nicht mit ihnen.
  So zeigt sich, welcher Dienst bei dir besser trifft.

## Statistik

Ladevorgänge und Läufe der Verbraucher, angelehnt an die Statistik von evcc. Sunflow bildet sie
aus seiner Aufzeichnung (je Viertelstunde), rückwirkend ab deren Beginn. Ein Ladevorgang an einer
Wallbox dauert vom Anstecken bis zum Abstecken, auch mit Pausen; das erkannte Fahrzeug und die
Karte zeichnet Sunflow seit 0.78.74 auf. Davor, und bei den übrigen Verbrauchern, endet ein Lauf
nach einer Stunde ohne Leistung.

- **Zeitraum** (30 Tage, 12 Monate, dieses Jahr, letztes Jahr, gesamt) und Filter nach
  Verbraucher und Fahrzeug.
- **Geladen**, Zahl der Vorgänge, **Sonnenanteil**, **Ø Preis** und **Kosten**: Netzbezug zum
  Preis seiner Viertelstunde, PV mit der entgangenen Einspeisevergütung (wie evcc rechnet). Strom
  aus dem Hausspeicher zählt nach dem, womit er geladen wurde: sein PV-Anteil als Sonne, sein
  Netzanteil als bezahlt zum Preis beim Laden des Speichers. Ein nachts aus dem Netz gefüllter
  Speicher bringt also keine Sonne ins Auto. **Bezahlt** ist der Netzbezug samt Netzanteil des
  Speichers, **Gespart** der Unterschied zu allem aus dem Netz; beides nur aus Sunflows eigener Aufzeichnung.
  **Ø Leistung** zählt nur die Zeit, in der Leistung floss, nicht das Angesteckt-Warten.
- **Diagramm wie bei evcc**: Energie, Sonnenanteil oder Preis je Tag (bis 100 Tage, bei „30 Tage“ von selbst), Monat oder Jahr; die Energie
  gestapelt nach Herkunft (Sonne, Hausspeicher aus Sonne, Hausspeicher aus Netz, Netz), nach Verbraucher oder nach Fahrzeug (die
  fünf größten, der Rest als „Andere“).
- **Aufteilung der Energie** als Ringe je Verbraucher und je Fahrzeug, dazu Tabellen je
  Verbraucher und je Fahrzeug und die Liste der Ladevorgänge mit Fahrzeug, Karte und Ladestand
  vorher/nachher.
- **Heizen** (mit Wärmepumpe): je Tag und Monat die Wärme (Raumheizung, Warmwasser, Abtauen), der Strom, die
  **Arbeitszahl** (Wärme ÷ Strom über alle Zeiten, in denen beides bekannt ist, Abtauen und Starts eingeschlossen;
  dazu je Raumheizung und Warmwasser), Sonnenanteil, Kosten und Ersparnis wie bei den Ladevorgängen (die Wärmepumpe bekommt ihren
  Anteil am PV-Überschuss nach ihrer Leistung), Kompressorstarts und Schreibvorgänge. Den Strom nimmt Sunflow
  wie Daikin Heat Pump Control: eine eigene Messung, die du in der Einrichtung der Wärmepumpe unter „Erweitert“
  bei „Stromaufnahme“ wählst, sonst die Inverter-Leistung des UART-Geräts (geschätzt, ohne Lüfter, Pumpe und
  Regelung, also etwas zu niedrig). Aufgezeichnet wird er ab diesem Update; frühere Tage zeigen nur Wärme.
- **Daten aus evcc übernehmen …** (zugeklappt ganz unten): einmalig, über die Adresse von evcc (Sunflow liest
  `/api/sessions`) oder eine Datei (diese Antwort als JSON oder der CSV-Export der
  Ladevorgänge-Seite von evcc, deutsch oder englisch, auch mit Ladestand vorher/nachher). Die Vorschau zeigt Zahl und Zeitraum und
  ordnet Ladepunkte und Fahrzeuge nach dem Namen zu; das lässt sich ändern. Gezählt werden die
  übernommenen Vorgänge nur vor Sunflows eigener Aufzeichnung des Verbrauchers, doppelt
  übernommene erkennt Sunflow. Von evcc kennt Sunflow nur die Gesamtkosten, nicht den bezahlten
  Netzanteil. **Übernommene entfernen** löscht sie wieder (z. B. um mit anderer Zuordnung neu zu
  übernehmen).

