# Grundstück

**Deutsch** · [English](en/property.md)

Die Ansicht **Grundstück** zeigt dein Haus mit Dächern und PV-Feldern, Garage, Carport, Zäunen,
Bäumen und Geräten als 3D-Szene in echten Maßen und echter Himmelsrichtung. Darüber liegen die
Live-Werte: was jede Dachfläche gerade liefert, wohin die Energie fließt, wie voll Speicher und
Auto sind. Licht, Schatten und Himmel folgen dem wirklichen Sonnenstand am Ort. Aus derselben
Szene rechnet Sunflow, was die Module im Lauf des Jahres verschattet, und schätzt den Ertrag,
auch für PV-Felder, die du erst planst. Zeichnest du die Räume ein, siehst du auch, wie hell es im
Haus ist und was geplante Module daran ändern.

![Grundstück](images/property.png)

> Die Seite ist ein Prototyp. Die Bilder hier zeigen ein Beispielgrundstück. Wer die Seite nicht
> braucht, blendet sie unter [Einstellungen → Anzeige](einstellungen.md#anzeige) aus; die Szene
> bleibt gespeichert.

## Ansehen

Beim ersten Öffnen schlägt Sunflow eine Szene aus deiner Konfiguration vor: ein Haus mit den
Dachflächen deiner PV-Prognose, dazu Speicher und Wallboxen. Gespeichert ist sie erst, wenn du
sie unter „Bearbeiten“ anpasst und speicherst.

- **Schilder** links und rechts nennen je Objekt den Wert: Leistung der PV-Felder, Ladestand und
  Leistung von Speicher und Auto, Verbrauch des Hauses, Bezug oder Einspeisung am Netz. Geplante
  PV-Felder zeigen ihre kWp. Eine gestrichelte Linie führt vom Schild zum Objekt. Ein Klick auf ein
  Schild klappt es zu einer kleinen Zeile ein und wieder auf; der Browser merkt sich das je
  Grundstück. Im Editor lässt sich ein Schild auch fest klein stellen.
- **Punkte auf den Linien am Boden** zeigen, wohin die Energie fließt. PV-Felder und ein Speicher
  laufen über den Wechselrichter ihres Geräts, wenn die Szene einen zeigt; er gibt weiter, was auf
  seiner Wechselstromseite ankommt (PV abzüglich dessen, was der Speicher aufnimmt). Alles andere
  läuft direkt zum Hausanschluss.
- **Ansicht bewegen**: Ziehen auf leerer Fläche oder einem nicht ausgewählten Objekt verschiebt, die rechte Maustaste dreht und neigt, das
  Mausrad (zur Mausposition hin) oder zwei Finger zoomen. Auf dem Smartphone drehen zwei Finger die Ansicht, gemeinsam hoch oder
  runter geschoben neigen sie sie. Gedreht und gezoomt wird um die Stelle zwischen den Fingern, mit Maus und Knöpfen um die Bildmitte.

Die Werkzeugleiste unter der Szene, von links:

| Knopf | Wirkung |
|---|---|
| Ansicht nach links / rechts drehen | dreht um eine Vierteldrehung |
| Vollbild (oben rechts, im Editor neben „Fertig“, auf dem Handy unter „Mehr“) | zeigt nur das Grundstück auf dem ganzen Bildschirm, beim Ansehen wie beim Bearbeiten. Der Knopf oder Esc beendet es. Wo der Browser kein Vollbild erlaubt (z. B. auf dem iPhone), füllt das Grundstück das Fenster |
| Vergrößern, Verkleinern, Alles zeigen | Zoom; „Alles zeigen“ stellt die Ausgangsansicht wieder her |
| Draufsicht (Plan) / Räumliche Ansicht | wechselt zwischen dem Plan von oben und der 3D-Ansicht. Im Haus stehen hier die vier Ansichten der Etage |
| Ins Haus sehen (nur mit eingezeichneten Räumen) | zeigt eine Etage von innen, „Von außen“ oben in der Szene oder Esc führt zurück (siehe [Ins Haus sehen](#ins-haus-sehen)) |
| Messen | zwei Klicks in der Szene messen zwischen zwei Punkten: Länge, waagrechter Abstand, Höhenunterschied und Himmelsrichtung. Ecken von Objekten rasten ein; ein dritter Klick beginnt neu, Esc oder der Knopf beendet. Gespeichert wird nichts. Der Grundriss im Haus hat eigene Messwerkzeuge |
| Linien zu den Infos ein-/ausblenden | die Linien von den Schildern zu den Objekten; jeder Browser merkt sich die Wahl |
| Diese Ansicht beim Öffnen zeigen (nur im Editor, unter „Mehr“ auf dem Handy) | merkt sich Blickrichtung, Neigung, Zoom und Ausschnitt wie gerade gezeigt; die Karte öffnet so, und „Alles zeigen“ kehrt dorthin zurück. Gespeichert mit dem Grundstück |
| Bäume (nur im Editor) | blendet die Bäume aus, damit sie beim Bearbeiten nicht im Weg sind. Ausgeblendet werden sie nur im Bild des Editors: Beim Ansehen sind sie da, und gerechnet wird immer mit ihnen. Wer einen Baum platziert, blendet sie wieder ein; jeder Browser merkt sich die Wahl |
| Objekte, Eigenschaften, Schilder (nur im Editor) | blendet die Palette links und die Eigenschaften rechts aus und ein, für mehr Platz in der Szene; die Schilder sind im Editor zunächst aus und lassen sich hier zeigen. Jeder Browser merkt sich die Wahl |
| Raster (nur beim Bearbeiten) | Objekte rasten auf 25 cm; Strg beim Ziehen auf 2,5 cm, Alt setzt frei |
| Sonnenstand: Tag und Uhrzeit | zeigt Licht und Schatten für einen beliebigen Tag und eine Uhrzeit |
| Verschattung und Licht | rechnet und zeigt, was die Module verschattet (siehe [Verschattung und Ertrag](#verschattung-und-ertrag)) und wie viel Licht die Fenster (siehe [Licht an den Fenstern](#licht-an-den-fenstern)) und die Räume bekommen (siehe [Licht in den Räumen](#licht-in-den-räumen)) |
| Bedienung | die Maus- und Tastenbefehle in Kürze |

Auf dem Handy stecken die selteneren Knöpfe unter „Mehr“, im Haus auch Drehen, „Alles zeigen“ und Messen.

### Sonnenstand an einem anderen Tag

„Sonnenstand: Tag und Uhrzeit“ öffnet ein Feld mit Datum, Uhrzeit-Regler und den vier Tagen
20. März, 21. Juni, 23. September und 21. Dezember. „Tag abspielen“ lässt die Sonne über den Tag
laufen, „Zurück zu jetzt“ kehrt zur Gegenwart zurück. Schatten, Licht und das Laub der Bäume
folgen dem gewählten Tag; darunter stehen Höhe und Richtung der Sonne sowie Auf- und Untergang.
Gespeichert wird die Wahl nicht.

## Bearbeiten

![Editor](images/property-edit.png)

„Bearbeiten“ oben rechts in der Szene (auf dem Handy der Stift in der Leiste unten) öffnet links die
Palette und rechts die Einstellungen. Der Editor nutzt die ganze Breite des Fensters.

1. **Platzieren**: Links ein Symbol wählen und in die Szene klicken. Haus, Garage und andere haben
   Vorlagen (z. B. Einfamilienhaus, Stadtvilla, Bungalow, Winkelhaus); Bäume lassen sich mehrmals
   hintereinander setzen. Esc bricht ab.
2. **Auswählen und verschieben**: Beim gewählten Objekt stehen gelb die Abstände zum nächsten
   Objekt oder zum Rand des Grundstücks in alle vier Richtungen. Ein Objekt anklicken wählt es aus; erst das ausgewählte Objekt
   verschiebt sich beim Ziehen. Ziehen an einem anderen Objekt verschiebt die Ansicht. „Fertig“ im
   Hinweis oben, das × bei den Eigenschaften oder Esc heben die Auswahl wieder auf.
   Mit Strg (Mac: Cmd) und Klick kommen weitere Objekte zur Auswahl dazu oder wieder heraus;
   ziehen, Pfeiltasten und Entf wirken dann auf alle, ein einfacher Klick wählt wieder eines allein.
   **Einzelne Teile eines Gebäudes**: Ist das Haus gewählt, wählt ein zweiter Klick auf ein Fenster, eine Tür,
   einen Lichtschacht, ein Dachfenster, eine Gaube, ein PV-Feld oder einen Anbau dieses Teil. Es ist gelb
   markiert, und rechts stehen seine Einstellungen; auf dem Handy führt „Einstellungen“ im Hinweis oben dorthin.
   Esc oder ein Klick auf die Wand führt zurück zum ganzen Haus. Bei einem Fenster, das Sunflow selbst verteilt
   hat, öffnet sich seine Fassade; erst ein Klick darin macht es zu einem eigenen.
3. **Größe und Drehung**: Die gelben Punkte an den Kanten ziehen die Größe, der weiße Punkt davor
   dreht. Neben den Kanten stehen Breite und Tiefe in Metern.
4. **Feinarbeit**: Die Einstellungen rechts gehören zum gewählten Objekt, ohne Auswahl zum
   Grundstück selbst.
5. **Speichern**: „Speichern“ sichert die Szene, „Verwerfen“ kehrt zur gespeicherten zurück,
   „Fertig“ schließt den Editor und fragt vorher nach, wenn noch Änderungen offen sind: speichern,
   verwerfen oder weiter bearbeiten. „Frühere Fassung“ holt die Fassung vor der zuletzt gespeicherten
   zurück; Sunflow hebt bis zu 20 auf. Lässt sich etwas so nicht speichern, steht der Grund daneben.

| Taste | Wirkung |
|---|---|
| Pfeiltasten | schieben das gewählte Objekt um 25 cm, mit Umschalt um 1 m |
| Strg+D | dupliziert |
| Entf | löscht das gewählte Objekt oder das gewählte Teil davon |
| Strg+Z, Strg+Y | nimmt zurück, wiederholt |
| Strg beim Ziehen | rastet fein: ein Zehntel des Rasters (2,5 cm, beim Drehen 1,5°) |
| Alt beim Ziehen | setzt frei statt im Raster |
| Esc | bricht ab, führt vom Teil zurück zum ganzen Objekt, beendet das Vollbild, wenn nichts mehr gewählt ist |

In einer Fassade gelten die Tasten dem gewählten Fenster: Die Pfeiltasten verschieben es um 5 cm (Alt: 1 cm),
Entf entfernt es, Esc hebt die Auswahl auf.

### Objekte

| Gruppe | Was es gibt |
|---|---|
| Gebäude | Haus (Sattel-, Walm-, Pult- oder Flachdach), Garage, Carport, Gartenhaus, Balkon, Markise |
| Energie | Speicher, Wechselrichter, Wallbox mit Auto, Netzanschluss, Verbraucher, PV-Zaun |
| Garten | Laub- und Nadelbaum, Zaun, Hecke, Weg, Terrasse, Teich/Pool, Beet, Geländestufe, Treppe, Rampe, Hang |
| Umgebung | Straße, Nachbarhaus, Hindernis |

Jedes Objekt lässt sich unter „Gerät und Energie“ an eine **Entität aus Home Assistant** binden;
sein Schild zeigt dann deren Zustand (eine Temperatur, ein Schalter, ein Zähler). Eine Markise mit
einer `cover`-Entität steht in der Szene so weit ausgefahren wie in echt. Die **Wärmepumpe** in der
Palette ist ein Verbraucher in Form einer Außeneinheit; an ihr Gerät gebunden zeigt sie die Leistung.

Ein **Balkon** sitzt mit seiner Hinterkante an der Wand: Höhe seines Bodens, Tiefe, auskragend
oder auf Stützen, Geländer aus Stäben, Glas, Lochblech, als Brüstung oder keins. Eine **Markise**
hängt ohne Stützen an Wand oder Balkon: Höhe, Ausfall, Neigung und wie weit sie ausgefahren ist.
Beide werfen Schatten. Ist eine Markise an ihre `cover`-Entität gebunden, folgt sie deren Stellung.

Unter **„Steuerung durch Sunflow“** fährt Sunflow eine gebundene Markise selbst, standardmäßig aus:
- **Probelauf**: Sunflow entscheidet und sagt nur, was es täte (im Editor und im Log der App), ohne sie
  zu bewegen. So lässt sich die Steuerung erst einmal beobachten.
- **an**: Sunflow fährt sie über die `cover`-Entität, aber nur, solange Sunflow überhaupt steuert.
  Hat Sunflow sie ausgefahren und endet die Steuerung (ausgeschaltet, App beendet oder aktualisiert), fährt es
  sie einmal ein: Danach achtet niemand mehr auf den Wind.

Wind und Regen gehen vor: ab der eingestellten Windgeschwindigkeit (Wind oder Böen) oder bei Regen fährt
sie ein und bleibt nach Wind noch eine Weile drin. Die Werte kommen aus der Wetter-Entität (ohne eigene
die der Planung) oder aus einem eigenen Wind- und Regensensor; meldet der nichts, zählt solange die
Wetter-Entität. Hat auch sie keinen Windwert, fährt die Markise nach einer Viertelstunde ein und bleibt
drin. Nach der Sonne fährt sie aus, wenn die
Sonne hoch genug vor ihr steht (die Vorderseite der Markise zeigt ihre Richtung) und das Wetter sonnig
oder heiter ist, auf Wunsch erst ab einer Temperatur; ist die Sonne weg, fährt sie wieder ein. Beides
erst nach einigen Minuten, damit vorbeiziehende Wolken nichts bewegen. Bewegst du sie von Hand, lässt
Sunflow sie einige Stunden in Ruhe – Wind und Regen holen sie trotzdem ein. Die Einstellungen gelten,
sobald das Grundstück gespeichert ist.

Ein Laubbaum hat eine **Kronenform** (oval über die ganze Kronenhöhe, rund, kegel- oder
säulenförmig), den **Kronenansatz**, wo seine **Äste** beginnen, deren Zahl und **Spreizung**. Von
den Ästen zweigen immer feinere Zweige bis an den Rand der Krone ab; im Winter zeigt der Baum sie
kahl in voller Höhe. Für den Schatten zählt die Krone als Körper ihrer Form mit der
Lichtdurchlässigkeit mit Laub (Voreinstellung 15 %) und ohne (60 %, die Zweige halten den Rest ab).

Die Einstellungen eines Objekts stehen in aufklappbaren Abschnitten:

- **Gerät und Energie**: welches Gerät aus Sunflow das Objekt zeigt (Speicher, Wechselrichter,
  Wallbox, Verbraucher), und bei Gebäuden „Energie läuft hier zusammen (Hausanschluss)“: dort
  treffen sich die Linien der Energie.
- **Lage und Größe**: Position „links ↔ rechts“ und „hinten ↔ vorn (Straße)“ in Metern vom
  Mittelpunkt des Grundstücks, nach rechts und zur Straße hin positiv; die Höhe ist eine eigene
  Angabe. Im JSON unter „Erweitert“ und über MCP heißen die beiden `x` und `z`, wie in der
  3D-Bibliothek der Szene, in der `y` nach oben zeigt. Dazu Drehung, Breite, Tiefe, Höhe oder Geschosse. Bei Gebäuden die Höhe
  einer Etage oder die **Wandhöhe bis zur Traufe** (verteilt sich gleich auf die Etagen); darunter
  steht, in welcher Höhe Traufe und First liegen. Verschieden hohe Etagen gehen unter „Erweitert“
  (`floor_heights`). Ein Flachdach hat eine **Attika** mit Höhe und Stärke, die Module nahe am Rand
  verschattet. Wege und Flächen
  können ein Vieleck oder eine Linie sein; ihre Punkte ziehst du in der Szene, das Plus dazwischen
  fügt einen ein, ein Doppelklick entfernt ihn.
- **Höhe und Gefälle** (Wege und Flächen): eigene Höhe über dem Boden ringsum, eigenes Gefälle
  und die Kante (Böschung, Natursteinmauer, Betonmauer, Holzpalisade). So entstehen Geländestufen,
  Hänge und Senken; was auf der Fläche steht, steht auf ihrer Höhe.
- **Aussehen**: Farben, Wandoberfläche und fertige Stile (Modern, Klassisch, Klinker,
  Schwedenhaus, Landhaus, Sichtbeton).
- **Dach**: Form, Firstrichtung, Neigungen und Dachdeckung.
- **PV-Felder**: siehe unten.
- **Räume**: „Grundriss zeichnen“ öffnet den [Grundriss](#räume-im-grundriss) (auch über „Räume“ oben in
  der Szene).
- **Fenster und Türen**: die Fassaden mit ihren Öffnungen, siehe [Fenster und Türen](#fenster-und-türen).
- **Anbauten**, **Gauben, Dachfenster, Schornsteine**: Gebäudeteile mit
  eigenen Maßen. Anbauten haben ein eigenes Dach und können PV tragen; um Gauben, Dachfenster und
  Schornsteine bleiben die Module frei.
- **Schild**: ob das Objekt ein Schild hat und auf welcher Seite es steht.
- **Erweitert (alle Einstellungen)**: alles als JSON, geprüft vom Backend.

### Fenster und Türen

Der Abschnitt „Fenster und Türen“ zeigt eine Fassade von außen gesehen, oben wählst du die Seite. Zuerst
verteilt Sunflow Fenster von selbst; ein Klick auf eines macht alle dieser Seite bearbeitbar, „Wand ohne
Fenster“ lässt sie leer. Anbauten haben ihre eigenen Fenster; ihre Seiten, Dachflächen und Neigungen heißen
danach, wohin sie schauen (vorn ist die Straße).

- **Setzen**: Ein Klick auf eine der **Vorlagen** (ein- und zweiflügelig, bodentief, Terrassentür, Fensterband,
  Sprossen, Rundbogen, rund, Giebeldreieck, Dachschräge, Haustür ohne und mit Glas, Tor) setzt sie an die
  nächste freie Stelle.
- **Verschieben und Größe**: Ziehen verschiebt ein Fenster und rastet an den Kanten der anderen ein (Alt: ohne
  Einrasten), die Punkte an den Kanten ändern die Größe, „Näher“ vergrößert die Ansicht. Ein Fenster bleibt in
  seiner Wand und springt über Stellen, vor denen ein Anbau steht (grau eingezeichnet). Mit der Tastatur springt
  Tab von Fenster zu Fenster, die Eingabetaste wählt.
- **Maße**: Du darfst sie in Metern, Zentimetern oder Millimetern eintippen (1,2, 120 oder 1200); was nicht in die
  Wand passt, wird zum nächsten möglichen Wert. Breite und Höhe meinen die **Öffnung in der Wand**, von Laibung
  zu Laibung, nicht die Glasscheibe: Den Rahmen zieht Sunflow für das Licht selbst ab. Die Tiefe der Laibung
  sagt, wie weit das Glas in der Wand sitzt.
- **Lage**: Am einfachsten sind **Bis Ecke links** und **Bis Ecke rechts**: der Abstand von der Öffnung bis zur
  Außenecke der Wand, auch im Grundriss einzutippen. Der **Abstand von der Mitte** geht von der Mitte der Wand
  (Außenmaß) bis zur Mitte der Öffnung, von außen gesehen nach rechts positiv, nach links negativ. Ein Geschoss
  über dem letzten heißt: im Giebel.
- **Form**: Rechteck, Bogen, rund, spitz (bis zum Dreieck), Schräge links oder rechts, oder eine **eigene Form** mit
  frei ziehbaren Ecken; ein Punkt an der Seite stellt ein, wie hoch die Form oben reicht. Flügel und Felder
  teilen das Glas.
- **Glas in Haustür und Tor**: „Streifen“, „Obere Hälfte“ und „Ganz“ sind Vorgaben; Breite, Höhe, Unterkante und
  seitliche Lage stellst du danach frei ein. Durch dieses Glas fällt auch Licht in den Raum dahinter.
- **Kopieren und benennen**: Ein Fenster lässt sich daneben kopieren oder auf die anderen Etagen übernehmen. Ein
  Name (etwa „Küche“) hilft in der Liste beim [Licht](#licht-an-den-fenstern).

### Räume im Grundriss

![Grundriss](images/property-rooms.png)

„Grundriss zeichnen“ beim Haus oder „Räume“ oben in der Szene öffnet ihn. Der Grundriss zeigt eine Etage von oben, vorn (die Straße) ist unten. Eine Etage beginnt als ein einziger
Raum, Wände teilen ihn. Fenster und Haustüren der Fassaden sind schon eingezeichnet, Anbauten gehören dazu.

- **Wand**: Ein Klick in einen Raum setzt eine Wand quer hindurch, ausgehend von der Wand, der der Zeiger am
  nächsten ist. Die Vorschau zeigt vorher die Maße beider Räume. Oder du **ziehst die Wand**, wie sie laufen
  soll: geradeaus bis zur nächsten; um die Ecke geführt trennt sie eine Ecke ab, etwa ein Gäste-WC. Die
  anderen Wände bleiben dabei stehen. Den neuen Raum benennst du gleich rechts, ein Klick auf einen
  Vorschlag genügt.
- **Tür**: Ein Klick auf eine Wand setzt eine Tür, wahlweise als Glastür oder offener Durchgang; in einer
  Außenwand wird es eine Haustür. „Öffnet in“ wählt den Raum, in den sie aufgeht,
  „Anschlag links/rechts tauschen“ (bei einer quer stehenden Wand „vorn/hinten“) setzt die Bänder auf die andere Seite. In einer Glastür und in der Haustür ist der
  **Glasausschnitt** einstellbar, bei der Glastür seitlich zum Griff hin; ohne Angabe ist die Glastür ganz aus Glas.
- **Fenster**: Ein Klick auf eine Außenwand setzt ein Fenster. Art, Breite, Höhe und Brüstungshöhe stehen
  rechts, seine Form änderst du in der Fassade.
- **Treppe**: Ein Klick in einen Raum setzt eine Treppe an die nächste Wand, die unterste Stufe dort, wo du
  klickst. Oder du ziehst von der untersten Stufe aus ein Rechteck auf: Seine Form entscheidet, ob es eine
  gerade Treppe, eine L- oder eine U-Form wird. Mehr dazu unter [Treppen](#treppen-im-haus).
- **Auswählen**: Raum, Wand, Tür, Fenster oder Treppe anklicken und rechts ändern, oder Wände, Türen, Fenster
  und Treppen an ihren Platz ziehen.
- **Außenwand**: Ein Klick auf eine Außenwand (Werkzeug „Auswählen“) zeigt ihre Dicke. Jede Seite kann ihre
  eigene haben: Wo ein anderes Haus direkt ansteht, fehlt meist die Dämmung, und die Wand ist dünner. Die
  Außenmaße bleiben dabei, nur die Räume dahinter ändern ihre Größe.
- **Innenwand**: Auch jede Innenwand kann eine eigene Dicke haben, etwa eine tragende 24 cm und eine leichte
  7 cm. Sie gilt für die ganze Wand, so weit sie geradeaus läuft. Ihre Mitte bleibt stehen, die Räume auf
  beiden Seiten ändern sich je zur Hälfte.
- **Offene Küche**: Die Wand zwischen Küche und Wohnzimmer anklicken und „Öffnen: keine Wand, zwei Räume“
  wählen. Beide behalten Namen und Fläche, dazwischen steht nichts mehr, und das Licht geht hindurch.
  Geöffnet wird das Stück bis zur nächsten Querwand; „Wand einsetzen“ macht es rückgängig. „Verbinden: ein
  einziger Raum“ dagegen lässt nur einen Raum mit einem Namen übrig.

Wände bewegen sich in Schritten von 5 cm und rasten an anderen Wänden ein (Alt: auf den Zentimeter genau).
Die Pfeiltasten verschieben, was gewählt ist, am Touchscreen die Knöpfe „1 cm“; Entf entfernt es. Eine
gewählte Wand zeigt den lichten Abstand auf beiden Seiten, ein Raum seine Breite und Tiefe: **eine Zahl aus
dem Bauplan eintippen**, und die Wand rückt dorthin. Die Zahl darf in Metern, Zentimetern oder Millimetern
sein (3,76, 376 oder 3760); passt sie nicht, steht dabei, wie viel möglich ist. Eine Wand entfernen
verbindet die Räume, so entstehen auch L-förmige.

Eine Wand, die an mehreren Räumen geradeaus weiterläuft, rückt als Ganzes. Soll nur ein Stück rücken, wählst du
bei der Wand unter „Es rückt“ zum Beispiel **„nur an ‚Bad‘“**: Der Rest bleibt stehen, und dazwischen entsteht ein
Versatz. Das gilt fürs Ziehen, für die Pfeiltasten und für eingetippte Zahlen. Bei den Maßen eines Raums macht
das der Haken „Nur an diesem Raum, der Rest der Wand bleibt“.

Bei einem Raum zwischen zwei Innenwänden wählst du unter der Zahl, **welche Wand rückt** („links“ oder „rechts“,
„hinten“ oder „vorn“). Sie ist im Plan markiert, und darunter steht, welche Räume sich mit ändern. Vorgewählt
ist die Seite, deren Maße du noch nicht oder am längsten nicht eingetippt hast: Was du gerade aus dem Bauplan
übernommen hast, bleibt stehen. Das merkt sich der Grundriss, solange er offen ist. Die Außenmaße des Hauses
ändern sich dabei nie.

Ohne Auswahl stehen rechts alle Räume mit ihrer Fläche und die Dicke der Außen- und Innenwände. Ab dem
Obergeschoss sind die Wände darunter gestrichelt zu sehen, „Wände von … übernehmen“ kopiert sie. Ändert sich
die Größe des Hauses oder eines Anbaus, gehen die Räume mit. Findet einer keinen Platz mehr, nennt ihn eine
Meldung neben „Speichern“; mit einer passenden Größe ist er wieder da.

#### Dachgeschoss

„+ DG“ rechts neben den Etagen (oder „Dachgeschoss anlegen“ beim Haus) macht den Raum unter einem Schrägdach zur
Etage. Eingeteilt wird sie mit denselben Werkzeugen. Die Höhe folgt aus Dachform und Dachneigung des Hauses:

- **Blaue Linien** zeigen, wo es 1 m (gepunktet) und 2 m hoch ist. Gauben und Dachfenster sind im Grundriss zu sehen,
  gesetzt werden sie weiter beim Haus unter „Gauben, Dachfenster, Schornsteine“.
- Die Flächen sind **Wohnfläche**: Bis 1 m Höhe zählt nichts, bis 2 m die Hälfte. Ein gewählter Raum nennt auch die
  Bodenfläche.
- **Kniestock**: So hoch steht die Außenwand über dem Boden, bevor die Schräge beginnt. Er kommt auf die Etagen
  obendrauf, das Haus wird also höher. Ist beim Haus eine Wandhöhe bis zur Traufe eingetragen, bleibt es so hoch, und
  die Etagen darunter werden niedriger.
- **Oben eine waagerechte Decke**: wenn es nicht bis zum First offen ist.
- **Fenster** kommen in die Giebelwände. Ändert sich die Zahl der Etagen, zieht das Dachgeschoss mit.
- Eine Treppe in der obersten vollen Etage führt jetzt hinauf und hat oben ihre Öffnung.

Der 3D-Blick schneidet das Dach ab und zeigt die Schrägen dort, wo sie tiefer als der Schnitt liegen. Anbauten haben kein
eigenes Dachgeschoss. Durch Giebelfenster, Dachfenster und Gauben fällt die Sonne auf den Boden; wie hell es oben ist,
zeigt „[Licht in den Räumen](#licht-in-den-räumen)“.

#### Keller

„+ UG“ links neben den Etagen (oder „Keller anlegen“ beim Haus) unterkellert das Haus. Das Untergeschoss ist so
groß wie das Erdgeschoss samt Anbauten und wird mit denselben Werkzeugen eingeteilt; die Wände des Erdgeschosses
sind gestrichelt zu sehen und lassen sich übernehmen. Ohne Auswahl stehen rechts die **Höhe bis zum Erdgeschoss**
(von Fußboden zu Fußboden) und die Dicke der Kelleraußenwand, wenn sie anders ist als oben.

- **Nur zum Teil unterkellert**: den Teil ohne Keller mit einer Wand abtrennen, anklicken und „Nicht unterkellert“
  ankreuzen. Er ist dann schraffiert und zählt nicht zur Fläche.
- **Kellertreppe**: im Untergeschoss zeichnen, das Erdgeschoss bekommt die Öffnung von selbst.
- „3D“ zeigt den Keller von innen, ohne den Boden darüber und ringsum.

An der Verschattung der Module ändert der Keller nichts. Wie hell er ist, steht mit dem übrigen Haus unter
[Licht in den Räumen](#licht-in-den-räumen). „Keller entfernen“ nimmt ihn mit Räumen, Treppe, Fenstern und Türen weg.

##### Kellerfenster, Lichtschächte, Lichthöfe und Außentreppen

Fenster und Türen kommen in den Keller wie in jede andere Etage: im Grundriss des UG mit „Fenster“ und „Tür“ oder in
der Fassadenansicht über „Im Keller“. Die Fassade zeigt dafür auch das Untergeschoss und die Linie des Geländes.
Liegt ein Fenster tiefer als der Boden davor, bekommt es von selbst einen **Lichtschacht** mit Gitterrost; am Hang
liegt es frei. Ist es gewählt, lässt sich alles davor einstellen:

- **Vorlagen**: Lichtschacht, Außentreppe und Lichthof als Anfang, jedes Maß lässt sich danach ändern.
- **Maße**: Breite, Abstand vom Haus weg, seitlicher Versatz, wie tief der Boden unter der Unterkante liegt, Rand
  über dem Gelände und Höhe des Geländers (0: keins).
- **Form**: eckig, halbrund oder mit schrägen Ecken. „Oben weiter“ lässt die Wände nach außen lehnen, vorn und an den
  Seiten.
- **Abdeckung**: Gitterrost, Glas, Deckel oder offen.
- **Wände und Boden**: Beton, Naturstein (beide auch weiß oder in eigener Farbe) oder bepflanzt; der Boden mit Belag, Rasen oder Beet. Bepflanzt und oben
  weiter wird daraus die Böschung eines Lichthofs.
- **Treppe**: nach links, nach rechts oder vom Haus weg, mit Breite, Auftritt und Zahl der Stufen. Ohne Angabe sind es
  so viele, dass jede etwa 18 cm hoch ist.

Schacht, Hof und Treppe gehören zu ihrem Fenster oder ihrer Tür und wandern beim Verschieben mit. Andere Öffnungen, die
darin stehen, nutzen sie mit; einfache Lichtschächte, die sich berühren, werden zu einem. „Alles automatisch“
nimmt die eigenen Einstellungen zurück. Wege, die als Linie gezeichnet sind, werden an einem Schacht nicht ausgeschnitten.

#### Treppen im Haus

Eine Treppe zeichnest du auf der Etage, auf der sie beginnt. Rechts wählst du die Form (gerade, L-Form, U-Form,
rund), drehst sie, tauschst oben und unten und nimmst in den Ecken gewendelte Stufen oder ein Podest. Sunflow
rechnet die Stufen aus der Höhe der Etage aus. Steht im Bauplan etwa „16 Stg. 17,5/28“, tippst du die 16 und
die 28 ein, und die Treppe bekommt die passende Länge.

Die Etage darüber erhält die **Öffnung** von selbst: Sie ist dort eingezeichnet, zählt nicht zur Fläche der
Räume, und ein Klick darauf führt zur Treppe zurück. Wird eine Wand verschoben, an der die Treppe steht, geht
sie mit. Passt etwas nicht, steht es bei der Treppe, etwa zu steile Stufen, kein Platz vor der untersten Stufe
oder eine Wand über der Öffnung. Das sind Hinweise zum Zeichnen, keine Prüfung nach Baurecht.

#### Bauplan nachzeichnen

„Bauplan unterlegen“ (in einer leeren Etage „Bild unterlegen“) legt ein Foto, einen Scan oder ein Bildschirmfoto deines Bauplans
unter den Grundriss. Am PC geht auch Hineinziehen oder Einfügen (Strg+V), am Handy die Kamera. Sunflow fragt,
welche Seite vorn ist und wie groß das Haus laut Plan ist. Dann ziehst du die Ecken des blauen Hauses auf die
Hausecken im Bild: Bei einem Scan genügen zwei schräg gegenüber, ein schräg aufgenommenes Foto braucht alle
vier. Liegen die blauen Wände genau auf den Außenwänden, fährst du mit dem Werkzeug „Wand“ die Linien nach, die
langen zuerst. Die Maße aus dem Plan tippst du danach ein: Die Zahl gilt, auch wenn die Wand dann neben der
Linie liegt.

- Zeigt das Blatt mehrere Etagen, nimmst du das Bild für die nächste mit; dann genügt meist eine Ecke.
- War das Haus bisher falsch groß, bekommt es die Maße des Plans auch in der 3D-Ansicht. Räume, eigene Fenster
  und Anbauten gehen im Verhältnis mit.
- Die Fenster hat Sunflow zuerst nur verteilt, im Plan sind sie gestrichelt. Mit dem Werkzeug „Fenster“ nimmst
  du sie alle weg und setzt sie dahin, wo sie im Bild sind.
- „Ansehen“ zeigt das Bild, wie es aufgenommen wurde, etwa um Zahlen zu lesen. Der runde Knopf am Rand der
  Zeichnung blendet es aus und ein.
- Ein Foto vom Handy erscheint kurz darauf auch am PC, wenn dort derselbe Grundriss offen ist. Dafür muss das
  Haus gespeichert sein.
- Ein PDF öffnest du selbst und machst ein Bildschirmfoto davon. HEIC-Fotos vom iPhone liest nicht jeder
  Browser, auch dann hilft ein Bildschirmfoto.

Das Bild bleibt in deinem Sunflow: Es ist in der Sicherung von Home Assistant enthalten, aber nicht im Export,
und Assistenten bekommen es nicht zu sehen. Ort und Zeit der Aufnahme entfernt schon der Browser. „Bild
entfernen“ löscht es, die Räume bleiben; mit dem Grundstück ist es ebenfalls weg.

#### Ins Haus sehen

![Eine Etage von innen](images/property-inside.png)

„3D“ im Grundriss oder „Ins Haus sehen“ unten in der Szene zeigt die Etage räumlich, wie
ein Puppenhaus. Oben wählst du die Etage, „Von außen“ oder Esc führt zurück. Beim Bearbeiten öffnet „Bearbeiten“
daneben den Grundriss dieser Etage. Im Bild fehlt, was im Weg wäre: Dach, obere Etagen und die Nachbarschaft sind ausgeblendet, die Wände zum Betrachter hin
niedrig geschnitten. Ihren Schatten werfen sie alle weiter, auch geplante Module und Markisen. So zeigt der
[Sonnenstand](#sonnenstand-an-einem-anderen-tag), wo die Sonne zu welcher Zeit auf den Boden fällt.
Der Boden draußen bleibt dabei ohne Schatten: Was sie wirft, ist ja nicht im Bild.
Geschlossene Innentüren lassen kein Licht durch, Glastüren (so weit sie Glas haben) und Durchgänge schon, ebenso die Öffnung über
einer Treppe.

In der Leiste unten wechselst du zwischen vier Ansichten:

- **Halbe Wände**: die Wände zum Betrachter hin und die Innenwände niedrig geschnitten, so siehst du in jeden Raum.
- **Volle Wände**: alle Wände in voller Höhe, mit Fenstern und Türen. Drehen und Neigen zeigt, was dahinter liegt.
- **Draufsicht**: die Etage von oben, mit der Fläche jedes Raums (im Dachgeschoss der Wohnfläche).
- **Grundriss**: die Zeichnung mit Wänden, Türen, Fenstern und Treppen, den Außenmaßen des Hauses und der Fläche jedes
  Raums. Hier wird nichts verändert; ziehen verschiebt, das Mausrad oder zwei Finger zoomen.

![Grundriss mit eingeblendeten Maßen](images/property-plan.png)

Im Grundriss blendet der Knopf mit dem Maßpfeil die Maße der Räume (wenn sie rechteckig sind), Fenster und Türen ein und wieder aus. „Strecke messen“
misst zwischen zwei Punkten, „Fläche messen“ (auf dem Smartphone unter „Mehr“) zwischen beliebig vielen Ecken, bis du
wieder die erste anklickst. Die Punkte fangen an Ecken, Wänden und Öffnungen; mit Alt setzt du sie frei. Esc entfernt erst
die angefangene Messung, dann die fertigen, dann endet das Messen. Gespeichert wird keine.

Ob die Wände halb oder voll und die zusätzlichen Maße eingeblendet sind, merkt sich der Browser.

#### Räume mit Home Assistant verbinden

Ein Raum kann zeigen, was Home Assistant über ihn weiß. Heißen Räume wie Bereiche in Home Assistant, bietet der
Grundriss „Räume verbinden“ an. Sonst wählst du den Raum und unter „Aus Home Assistant“ seinen **Bereich**. Im 3D-Blick
steht dann am Raum:

- Temperatur und Luftfeuchte,
- wie viele Lichter an sind; der Boden des Raums leuchtet dann warm,
- ob ein Fenster oder eine Tür offen ist und wie weit der Rollladen offen ist.

Auf schmalen Bildschirmen stehen nur Temperatur, Luftfeuchte und offene Fenster da.

Was unauffällig ist (Licht aus, Fenster zu, Rollladen oben), steht nicht da. Hat ein Bereich mehrere Thermometer, rät Sunflow
nicht: Es nimmt das, was in Home Assistant beim Bereich als Temperatursensor eingetragen ist, oder das, was du hier unter
**„Entität hinzufügen“** wählst. Eine gewählte Entität ersetzt alle ihrer Art aus dem Bereich; andere Entitäten, etwa ein
CO₂-Sensor, stehen mit Namen und Wert zusätzlich da. Ohne Bereich genügen auch einzelne Entitäten. Geschaltet wird nichts.

### Leitungen

Eine Leitung nimmt ohne Angaben den kurzen Weg mit einem Knick. Ein Klick auf die Leitung wählt das
Objekt, von dem sie ausgeht. Ist ein Objekt mit Energie gewählt,
zeigt die Szene die Punkte seiner Leitung: Ziehen an der Leitung legt dort einen neuen Punkt an und
verschiebt ihn, das Plus auf einem Stück fügt einen Punkt ein, Punkte
lassen sich ziehen, und der zuletzt angeklickte wird mit dem roten Knopf oder der Entf-Taste
entfernt. So folgt die Linie dem echten Kabel, etwa an der Straße entlang statt durch die Gärten.
Das grüne Quadrat am gewählten Objekt ist sein Anschlusspunkt: Dort verlassen oder erreichen die
Leitungen das Objekt, etwa den Hausanschluss im Keller. Es lässt sich ziehen; ein Doppelklick oder die
Entf-Taste setzt es zurück auf die Mitte der Seite zur Leitung. Ist ein Gerät gewählt, sitzt ein
weiteres grünes Quadrat am Ende seiner Leitung am Haus oder Wechselrichter: Damit lässt sich jede
Leitung einzeln an eine eigene Stelle des Ziels legen. Die Leitung dient nur der Anzeige.

### PV-Felder

Ein PV-Feld liegt auf einer Fläche seines Objekts: einer Dachseite, einer Fassade oder einem
Zaun. Auf Gestellen (beim Feld „Neigung“ über 0, dazu „Ausrichtung der Gestelle“
und „Reihenabstand“; im JSON `tilt`, `facing`, `row_spacing`; „Module übereinander je Gestell“,
`stack`, legt z. B. zwei quer liegende Module auf ein Gestell) haben die Module ihre eigene
Neigung und Richtung, auf Flachdächern wie auf geneigten Dächern, etwa ein flaches Pultdach mit
Modulen in beide Richtungen. `facing` zählt im Uhrzeigersinn von der Vorderseite des Objekts
(90: nach links, 180: nach hinten). `offset_up` setzt die erste Reihe genau so weit über die Traufe,
auf dem Flachdach so weit von der Dachkante, zu der die Module zeigen; `columns` gibt die Module
je Reihe, `offset` verschiebt sie zur Seite,
`row_spacing` den Abstand von Reihe zu Reihe (ohne Angabe mit Platz für den Schatten bei tiefer
Sonne). Bei flach liegenden Modulen (Neigung 0) lässt ein Reihenabstand über der Modulhöhe Platz
zwischen den Reihen, etwa für einen Laufweg. Der Reihenabstand zählt von Mitte zu Mitte.
„Modulabstand in der Reihe“ (`column_gap`) ist die freie Lücke zwischen den Modulen einer Reihe;
ohne Angabe liegen sie nur mit dem schmalen Modulabstand (`gap`) nebeneinander. Reihen, die Rücken an Rücken in entgegengesetzte Richtungen zeigen, sind zwei Felder mit
demselben Reihenabstand. Ein Ost-West-Zelt auf dem Flachdach sind zwei Felder mit `facing` 90 und
270, deren `offset_up` so gewählt ist, dass sich ihre Rückseiten in der Mitte treffen. Mehrere
Felder je Fläche sind möglich.

Flach auf einem geneigten Dach dürfen Module über den Rand **hinausragen**: über Traufe und First bis zur
Mitte des Moduls, über den Ortgang bis 30 cm. Das passiert nur, wenn du es so einstellst („Reihen“,
„Module je Reihe“, „Versatz“, ein negativer „Abstand von der Traufe“ oder Ziehen mit der Maus) oder wenn
sonst kein einziges Modul auf das Dach passt. Der Editor zeigt dann, um wie viel sie an welcher Kante
überstehen. Über die schrägen Kanten eines Walmdachs ragen sie nicht.

An einem **Zaun oder Sichtschutz** liegen die Module flach an der gewählten Seite („Fassade/Seite
vorn“ oder „hinten“) oder stehen dort schräg ab wie ein **Vordach**: Dafür stellst du „Vordach:
Neigung“ über 0 (gemessen von der Waagerechten; im JSON `tilt`). Das Vordach fällt vom Zaun nach außen
ab; mit „steigt vom Zaun weg an“ (`rising`) steigt es nach außen, und die Module schauen über den Zaun
zurück. Es ist an der Oberkante des Zauns befestigt oder in der Höhe „Befestigung am Zaun“
(`offset_up`), auch durch Ziehen mit der Maus. Ohne Angabe von Reihen oder Anzahl ist es eine Reihe
tief. Reihen, die unter den Boden reichen würden, fallen weg. Für beide Seiten zugleich legst du zwei
Felder an. Bifaziale Module zählen am Vordach ihre Rückseite zu 60 %.

Ebenso an der **Fassade eines Gebäudes** (auch Garage): Mit „Vordach: Neigung“ über 0 hängen die Module
schräg ab. Ohne Höhenangabe sind sie an der Kante des Dachs befestigt, außen am Dachüberstand (bei
einem Pultdach hinten an der hohen Kante; an Giebelseiten und bei Flachdächern an der Oberkante der
Wand); seitlich reichen sie dann so weit wie die Dachkante, also auch über die Hauswand hinaus. Mit „Befestigung über der Unterkante der Fassade“ hängen sie in dieser Höhe an der Wand. Unter einem Pultdach reicht die hintere Fassade bis zur hohen Traufe, auch
für Module flach an der Wand. Dachüberstand, Balkone und alles andere in der Szene verschatten das
Vordach wie jedes Feld.

- **Prognosefläche** verbindet das Feld mit einer Fläche deiner PV-Prognose. Davon hängen die
  Live-Werte ab und der Vergleich mit dem Gelernten. Sunflow zeigt Richtung und Neigung „im Modell“
  neben denen „laut Prognose“; weichen sie ab, stimmt die Nordrichtung, die Drehung oder die
  Dachneigung nicht, oder die Angabe bei der Prognose. Liegt ein anderes Feld derselben Fläche wie die
  Prognose, gilt das abweichende als Feld mit eigener Ausrichtung (etwa ein Vordach an den Optimierern
  eines Dach-Strings): dann kommt statt der Warnung nur ein Hinweis.
- **Module**: Typ aus der Liste (z. B. 54 Zellen, 425 Wp) oder eigene Maße und Leistung, hochkant
  oder quer, Anzahl, Reihen und Module je Reihe. „Anzahl und Strings aus der Konfiguration“
  übernimmt, was Sunflow von der Anlage schon weiß. Die **Farbe der Zellen** ändert nur das Aussehen;
  ein Modul aus der Gerätedatenbank bringt seine mit, wenn das Datenblatt sie nennt.
- **Module aus der Gerätedatenbank**: „In der Gerätedatenbank suchen“ findet ein Modul nach
  Hersteller und Modell. **„Erweiterte Suche“** öffnet ein Fenster mit Filtern, etwa Leistung,
  Maße, Gewicht, Zelltechnik, Farben, Schnee- und Windlast, Garantie und Prüfungen, dazu
  Seiten. Die Treffer stehen am PC in einer Tabelle, ein Klick auf eine Spalte sortiert sie, auf dem
  Handy in einer Liste. Ein Wert, den das Datenblatt nicht nennt, erfüllt seinen Filter nicht. Welche
  Filter erscheinen, bestimmt die Gerätedatenbank; eine ältere kennt nur Text und Leistung.
- **Lage**: Der blaue Anfasser auf dem Feld verschiebt den Block der Module auf seiner Fläche.
- **Strings**: Abschnitte ordnen die Module Strings zu. Gezählt wird reihenweise von unten links;
  ein Abschnitt ohne Anzahl nimmt den Rest. Ohne Abschnitte gelten die Strings der Prognosefläche.
- **geplant (noch nicht installiert)**: Das Feld gibt es noch nicht. Es wird heller gezeichnet,
  nimmt nicht an den Live-Werten teil und bekommt mit der Verschattung eine Ertragsschätzung. So
  lässt sich eine Anlage oder Erweiterung vor dem Kauf durchspielen.
- **fremde Anlage (wirft nur Schatten)**: Die Module gehören nicht zu deiner Anlage, etwa auf dem
  Dach des Nachbarn. Sie werden gezeichnet und werfen Schatten, bekommen aber keinen Ertrag,
  keinen String und keine Live-Werte und fehlen in den Summen.

### Das Grundstück

Ohne ausgewähltes Objekt zeigt die rechte Seite das Grundstück:

- **Himmelsrichtung**: wohin die Rückseite des Grundstücks zeigt (0 Nord, 90 Ost, 180 Süd,
  270 West). Danach richten sich Sonne, Schatten und die Ausrichtung aller PV-Felder.
- **Standort (GPS)**: „Wie Home Assistant“, „Aus einer Zone“, „Eigener Standort“ mit Breiten- und
  Längengrad, oder der Standort des Geräts in deiner Hand. Dazu die Höhe über dem Meer, der
  Ertrag einer optimalen Anlage am Ort, die [Klimadaten von PVGIS](#klimadaten-von-pvgis) und der
  **Horizont in der Ferne**: je Himmelsrichtung, wie viele Grad Berge, Wald oder Häuser außerhalb
  der Szene über den Horizont ragen. „Horizont aus den Messwerten vorschlagen“ trägt ein, was
  Sunflow gelernt hat: bis zu welcher Sonnenhöhe in jeder Richtung alle Prognoseflächen bei klarem
  Himmel dunkel bleiben, obwohl die Sonne vor ihnen steht. Es braucht dafür Flächen mit mindestens
  zwei Monaten Historie, die auch eine hohe Sonne kennen. Was die Szene selbst verschattet (nach
  der zuletzt berechneten „Verschattung und Licht“), ist ausgenommen: Der Vorschlag enthält nur,
  was die Szene nicht erklärt. Er ist zu prüfen: Nahe Bäume oder Häuser, die alle Flächen zugleich
  verschatten und in der Szene fehlen, zählen mit. Was nur eine Fläche verschattet, gilt als nah
  und bleibt außen vor.
- **Form und Größe**: Rechteck mit Breite und Tiefe oder freie Form, deren Ecken du in der Szene
  ziehst (Plus fügt eine Ecke ein, Doppelklick entfernt sie). Jede Kante bekommt ihren Rand:
  Hecke, Zaun, Mauer oder keinen. An den Kanten steht ihre Länge. Ein Klick auf einen Rand in der
  Szene öffnet diese Einstellungen und markiert sein Feld.
- **Gelände**: Belag des Bodens, ein gleichmäßiges Gefälle in Prozent mit Richtung, und **freies
  Gelände** aus Höhenpunkten: Ein Klick in die Szene setzt einen Punkt, ziehen verschiebt ihn,
  Umschalt+Ziehen hebt und senkt ihn, ein Doppelklick entfernt ihn. Der Boden geht durch alle
  Punkte und verläuft dazwischen weich; mit „Verlauf: geradlinig“ verläuft er gerade zwischen
  benachbarten Punkten, und jeder Punkt formt nur seine Umgebung. Ränder, Wege und Gebäude
  folgen ihm; Gebäude stehen waagerecht auf einem Sockel.
- **Höhenlinien**: Oben im Hinweis „Linien“ wählen und Punkt für Punkt klicken, „Linie fertig“
  oder Esc beendet sie. Entlang einer Linie hat der Boden ihre Höhe (beginnt bei der Höhe des
  Bodens am ersten Punkt). Ihre Punkte ziehst du, das Plus fügt einen ein, ein Doppelklick
  entfernt ihn; Umschalt+Ziehen hebt und senkt die ganze Linie, die Höhe steht auch in der
  Liste unter „Gelände“. Mit Höhenlinien verläuft der Boden immer geradlinig: Zwei Linien einen
  Meter auseinander auf 0 und 1 m ergeben eine Rampe, drei (0 m, 1 m, 0 m) einen Wall, vier
  (0, 1, 1, 0 m) einen Wall mit flacher Krone. Hinter der äußersten Linie geht der Boden mit
  ihrer Höhe weiter.
- **Licht und Darstellung**: Helligkeit bei Nacht und Tag, Qualität (niedrig für schwache
  Geräte), Sterne und Mond (der Mond steht, wo er wirklich steht, mit seiner Phase), die **Sonnenbahn**
  des Tages als Bogen über dem Grundstück mit einem Punkt je voller Stunde und der Sonne darauf (so ist
  die Himmelsrichtung auf einen Blick zu sehen), Jahreszeiten an Bäumen und Rasen, Schnee auf den Modulen, und die
  **Bewegung der Energie**: „flüssig“ (Standard) zeichnet 30-mal pro Sekunde, „sparsam“ 12-mal, „aus“ zeigt
  die Linien ohne Bewegung und belastet Rechner und Tablet nicht.
- **Objekte**: alle Objekte der Szene zum Auswählen.

Darunter:

- **Neu vorschlagen aus der Konfiguration** ersetzt die Szene durch einen frischen Vorschlag.
- **Als Datei sichern** lädt das Grundstück mit allen Objekten als JSON-Datei herunter, zum
  Aufheben oder Weitergeben. Die Datei enthält auch den Standort, wenn einer eingetragen ist.
- **Aus Datei laden …** ersetzt die Szene dieses Grundstücks durch die aus einer solchen Datei.
  Sunflow prüft sie vorher; passt etwas nicht, bleibt alles, wie es ist, und die Meldung nennt die
  Stelle. Gespeichert wird erst mit „Speichern“, und „Rückgängig“ holt die vorige Szene zurück.

### Mehrere Grundstücke

Stehen die Geräte auf mehreren Grundstücken (Haus und Gartengrundstück, zweites Gebäude), bekommt
jedes seine eigene Szene mit eigener Himmelsrichtung und eigenem Standort. Das Plus neben dem
Namen legt im Editor ein weiteres an (höchstens 12), „Dieses Grundstück löschen …“ entfernt eines.
Gewechselt wird oben im Menü: Der Reiter „Grundstück“ trägt dann den Namen des gezeigten, ein
Klick darauf öffnet die Liste aller. Im Editor wechseln auch die Reiter über der Szene.

Hat ein Grundstück einen eigenen Standort, rechnen Lernen und Planung den Sonnenstand für die
Prognoseflächen seiner PV-Felder an diesem Standort, nicht an dem von Home Assistant. Liegt eine
Fläche auf mehreren Grundstücken mit eigenem Standort, zählt das erste.

## Verschattung und Ertrag

![Verschattung](images/property-shading.png)

„Verschattung und Licht“ → „PV-Module“ → „Berechnen“ schickt von jedem Modul Strahlen zur Sonne, für jeden
Stand, den sie im Jahr erreicht, und prüft, was dazwischen steht: Gebäude, Gauben, Zäune, Mauern,
andere Module, Gelände, der Horizont und Bäume, mit Laub (Mai bis Oktober) und ohne. Gerechnet
wird im Browser; das dauert je nach Szene und Gerät von Sekunden bis zu ein paar Minuten. Das
Ergebnis bleibt gespeichert.

Weitere Strahlen gehen von jedem Modul über seine Hälfte des Himmels. Sie zeigen, wie viel vom
**Himmelslicht** (dem diffusen Licht aus allen Richtungen, in Mitteleuropa etwa die Hälfte des
Jahreslichts) Gebäude, Bäume, Gelände und Horizont dem Modul nehmen. Ein Hochhaus vor einem Carport
kostet so auch an trüben Tagen Ertrag, nicht nur, wenn es die Sonne verdeckt. Änderst du die Szene, meldet Sunflow, dass neu zu rechnen ist.

- **Module einfärben**: „Verlust im Jahr“ färbt jedes Modul nach dem Anteil des direkten Lichts,
  den es übers Jahr verliert, von Hellgelb (0 %) bis Violett (ab 40 %); „Schatten zum Zeitpunkt“ zeigt den Schatten am gewählten Tag zur
  gewählten Uhrzeit.
- **Tabelle der PV-Felder**: je Feld kWp, geschätzter Jahresertrag, mittlerer Verlust an direktem
  Licht, das am stärksten verschattete Modul und unter „Himmel“ der mittlere Verlust an
  Himmelslicht; darunter die Summen für Vorhandenes und Geplantes. Zum Namen
  gehört die Prognosefläche; lesen sich zwei Felder trotzdem gleich, werden sie nummeriert.
- **Strings: Ertrag und Verlust durch Schatten**: je String kWp und Jahresertrag, auch wenn er
  über mehrere Felder geht, und was der Schatten elektrisch kostet. In Reihe bremst
  das schwächste Zellfeld alle, bis seine Bypass-Diode es überbrückt; Module mit Optimierer sind
  davon frei. Die Spalten zeigen den Verlust nur nach dem Licht, wie der String verschaltet ist,
  ohne Optimierer und mit Optimierern an jedem Modul. So siehst du, ob sich Optimierer lohnen.
  Welches Modul einen Optimierer trägt, stellst du beim PV-Feld unter **Optimierer** ein: je Modul
  eines der Geräte seiner Prognosefläche, „geplant“ für eines, das erst noch verbaut wird, oder keins;
  „An allen Modulen“ setzt alle auf einmal.
  Hängen **Module verschiedener Typen** in einem String (etwa alte und neue nach einer Erweiterung),
  führt er trotzdem nur einen Strom: Module, die mehr könnten, werden gebremst, schwächere überbrückt
  ihre Bypass-Diode, wenn das mehr bringt. Diesen Verlust nennt die Tabelle beim String, er gilt bei
  jedem Licht und ist im Ertrag enthalten. Gerechnet wird mit dem „Strom im Arbeitspunkt (Impp)“
  jedes Moduls aus dem Datenblatt; ohne Angabe schätzt Sunflow ihn aus Leistung und Größe.
- **Karte je PV-Feld**: der Schattenanteil je Sonnenhöhe und -richtung aus der Szene, daneben,
  was Sunflow für dieselbe Prognosefläche aus den Messwerten gelernt hat. Liegen die kräftigen
  Felder an denselben Stellen, passt die Szene; sonst fehlt ein Schattenwerfer oder er steht anders.

Der **Jahresertrag** ist eine Schätzung: der Ertrag je kWp einer optimal ausgerichteten Anlage am
Ort, umgerechnet auf Richtung und Neigung jedes Felds, abzüglich dessen, was der Schatten seine
Strings kostet. Ein bifazialer PV-Zaun zählt seine Rückseite und das vom Boden zurückgeworfene
Licht mit; zurückgeworfen wird nach dem Belag rings um jedes Feld (etwa 6 m weit), Sand und Kies
mehr als Rasen, Asphalt weniger. Bifaziale Module auf Gestellen zählen ihre Rückseite zu 60 % (die
Reihen verschatten den Boden darunter). Was die Szene der Rückseite nimmt (die Sonne von hinten und
ihre Hälfte des Himmels), zieht Sunflow ab; die Tabelle nennt es als „Rückseite … % verschattet“. Den Ausgangswert trägst du unter „Standort (GPS)“ ein (aus einer Ertragskarte oder vom
Installateur), holst ihn von PVGIS, oder Sunflow nimmt einen groben Wert nach dem Breitengrad.

Unter der Tabelle steht der **Ertrag je Monat** als Balken (geplante Felder heller obendrauf): das
Licht auf jedes Feld Monat für Monat mit seinem Schatten, gewichtet mit dem Wetter der Monate, aus
PVGIS, wenn abgerufen, sonst typisch für Mitteleuropa (Monatsmittel 1991 bis 2020 des Deutschen
Wetterdienstes). Im Dezember kommen dort fast drei Viertel des Lichts gestreut vom ganzen Himmel, im
Sommer knapp die Hälfte: Flache und nach Norden geneigte Dächer bringen darum im Winter mehr, als der
Lauf der Sonne erwarten lässt, und Schatten kostet dann weniger. Auch dass kühle Module mehr leisten,
zählt mit. Zuerst zählen alle Strings mit. Ein
Klick auf einen String, am Diagramm oder in der String-Tabelle, lässt ihn weg; ein weiterer Klick zählt
ihn wieder mit, „Alle“ nimmt alle wieder auf. Hat ein String bestehende und geplante Module, hat er zwei
Knöpfe, „· vorhanden“ und „· geplant“: jeder zählt nur seinen Teil, so lassen sich auch die geplanten Module
allein zeigen. Felder ohne String heißen nach ihrem Feld. Fährst du mit der Maus über einen Monat
(oder tippst ihn an), steht dort sein Wert.
Der Umschalter „je kWp“ zeigt stattdessen jedes Feld als eigene Linie, geteilt durch seine Leistung: so
siehst du, welche Neigung und Ausrichtung in welchem Monat mehr bringt (etwa steile Module im Winter).
Ein Klick auf ein Feld blendet es aus oder wieder ein; unter dem Diagramm stehen die Werte des gezeigten Monats.

**Eigenverbrauch und Ersparnis** rechnet Sunflow gegen deinen gemessenen Verbrauch des letzten
Jahres: ein mittlerer Tag je Monat, Stunde für Stunde. Ein Speicher nimmt den Überschuss bis zu
90 % seiner Größe auf; seine Größe lässt sich ändern, um andere Speicher durchzuspielen. Dazu der
Anteil selbst verbraucht, Einspeisung, Bezug, Autarkie und die Ersparnis im Jahr mit dem mittleren
Bezugspreis und der Einspeisevergütung aus deiner Konfiguration. Mit den Kosten der geplanten
Felder (oder ohne geplante: der ganzen Anlage) nennt Sunflow, nach wie vielen Jahren sie sich
rechnen. Es braucht dafür Messwerte aus jedem Monat des letzten Jahres. Für den **Speicher** nennt
Sunflow, bis zu welcher Größe jede weitere kWh noch mindestens 25 € im Jahr spart (etwa 400 € je kWh
über 15 Jahre); für jeden **Wechselrichter** mit AC-Leistung, was andere Größen kappen würden und ab
welcher Größe es unter 1 % bleibt.

Zwei Verluste zieht die Schätzung außerdem ab und nennt sie unter der Tabelle:

- **Kappung**: Hat ein Wechselrichter-Objekt seine „Höchste AC-Leistung“, schneidet er die
  PV-Felder seiner Prognoseflächen dort ab. Gerechnet über ein Jahr mit klarem Himmel alle zehn
  Minuten, mit dem Schatten jedes Moduls, angerechnet nach dem Anteil direkten Lichts. Daneben
  steht das Verhältnis von kWp zu kW, so lässt sich auch ein Wechselrichter vor dem Kauf prüfen.
- **Alterung**: Ein PV-Feld mit „Eingebaut im Jahr“ verliert je Jahr seit dem Einbau die
  „Alterung der Module“ (unter „Standort“, üblich 0,3 bis 0,7 %) oder das, was beim Modul steht. Geplante
  Felder sind neu.
- **Datenblattwerte**: Unter „Weitere Datenblattwerte“ beim PV-Feld stehen der Temperaturkoeffizient (wie
  viel Leistung warme Module verlieren), die Betriebstemperatur NOCT (wie warm sie werden) und die Alterung
  im ersten und je weiteres Jahr. Ein Modul aus der Gerätedatenbank bringt mit, was sein Datenblatt nennt;
  „Werte neu übernehmen“ holt es für ein früher gewähltes Modul nach. Leere Felder rechnen mit üblichen
  Werten (−0,35 %/K, 45 °C). Die Alterung im Datenblatt ist der garantierte Höchstwert, nennt es nur die
  Leistung am Ende der Garantie, rechnet Sunflow sie daraus aus.

### Genauigkeit

Alle Erträge, Verluste, Einsparungen und Amortisationszeiten auf dieser Seite sind **Näherungen
aus einem vereinfachten Modell, keine zugesagten Werte**. Sie helfen, Varianten zu vergleichen und
grobe Fehler zu finden; vor einem Kauf ersetzen sie weder ein Ertragsgutachten noch das Angebot
eines Fachbetriebs. Die wichtigsten Vereinfachungen:

- Der Ertrag je kWp ist ohne PVGIS nur nach dem Breitengrad geschätzt; auch mit PVGIS ist er ein
  langjähriges Mittel, einzelne Jahre weichen davon ab (oft 5 bis 10 %).
- Der Schatten kommt aus der Szene, wie du sie gebaut hast: Höhen, Abstände und Bäume sind so genau
  wie deine Angaben. Das direkte Licht rechnet Sunflow mit klarem Himmel, das Licht vom Himmel
  (diffus) mit einem üblichen Anteil je Monat, als käme es von überall gleich stark.
- Eigenverbrauch und Ersparnis nehmen einen mittleren Tag je Monat statt echter Wetterverläufe;
  an wechselhaften Tagen liegt der echte Eigenverbrauch darunter.
- Die Preise bleiben, wie sie heute sind; Wartung, Zinsen, Steuern und die Alterung eines Speichers
  fehlen. Der Speichervorschlag rechnet mit etwa 400 € je kWh über 15 Jahre.
- Wechselrichter, Kabel und Verschmutzung sind nur pauschal im Ausgangswert enthalten; für die
  Temperatur der Module zählen übliche Monatswerte, nicht das Wetter bei dir.

### Klimadaten von PVGIS

Für eine bessere Schätzung kann Sunflow den Dienst PVGIS der Europäischen Kommission (Joint
Research Centre) fragen: den Ertrag je kWp für jede deiner PV-Flächen aus langjährigen
Satellitendaten und den Horizont aus dem Geländemodell.

Das geschieht nur, wenn du es freigibst, und nur auf deinen Klick („Freigeben und Klimadaten
abrufen …“ unter „Standort (GPS)“). Gesendet werden der Standort des Grundstücks, auf etwa einen
Kilometer gerundet, sowie Neigung und Richtung jeder PV-Fläche. Die Freigabe ziehst du dort oder
unter [Einstellungen → Anzeige](einstellungen.md#anzeige) zurück. „Horizont aus den Klimadaten
übernehmen“ trägt den Horizont von PVGIS in die Szene ein.

### Licht an den Fenstern

„Verschattung und Licht“ → „Fenster“ → „Berechnen“ zeigt für jedes Fenster eines Gebäudes (auch
Dachfenster und Gauben), wie viel Licht es bekommt und was ihm geplante Module und Markisen davon
nehmen:

- **Sonne**: Stunden am Tag bei klarem Himmel, im Mittel des Jahres, gezählt nach dem besonnten Teil
  des Glases.
- **Himmel**: wie viel vom Himmelslicht ankommt. 100 % bekäme das gleiche Fenster, wenn nichts davor
  stünde.
- **Licht**: der Verlust im Jahr durch das, was oben angehakt ist – „mit den geplanten Modulen“ (alle
  PV-Felder, die als geplant markiert sind, auch auf einem Zaun) und „mit ausgefahrener Markise“. Die Spalte
  erscheint nur, wenn etwas geplant ist oder eine Markise da ist, und etwas davon angehakt ist. Die Markise zählt nur
  von April bis September, im Winterhalbjahr gilt sie als eingefahren (auf der Südhalbkugel umgekehrt).

„verdeckt“ steht bei Fenstern, vor denen direkt etwas steht, etwa eine angebaute Garage. Fenster hinter
einem Anbau fehlen in der Liste. Dachfenster und Gauben heißen nach ihrer Dachseite. Namen, Farben und
Räume kannst du danach ändern, ohne neu zu berechnen.

Ein Klick auf ein Fenster zeigt es Monat für Monat, als Licht eines üblichen Jahres oder als
Sonnenstunden, und sagt den Unterschied zwischen Sommer und Winter. „Fenster einfärben“ zeigt das
Licht in der Szene, dunkel für wenig, gelb für viel. Gerechnet wird im Browser, gespeichert wird nichts.

Die Werte sind zum Vergleichen gedacht, nicht als Nachweis: Licht, das Nachbarwände oder die Unterseite
eines Vordachs zurückwerfen, fehlt darin, ebenso, was das Glas selbst schluckt.

### Licht in den Räumen

![Licht in den Räumen](images/property-light.png)

„Verschattung und Licht“ → „Räume“ zeigt, wie hell es im Haus ist und was geplante Module daran ändern.
Voraussetzung sind [eingezeichnete Räume](#räume-im-grundriss); gerechnet wird von selbst, auch nach jeder
Änderung.

- **Zwei Pläne**, „bisher“ und „mit Modulen“, färben die Räume fließend von dunkel über gedämpft und hell
  bis sehr hell; die Striche in der Legende zeigen, wo eine Stufe endet. Zeigst du auf eine Stelle, stehen dort Lux
  und Stufe. Gemeint ist ein gleichmäßig grauer Tag ohne Lampe, in Tischhöhe. Die Linie zeigt, bis wohin es ohne
  die Module sehr hell ist. Ein Klick vergrößert einen Plan. Ist nichts geplant, gibt es nur einen.
- **„Vergleich“, „Trüb“, „Sonnig“**: „Vergleich“ rechnet immer mit demselben trüben Tag (10 000 Lux draußen) und
  eignet sich, um Räume und Planungen zu vergleichen. „Trüb“ und „Sonnig“ zeigen die Räume zu einem **Monat und
  einer Uhrzeit**, „Jetzt“ stellt beides auf den Augenblick. Bei „Sonnig“ siehst du den Sonnenfleck in Tischhöhe,
  dazu kommt das Licht, das Boden, Wände und der Boden draußen zurückwerfen. Die Szene stellt ihren Sonnenstand mit.
- **„mit ausgefahrener Markise“** (nur mit einer Markise in der Szene) gilt für Pläne, Liste und Kalender. Darunter
  steht, welchen Räumen die Markise wie viel Licht nimmt. Von Oktober bis März gilt sie als eingefahren (auf der
  Südhalbkugel von April bis September), außer im „Vergleich“, der keinen Monat kennt.
- **„Rollläden“** (nur wenn Fenster das Häkchen „mit Rollladen“ haben) stellt, wie weit sie offen sind, für alle
  zusammen. Der geschlossene Teil deckt das Glas von oben ab und gilt für Pläne, Liste und Kalender. Darunter steht, welchen
  Räumen die Rollläden wie viel Licht nehmen. **„Rollläden wie jetzt“** übernimmt einmal die Stellung aus Home Assistant, für jeden
  [verbundenen Raum](#räume-mit-home-assistant-verbinden) den Mittelwert seiner Rollläden. Sunflow bewegt dabei keinen Rollladen. Licht durch
  die Schlitze und gekippte Lamellen zählen nicht. Was die geplanten Module nehmen, steht weiter für offene Rollläden da.
  Das Häkchen setzt du im Grundriss am gewählten Fenster, „Alle Fenster haben Rollläden“ setzt es überall an den Wänden; bei
  Dachfenstern und Gauben steht es in den Einstellungen des Gebäudes.
- **Offene Räume, Durchgänge und Glastüren** geben Licht weiter: Räume ohne Wand dazwischen zählen dafür wie ein
  einziger, hinter Glastür und Durchgang ist es an der Tür am hellsten. Meist ist das weniger, als man erwartet: Der
  Raum dahinter bleibt oft in derselben Stufe, der Farbverlauf zeigt den Unterschied trotzdem.
- **Treppenöffnungen** verbinden die Etagen: Was oben auf die Öffnung fällt, hellt den Raum darunter auf, am meisten
  gleich unter der Öffnung, und ein heller Raum unten gibt auch etwas nach oben ab. Beide Etagen müssen dafür
  eingeteilt sein. Die Stufen nehmen etwa die Hälfte weg.
- **Dachfenster im Flachdach** hellen den Raum darunter auf, am meisten gleich unter dem Fenster. Gerechnet wird mit
  einem geraden Schacht mit weißen Wänden durch Dach und Decke.
- **Im Dachgeschoss** zählen Giebelfenster, Dachfenster und Gauben. Ein Dachfenster bringt deutlich mehr Licht als
  eine Gaube gleicher Breite, weil es zum Himmel zeigt. Gerechnet werden nur Stellen, an denen es mindestens 1 m hoch ist. Der Teil eines
  Dachfensters über einer waagerechten Decke zählt nicht. Fenster im Schrägdach eines Hauses ohne eingeteiltes Dachgeschoss
  und im Dach von Anbauten beleuchten keinen Raum.
- **Im Keller** zählt, was Erdreich, Lichtschacht, Stufen und Abdeckung vom Licht übrig lassen und was die Wände des
  Schachts zurückwerfen. Mehr Licht bringen ein breiterer, nach oben weiterer oder weiß gestrichener Schacht
  und ein offener Schacht statt eines Gitterrosts. Auch dann bleibt ein übliches Kellerfenster „dunkel“; wohnlich hell
  wird es erst mit einem Lichthof oder am Hang.
- **Die Liste** nennt die Räume, die am meisten verlieren, zuerst. Kellerräume ohne Fenster stehen am Ende und zählen
  nicht als dunkelster Raum.
- **Ein geöffneter Raum** zeigt über das Jahr, wann es ohne Lampe hell genug ist (mindestens „hell“, neben dem
  Sonnenfleck). Ein zweiter Kalender zeigt, in welchem Monat und zu welcher Uhrzeit die Sonne hereinscheint
  und wann die Module sie wegnehmen. Ein Klick auf eine Stelle stellt diese Zeit ein, „Im Haus ansehen“ zeigt
  ihn räumlich. Dafür braucht das Grundstück einen Standort.
- **„Fenster ausprobieren“** öffnet den Grundriss mit dem Werkzeug „Fenster“. „Zurück zum Haus“ führt wieder
  hierher, neu gerechnet.

Als geplant zählen PV-Felder mit dem Häkchen „geplant“, und ein Carport oder Terrassendach, wenn alle Module
darauf geplant sind. Steht das Dach schon, stellst du beim Carport „Steht schon“ auf „ja“.

Die Werte sind eine **Näherung**: Möbel, Vorhänge, Sonnenflecken durch Treppenöffnungen fehlen,
Glas und Wandfarben sind angenommen, ebenso das übliche Licht draußen; Dämmerung und durchziehende Wolken
zählen nicht. Ein Raum kann in Wirklichkeit eine Stufe heller oder dunkler sein, der
Unterschied zwischen beiden Plänen ist verlässlicher. Zum Nachprüfen misst du an einem gleichmäßig grauen Tag
die Beleuchtungsstärke auf dem Tisch und kurz danach draußen unter freiem Himmel: innen geteilt durch außen,
in Prozent, ist der Tageslichtquotient. Dunkel heißt unter 0,3 %, gedämpft bis 0,7 %, hell bis 1,5 %. Ein
Nachweis, etwa nach DIN EN 17037, ist das nicht.

### Vergleich mit den Messwerten

Was Sunflow aus den Messwerten lernt ([PV nach Sonnenstand](bedienung.md#analyse)), kennt einen
Sonnenstand erst, wenn die Sonne dort an einem klaren Tag stand: Seit Herbst gelernt, weiß es
nichts über die hohe Sommersonne. Die Szene dagegen kennt die Schattenwerfer aus jeder Richtung.

Sunflow prüft deshalb im Schattenbetrieb, ob die Szene diese Lücke füllen kann: Es hält die
tiefsten und die höchsten Sonnenstände testweise aus dem Lernen heraus und sagt sie aus dem Rest
vorher, einmal mit dem üblichen Faktor der Fläche und einmal mit der Verschattung aus der Szene.
Unter Analyse → „PV nach Sonnenstand (Test)“ zeigt die Kachel **Grundstücksmodell für nie
gemessene Sonnenstände** die Abweichung je Stunde für beide. Geplant wird damit noch nicht; die
Kachel erscheint, sobald die Verschattung berechnet ist, das PV-Feld einer Prognosefläche
zugeordnet ist und genug klare Stunden vorliegen.

## Mit einem Assistenten bearbeiten

Ein KI-Assistent kann die Szene über den [MCP-Server](mcp.md#grundstück-bearbeiten) lesen und,
wenn du es dort ausdrücklich freigibst, auch ändern: „stell eine Garage neben das Haus“, „leg ein
zweites Grundstück für den Garten an“. Jede Änderung lässt sich zurücknehmen.
