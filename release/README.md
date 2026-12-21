# Rise from the Roots – Installation

Deutsch zuerst, [English below](#rise-from-the-roots--installation-english).

*Rise from the Roots* gibt *Die Siedler 2* (über das freie Remake Return to the Roots) eine neue, detailreichere Optik. Die neuen
Gebäudegrafiken werden **nicht mitgeliefert**: Sie sind aus den Originalgrafiken abgeleitet und dürfen nicht verteilt werden. Das
Setup rechnet sie auf deinem Rechner aus deiner eigenen Kopie von *Die Siedler 2* mit dem freien Bildmodell FLUX.2-klein
(Apache-2.0) nach einem mitgelieferten Rezept. Mitgeliefert sind das Spiel selbst, die selbst gebauten Grafiken (Bäume, Felder,
Steine, Symbole), Bodentexturen aus freien Quellen und alle Echtzeit-Effekte.

## Was du brauchst

- Linux mit Python 3.10 bis 3.14 (geprüft: Ubuntu 24.04, Fedora 44, Arch). Windows 10/11: eigenes Paket (unten, „Windows“),
  fertiges Set übernehmen oder mit einer AMD- oder NVIDIA-Karte selbst umwandeln (experimentell). Eine macOS-Version gibt es noch nicht,
  weil keine Möglichkeit bestand, sie zu bauen und zu testen; Beiträge aus der Community sind willkommen.
- *Die Siedler 2* Gold Edition (der Ordner mit `DATA` und `GFX`). Er wird nur gelesen.
- Zum Umrechnen (Linux; Windows unten): AMD-Grafikkarte mit ROCm (`/dev/kfd`) und **mindestens 8 GB Grafikspeicher** (FLUX, empfohlen; unter 12 GB
  mit Hinweis, weil es auf einer echten 8-GB-Karte noch nicht erprobt ist), 10 GB RAM (ComfyUI belegt
  beim Umrechnen gemessen höchstens 6,7 GB), rund 45 GB freier Platz (wofür: „Platzbedarf“ unten) und Internet für den ersten Lauf (PyTorch, ComfyUI und Modelle, zusammen rund
  15 GB). NVIDIA geht vermutlich, ist aber nicht erprobt. Bei einer Karte unter 8 GB hält das Setup mit einem Hinweis
  an: Dann nimmst du ein fertiges Set von einem anderen eigenen Rechner (Setup ohne Umwandlung, unten). Ein Set für kleinere
  Karten ist für eine spätere Version geplant.
  Meldet die Karte ihren Speicher falsch, geht es auf eigene Gefahr trotzdem: `--vram-ignorieren` (im Browser „Trotzdem installieren“).
  Ohne Grafikkarte rechnet das Setup auf dem Prozessor, das dauert sehr lange: gemessen rund 16 Minuten je Bild (Ryzen 7 5800X),
  für alle Bilder also mehrere Tage.
  Andere Karten rechnen leicht andere Bilder als unsere. Das ist in Ordnung: Das Setup prüft jedes Bild gegen dein Original und
  gegen Kennzahlen im Rezept. Fällt eins durch, bleibt dort das Original, am Ende steht, wie viele übernommen wurden.
- Zum Spielen: eine Grafikkarte mit OpenGL 3.3 und die üblichen Desktop-Bibliotheken (Mesa, X11). Alles andere bringt das Spiel mit.

## In drei Schritten

```bash
./setup.sh --s2 ~/spiele/S2        # oder ohne --s2, dann fragt es; im Browser: ./setup.sh --oberflaeche
game/RiseFromTheRoots.sh          # spielen, wenn das Setup fertig ist („Spielen: …“ im Protokoll)
```

1. **Das Setup prüft** deine Siedler-2-Kopie und den Rechner und kopiert die Originaldaten ins Spiel.
2. **Es lädt ComfyUI und die Modelle** (Lizenz wird vorher angezeigt, `--ja` bestätigt sie ohne Frage) und rechnet die Gebäude,
   die 21 Ladebildschirme, die Wintergebäude und die Bodentexturen. Auf einer Radeon RX 9070 XT dauert das rund 2 Stunden. Jede
   neue Grafik wird geprüft; fällt eine durch, zeigt das Spiel dort einfach das Original.
3. **Es setzt alles ins Spiel ein** (`game/hd/`). Erst jetzt ist Rise from the Roots spielbar: `game/RiseFromTheRoots.sh`. Im Spiel schaltet F5 die neue Optik an und aus,
   F6 öffnet eine Konsole für Feineinstellungen (`help` zeigt alles, `reset graphics` stellt die Grafik zurück).

Abbrechen geht jederzeit (Strg+C, Rechner aus). Derselbe Aufruf noch einmal macht dort weiter.

**Ohne die umgewandelten Grafiken geht es nicht:** Rise from the Roots braucht das Grafikset aus Schritt 2 und 3 oder ein
fertiges Set (unten). Ohne startet nur Return to the Roots mit einer Fehlermeldung, dass die Grafiken fehlen. Das ist keine
technische, sondern eine gestalterische Entscheidung: Neue Gebäude, Eigenbau-Grafiken, Effekte und Oberfläche sind aufeinander
abgestimmt und sollen aus einem Guss wirken. Startmenü-Eintrag und Desktop-Symbol legt das Setup deshalb erst an, wenn die
Grafiken im Spiel sind.

```bash
./setup.sh --nur-pruefen --s2 ~/spiele/S2   # nur prüfen, ob der Rechner bereit ist, nichts laden
./setup.sh --s2 ~/spiele/S2 --nur 3         # Probe: nur die ersten 3 Grafiken
./setup.sh --oberflaeche --lan              # Oberfläche im Browser, auch vom Handy (QR-Code im Terminal)
./setup.sh --modelle-von ~/ComfyUI/models   # vorhandene Modelldateien verwenden statt laden
./setup.sh --comfy-url http://127.0.0.1:8188   # ein schon laufendes ComfyUI verwenden
./RfR_AssetConverter.sh                    # Asset Converter: einzelne Grafiken neu rechnen (eigenes Fenster)
```

Exit-Code 0: alle Bilder bestanden, 3: mindestens ein Bild weicht ab (dort bleibt das Original), sonst Fehler mit Meldung. Die
Oberfläche und die Hilfe gibt es auf Deutsch und Englisch (`--sprache de|en`, `RFR_SPRACHE`, sonst Systemsprache).

**Wenn etwas nicht geht:** `game/RiseFromTheRoots.sh --pruefen` sagt, ob das Spiel auf deinem System startet und welche Bibliothek
fehlt. Ist dein Python neuer als 3.14, ein älteres daneben installieren und `RFR_PYTHON=/pfad/zu/python3.14 ./setup.sh` starten.
Grafikkarten unter 8 GB: Das Setup rechnet FLUX dort nicht und verweist auf ein fertiges Set von einem anderen eigenen
Rechner (`--set-uebernehmen`); `--backend cpu` rechnet FLUX bewusst auf dem Prozessor (sehr langsam).

## Platzbedarf und was danach frei wird

Das Setup selbst ist nur wenige MB groß. Den Platz brauchen die Werkzeuge, mit denen es die Grafiken auf deinem Rechner
rechnet. Die Systemprüfung verlangt deshalb rund 45 GB frei (NVIDIA: 40 GB), und zwar dort, wo die Bibliothek liegt
(Linux `~/.local/share/rfr`, Windows `%LOCALAPPDATA%\rfr`). Aufteilung für AMD unter Linux:

| Was | Wo (in der Bibliothek) | Größe | Nach dem Setup |
|---|---|---|---|
| Python-Umgebung mit PyTorch für die Grafikkarte (bei AMD samt ROCm-Laufzeit) | `comfyui-venv/` | rund 17 GB¹ | auf Wunsch entfernt |
| Bildmodell FLUX.2-klein mit Textencoder und VAE | `comfyui/models/` | 8,9 GB | auf Wunsch entfernt |
| ComfyUI (das Programm, das das Modell ausführt) | `comfyui/` | 0,1 GB | auf Wunsch entfernt |
| Bodentexturen: Quellen von ambientCG und Rechenstand | `boden/` | rund 1,3 GB | auf Wunsch entfernt |
| Zwischenbilder (Rohbild je Gebäude) | `werkbank/jobs/` | rund 0,5 GB² | auf Wunsch entfernt |
| Beim Installieren vorübergehend: das geladene PyTorch-Paket | Temp-Ordner | einige GB | räumt pip selbst weg |
| Originalgrafiken aus deiner Kopie | `originale/` | 13 MB | bleibt (Asset Converter) |
| Fertiges Paket | `assets/` | unter 1 GB | bleibt (Wiederaufnahme, Set weitergeben) |
| Spiel mit den neuen Grafiken | Installationsordner | rund 1 GB | bleibt |

¹ Gemessen an einer ComfyUI-Umgebung mit PyTorch für ROCm auf dem Entwicklungsrechner (PyTorch allein 14 GB); für NVIDIA
ist sie kleiner, nicht gemessen. ² Geschätzt: rund 240 Bilder zu je etwa 2 MB.

Zusammen rund 30 GB, der Rest ist Reserve. **Am Ende fragt das Setup**, ob es Modell und Rechenumgebung samt
Zwischendateien entfernen soll (im Fenster zwei Knöpfe, auf der Kommandozeile j/N, Vorgabe behalten). Später geht es
jederzeit mit `./setup.sh --aufraeumen` (Windows: `setup.bat --aufraeumen`). Danach bleiben nur Spiel, Grafikset und
Originale, wenige GB. Was du dabei aufgibst: Der Asset Converter startet ComfyUI aus dieser Umgebung und braucht das Modell zum Neurechnen. Ein neuer
Setup-Lauf richtet beides wieder ein (Download rund 16 GB) und überspringt alle schon fertigen Grafiken.

## Wenn Grafiken abgelehnt werden

Das Setup prüft jedes neue Bild gegen dein Original: Form, Lage und Farben müssen zu den Kennzahlen im Rezept passen.
Fällt eins durch, steht es als „abgelehnt“ bzw. „nicht übernommen“ in der Liste. Was du tun kannst:

1. **Nichts.** Im Spiel steht an dieser Stelle die Original-Grafik, alles andere ist neu. Spielbar ist es trotzdem.
2. **Das Setup noch einmal starten.** Es überspringt alle bestandenen Grafiken und rechnet nur die abgelehnten neu. Das
   hilft nach einem Abbruch, Absturz oder Speicherfehler. Bei einer echten Abweichung kommt auf derselben Karte meist
   dasselbe Bild heraus, weil das Rezept den Zufallswert festlegt.
3. **Asset Converter** (`RfR_AssetConverter.sh`, Windows `RfR_AssetConverter.bat`, Doppelklick genügt; er endet, wenn du sein Fenster schließt): das Gebäude mit anderen Zufallswerten (bis zu 6 je
   Auftrag) oder geänderter Beschreibung neu rechnen, die Ergebnisse neben dem Original vergleichen, das passende behalten
   und mit „Ersetzen“ ins Spiel tauschen (rückgängig machbar, wirkt nach einem Neustart des Spiels). ComfyUI startet der
   Converter beim ersten Rechnen selbst aus der Umgebung des Setups; der Auftrag zeigt „ComfyUI startet“, und das erste Bild
   lädt das Modell (gemessen rund 10 s Start und 40 s fürs erste Bild, danach rund 10 s je Bild). Nach 10 Minuten ohne
   Auftrag und beim Beenden des Converters (Strg+C oder Fenster schließen) endet dieses ComfyUI wieder und gibt Grafik- und
   Arbeitsspeicher frei. Läuft schon ein ComfyUI (Port 8188, oder seine Adresse in `RFR_COMFY_URL`), nimmt er das und lässt
   es laufen. Hast du die Rechenumgebung mit `--aufraeumen` entfernt, nennt er den Weg zurück (Setup noch einmal starten).
   Er nimmt das Spiel, in das das Setup das Set eingesetzt hat; einen anderen Ordner nennst du ihm einmal mit `--spiel <Spielordner>`.
4. **Ein fertiges Set von einem anderen Rechner** übernehmen, auf dem die Grafik bestanden hat (Abschnitt unten).

Eine Einstellung, die Prüfung zu lockern, gibt es bewusst nicht. Besteht keine der ersten 5 Grafiken, hält das Setup an:
Meistens hilft dann ein neuerer Grafiktreiber. Bitte melde dich in dem Fall mit der Datei `paket.json` und `comfyui.log`.

## Fertige Spielstände zum Ausprobieren

Fünf Partien liegen bei, in denen schon alles steht: Hauptmenü, Einzelspieler, „Spiel laden“. Du übernimmst die Römer, die anderen
Völker spielt der Computer.

| Spielstand | Was dich erwartet |
|---|---|
| `green-five-nations` | Grünland, große Siedlungen aller fünf Völker, alle verbündet |
| `green-rivals` | Grünland, zwei gegen zwei: ein Verbündeter, zwei Gegner, an der Grenze wird schon gekämpft |
| `green-harbour` | Grünland mit Meer, drei eigene Häfen und eine Werft, verbündet |
| `wasteland-five-nations` | Ödland, alle fünf Völker, verbündet |
| `winter-five-nations` | Winter, alle fünf Völker, verbündet |

Die Karten gehören zu Return to the Roots (GPL-3.0).

**Spielstände und Presets aus Return to the Roots:** Hast du RttR schon installiert, übernimmt Rise from the Roots bei
jedem Start dessen Spielstände, Replays, Erweiterungs-Presets (Endlosspiel → Erweiterungen) und eigene Karten (Linux
`~/.s25rttr`, Windows `Saved Games\Return To The Roots`). Du findest sie unter „Spiel laden“ und spielst einfach weiter.
Kopiert wird nur, was neu oder geändert ist; in RttR selbst ändert sich nichts, und was du in Rise from the Roots
speicherst, bleibt hier. Spielstände ab RttR 0.9 laden, einen Spielstand aus einer neueren RttR-Fassung als der, auf der
Rise from the Roots aufbaut, lehnt das Spiel unter Umständen mit einer Meldung ab.

## Fertiges Set von einem anderen Rechner (ohne Grafikkarte)

Du kannst auf dem starken Rechner umrechnen und auf einem schwächeren spielen. Auf dem starken Rechner nach dem Setup
`./setup.sh --set-exportieren set.zip`, auf dem anderen (mit eigener Siedler-2-Kopie derselben Fassung)
`./setup.sh --set-uebernehmen set.zip --s2 ~/spiele/S2` oder in der Oberfläche (`./setup.sh --oberflaeche --browser`)
„Fertiges Set verwenden“. Die Oberfläche fragt nach dem Installationsort (Vorgabe `~/Games/RiseFromTheRoots`, auf dem
Steam Deck geht auch die SD-Karte) und legt auf Wunsch einen Eintrag im Anwendungsmenü und ein Symbol auf dem Desktop an;
auf der Kommandozeile dasselbe mit `--ziel ~/Games/RiseFromTheRoots`. Das Setup prüft jede Datei
und jede Grafik; was durchfällt, zeigt das Spiel im Original. Das Set ist aus deiner Siedler-2-Kopie abgeleitet: nur zwischen
deinen eigenen Rechnern weitergeben.

## Windows

Das Windows-Paket (`RiseFromTheRoots-<Version>-windows.zip`, darin der Ordner `RiseFromTheRoots-<Version>`) bringt das Spiel und ein eigenes Python mit (nichts installieren, keine
Administratorrechte). Es kann ein **fertiges Set übernehmen**, das ein anderer eigener Rechner umgerechnet hat, oder **mit einer
AMD- oder NVIDIA-Karte selbst umwandeln** (experimentell, siehe unten).

1. Das zip ganz entpacken (Rechtsklick, „Alle extrahieren“), nicht aus dem zip heraus starten.
2. `RiseFromTheRootsSetup.exe` doppelklicken. Die Setup-Seite öffnet sich in einem eigenen Fenster (Edge im
   App-Modus, ohne Edge der Standardbrowser).
3. Siedler 2: Liegt Siedler 2 an einem üblichen Ort (bei GOG etwa `C:\GOG Games\Settlers 2 Gold Edition`), erkennt
   das Setup sie von selbst und zeigt einen grünen Haken. Sonst mit „Durchsuchen …“ den Ordner mit `DATA` und `GFX`
   wählen.
4. „Fertiges Set verwenden“ ist vorgewählt. Liegt die zip-Datei des Sets neben dem Ordner `RiseFromTheRoots-<Version>` (USB-Stick), steht sie
   schon im Feld, sonst „Durchsuchen …“.
5. Installationsort: Vorgabe ist `%LOCALAPPDATA%\Programs\RiseFromTheRoots` (ohne Administratorrechte), mit
   „Durchsuchen …“ oder im Feld änderbar. Darunter die Haken „Eintrag im Startmenü“ und „Symbol auf dem Desktop“ (beide an,
   angelegt werden sie erst, wenn das Set eingesetzt ist). Ist dort schon eine Fassung installiert, aktualisiert das Setup sie; Spielstände und Einstellungen (`userdata\`) bleiben.
6. „Einsetzen“ installiert das Spiel, prüft jede Datei und Grafik und setzt das Set ein; ein Balken zeigt den Fortschritt in
   Prozent, das Protokoll darunter jede Stufe, am Ende ein grüner Haken. Auf älteren Rechnern dauert das einige Minuten.
   Enthält das Set keine einsetzbaren Grafiken, gibt es keinen Start und keine Verknüpfung (ohne Grafiken startet nur Return to
   the Roots mit einer Fehlermeldung).
7. „Weiter“ und „Spiel starten“, oder später über Startmenü oder Desktop. Das Setup-Fenster darf dann zu, das Setup endet
   mit ihm. Den Setup-Ordner (bzw. das zip) brauchst du danach nur für ein neues Set oder eine neue Fassung. Systemprüfung, Lizenz und Modellwahl gehören nur zur eigenen Umwandlung und
   erscheinen mit einem fertigen Set nicht.

Startet die exe nicht (etwa ein Virenscanner hält sie auf), geht dasselbe mit `setup.bat` (zeigt die Ausgabe in einem
schwarzen Fenster), ohne Oberfläche in der Eingabeaufforderung:
`setup.bat --s2 "C:\GOG Games\Settlers 2 Gold Edition" --set-uebernehmen "E:\set.zip" --ja`; mit
`--ziel "%LOCALAPPDATA%\Programs\RiseFromTheRoots"` installiert es dorthin (samt Startmenü und Desktop, abwählbar mit
`--verknuepfungen startmenue` oder `keine`), ohne `--ziel` bleibt das Spiel im Setup-Ordner.
Meldungen des Setups stehen in `arbeit\setup-log.txt`.

### Selbst umwandeln unter Windows (experimentell)

Nötig sind eine Grafikkarte mit mindestens 8 GB Grafikspeicher (AMD ab der RX-5000-Reihe oder NVIDIA ab der RTX-20-Reihe), ein
aktueller Treiber des Herstellers, 10 GB RAM und 40 GB freier Platz (mit erkannter AMD-Karte 30 GB). Für AMD-Karten ist Windows 11
vorgesehen, unter Windows 10 warnt das Setup nur. Im Setup „Selbst umwandeln“ wählen. Das Setup lädt ein eigenes vollständiges Python (von python.org, mit Prüfsumme),
PyTorch, ComfyUI und das Modell nach `%LOCALAPPDATA%\rfr`. Ein vorhandenes Python, der PATH und die Registry bleiben unberührt;
nur wenn die Visual-C++-Laufzeit von Microsoft fehlt, fragt deren Installer nach Administratorrechten. Zum Entfernen den Ordner
`%LOCALAPPDATA%\rfr` löschen. Erst ausprobieren: `quicktest.bat` wandelt drei Grafiken um (`QUICKTEST.md`).
**AMD-Karten: experimentell, noch nicht auf einem echten Windows-Rechner mit Radeon erprobt.** Das Setup lädt dafür PyTorch mit ROCm
aus der Paketquelle von AMD (für eine Karte rund 1,5 GB) und rechnet vor dem Start eine kleine Probe auf der Karte; scheitert sie,
hilft meist ein neuerer Treiber von amd.com. Auf älteren AMD-Karten (etwa RX 580, Vega) und auf Intel-Karten geht die Umwandlung unter
Windows nicht, das Setup sagt das und rechnet nicht von allein auf dem Prozessor. Mit weniger als 10 GB RAM hilft auf eigene Gefahr
`--ram-ignorieren` (lagert auf die Platte aus, sehr langsam).

## Hardware-Anforderungen (Messwerte)

Messgerät: Radeon RX 9070 XT, Ryzen 7 5800X, Fedora 44.

| Spielen | Wert |
|---|---|
| Untergrenze | Steam Deck, 1280×800, voller Look: 33 bis 60 fps je nach Karte. Gemessen am 22.12.2026 bei Zoom 1 mit VSync (Werkseinstellung): Ödland mit fünf Völkern 60 fps (1%-Low 59), große Grünland-Partie 33 fps (Median 33,3 ms, 1%-Low 30); ohne Bildratenbremse 33 bis 64 fps. Am meisten kosten Grünland mit viel Wiese und einzelne Zoomstufen (um 2× bis 25 fps). Kein verlässliches 60-fps-Gerät, darunter ohne Gewähr. |
| 4K (gemessen) | Ryzen 7 5800X und RX 9070 XT, Werkseinstellungen, ohne VSync (22.12.2026): Zoom 1 je nach Karte 65 bis 80 fps (12,4 bis 15,3 ms je Bild), Einbrüche bis rund 40 fps; herangezoomt (1,5 bis 3) über 100 fps; ganz herausgezoomt (0,5 bis 0,75) rund 50 fps, auf großen Grünland-Karten Einbrüche bis 30 fps. 60 fps sind bei 4K nicht durchgehend erreicht. 1440p auf demselben Rechner: über 100 fps. |

| Umwandeln (einmalig) | VRAM | RAM | Dauer (RX 9070 XT) |
|---|---|---|---|
| FLUX.2-klein | Karte ab 8 GB. Gemessen unter harter 6-GiB-Grenze mit denselben Bildern (Prozess 5,8 GiB), auf einer echten 8-GB-Karte noch nicht erprobt | ComfyUI höchstens 6,7 GB | rund 1,5 h (239 Gebäude mit je rund 20 s, 21 Ladebilder mit je rund 37 s), dazu Boden rund 1 h |
| Boden | keine GPU | – | rund 1 h auf dem Prozessor |
| Fertiges Set übernehmen | keine GPU | – | nicht gemessen |

**Nicht gemessen:** NVIDIA, Intel, Radeon RX 580, Windows, Umwandlung ohne passende Grafikkarte.

## Bekannte Grenzen

- Unter Windows ist die eigene Umwandlung experimentell: mit AMD-Karten ab der RX-5000-Reihe und NVIDIA-Karten ab der RTX-20-Reihe,
  beide noch nicht auf einem echten Windows-Rechner erprobt (Abschnitt „Windows“).
- Texturenpacks liegen nicht bei, eigene kannst du im Spielordner unter `userdata/.s25rttr/textures/<Name>/` ablegen
  (Windows `userdata\textures\<Name>\`), das Spiel bietet sie dann zur Auswahl an.
- Eine neue Fassung in denselben Ordner wie eine ältere entpackt: Das Setup übernimmt beim nächsten Start den
  Spielordner der älteren Fassung (`spiel/`) samt Spielständen, Einstellungen und Grafikset nach `game/`.

## Was zurück soll

Die Zeitmessung liegt in `messungen/messung-computer-<datum>.json`: Hardware, Zeiten je Grafik und Gesamtdauer,
keine Grafiken. Bitte diese Datei an ein Issue auf https://github.com/FechtfederDev/RiseFromTheRoots/issues hängen.

## Was du nicht weitergeben darfst

`data/`, `game/hd/` und `game/share/s25rttr/S2/` enthalten Daten aus deiner Siedler-2-Kopie bzw. daraus erzeugte
Grafiken. Sie sind nur für deine eigenen Rechner gedacht.

---

# Rise from the Roots – Installation (English)

*Rise from the Roots* gives *The Settlers II* (through the free remake Return to the Roots) a new, more detailed look. The new
building graphics are **not included**: they are derived from the original graphics and must not be distributed. The setup computes
them on your computer from your own copy of *The Settlers II* with the free image model FLUX.2 klein (Apache-2.0), following a
recipe that comes with the setup. Included are the game itself, the self-made graphics (trees, fields, stones, icons), ground
textures from free sources and all real-time effects. The interface and the help are available in German and English
(`--sprache de|en`, `RFR_SPRACHE`, otherwise the system language).

## What you need

- Linux with Python 3.10 to 3.14 (tested: Ubuntu 24.04, Fedora 44, Arch). Windows 10/11: a package of its own (below, "Windows"),
  for importing a finished set or converting on an AMD or NVIDIA card (experimental). There is no macOS version yet, because there
  was no way to build and test one; contributions from the community are welcome.
- *The Settlers II* Gold Edition (the folder with `DATA` and `GFX`). It is only read.
- For converting (Linux; Windows below): an AMD graphics card with ROCm (`/dev/kfd`) and **at least 8 GB of graphics memory** (FLUX, recommended; below
  12 GB with a note, because it has not been tried on a real 8 GB card yet), 10 GB RAM (ComfyUI
  used at most 6.7 GB while converting), about 45 GB of free disk space (what for: "Disk space" below) and internet for the first run (PyTorch, ComfyUI and the models,
  about 15 GB). NVIDIA probably works but is untested. With a card below 8 GB the setup stops with a note: then
  import a finished set from another computer of yours (setup without conversion, below). A set for smaller cards is planned
  for a later version.
  If the card reports its memory wrongly, you can go ahead at your own risk: `--vram-ignorieren` (in the browser "Install anyway").
  Without a graphics card the setup computes on the processor, which takes very long: about 16 minutes per image measured (Ryzen 7
  5800X), so several days for all images.
  Other cards compute slightly different images than ours. That is fine: the setup checks every image against your original and
  against key figures in the recipe. If one fails, the original stays there; the end of the run says how many were accepted.
- For playing: a graphics card with OpenGL 3.3 and the usual desktop libraries (Mesa, X11). The game brings everything else.

## In three steps

```bash
./setup.sh --s2 ~/games/S2         # or without --s2, then it asks; in the browser: ./setup.sh --oberflaeche
game/RiseFromTheRoots.sh          # play once the setup has finished ("Play: …" in its output)
```

1. **The setup checks** your copy of Settlers II and the computer and copies the original data into the game.
2. **It downloads ComfyUI and the models** (the license is shown first, `--ja` confirms it without asking) and computes the
   buildings, the 21 loading screens, the winter buildings and the ground textures. On a Radeon RX 9070 XT this takes about 2 hours.
   Every new graphic is checked; if one fails, the game simply shows the original there.
3. **It installs everything into the game** (`game/hd/`). Only now can you play Rise from the Roots: `game/RiseFromTheRoots.sh`. In the game F5 switches the new look on and
   off. F6 opens a console for fine tuning (`help` lists everything, `reset graphics` restores the defaults).

You can stop at any time (Ctrl+C, switch the computer off). Running the same command again continues where it stopped.

**It does not work without the converted graphics:** Rise from the Roots needs the graphics set from steps 2 and 3 or a finished
set (below). Without it only Return to the Roots starts, with an error message that the graphics are missing. This is a design
decision, not a technical limit: the new buildings, the self-made graphics, the effects and the interface are made to match and
should look like one piece. That is why the setup creates the Start menu entry and the desktop icon only once the graphics are
in the game.

```bash
./setup.sh --nur-pruefen --s2 ~/games/S2    # only check whether the computer is ready, download nothing
./setup.sh --s2 ~/games/S2 --nur 3          # trial: only the first 3 graphics
./setup.sh --oberflaeche --lan              # browser interface, also from a phone (QR code in the terminal)
./setup.sh --modelle-von ~/ComfyUI/models   # use existing model files instead of downloading
./setup.sh --comfy-url http://127.0.0.1:8188   # use a ComfyUI that is already running
./RfR_AssetConverter.sh                    # Asset Converter: recompute single graphics (window of its own)
```

Exit code 0: all images passed, 3: at least one image deviates (the original stays there), otherwise an error with a message.

**If something does not work:** `game/RiseFromTheRoots.sh --pruefen` tells you whether the game starts on your system and which library is
missing. If your Python is newer than 3.14, install an older one next to it and start with
`RFR_PYTHON=/path/to/python3.14 ./setup.sh`. Graphics cards below 8 GB: the setup does not compute FLUX there and points to a finished set from another computer of
yours (`--set-uebernehmen`); `--backend cpu` computes FLUX on the processor on purpose (very slow).

## Disk space and what is freed afterwards

The setup itself is only a few MB. The space is needed by the tools that compute the graphics on your computer. The system
check therefore asks for about 45 GB free (NVIDIA: 40 GB) where the library lives (Linux `~/.local/share/rfr`, Windows
`%LOCALAPPDATA%\rfr`). Breakdown for AMD on Linux:

| What | Where (in the library) | Size | After the setup |
|---|---|---|---|
| Python environment with PyTorch for the graphics card (on AMD including the ROCm runtime) | `comfyui-venv/` | about 17 GB¹ | removed on request |
| Image model FLUX.2 klein with text encoder and VAE | `comfyui/models/` | 8.9 GB | removed on request |
| ComfyUI (the program that runs the model) | `comfyui/` | 0.1 GB | removed on request |
| Ground textures: sources from ambientCG and work state | `boden/` | about 1.3 GB | removed on request |
| Intermediate images (raw image per building) | `werkbank/jobs/` | about 0.5 GB² | removed on request |
| Temporarily while installing: the downloaded PyTorch package | temp folder | a few GB | pip cleans it up |
| Original graphics from your copy | `originale/` | 13 MB | stays (Asset Converter) |
| Finished package | `assets/` | below 1 GB | stays (resume, passing on a set) |
| Game with the new graphics | installation folder | about 1 GB | stays |

¹ Measured on a ComfyUI environment with PyTorch for ROCm on the development machine (PyTorch alone 14 GB); for NVIDIA it is
smaller, not measured. ² Estimated: about 240 images of about 2 MB each.

About 30 GB in total, the rest is headroom. **At the end the setup asks** whether to remove the model and the compute
environment with the intermediate files (two buttons in the window, y/N on the command line, default keep). Later you can do
it any time with `./setup.sh --aufraeumen` (Windows: `setup.bat --aufraeumen`). Afterwards only game, graphics set and
originals remain, a few GB. What you give up: the Asset Converter starts ComfyUI from this environment and needs the model to recompute. A new setup run
sets both up again (about 16 GB download) and skips all finished graphics.

## When graphics are rejected

The setup checks every new image against your original: shape, position and colours must match the figures in the recipe.
If one fails, it shows as "rejected" or "not accepted" in the list. What you can do:

1. **Nothing.** The game shows the original graphic in that spot, everything else is new. It is still playable.
2. **Run the setup again.** It skips all accepted graphics and recomputes only the rejected ones. This helps after an
   abort, a crash or a memory error. With a real deviation the same card usually produces the same image again, because the
   recipe fixes the random seed.
3. **Asset Converter** (`RfR_AssetConverter.sh`, Windows `RfR_AssetConverter.bat`, a double click is enough; it ends when you close its window): recompute the building with other seeds (up to 6 per
   job) or a changed description, compare the results next to the original, keep the right one and swap it into the game
   with "Replace" (can be undone, takes effect after restarting the game). The converter starts ComfyUI by itself from the
   setup's environment when you first compute; the job shows "ComfyUI is starting", and the first image loads the model
   (measured about 10 s start and 40 s for the first image, then about 10 s per image). After 10 minutes without a job and
   when you quit the converter (Ctrl+C or closing the window) this ComfyUI stops again and frees graphics and main memory.
   If a ComfyUI is already running (port 8188, or its address in `RFR_COMFY_URL`), the converter uses it and leaves it
   running. If you removed the compute environment with `--aufraeumen`, it tells you the way back (run the setup again).
   It uses the game the setup put the set into; name a different folder once with `--spiel <game folder>`.
4. **Take over a finished set from another computer** where the graphic passed (section below).

There is deliberately no setting to loosen the check. If none of the first 5 graphics passes, the setup stops: a newer
graphics driver usually helps. In that case please get in touch with the files `paket.json` and `comfyui.log`.

## Saved games to try right away

Five games are included in which everything is already built: main menu, single player, "Load game". You take over the Romans, the
computer plays the other nations.

| Saved game | What to expect |
|---|---|
| `green-five-nations` | Green land, large settlements of all five nations, all allied |
| `green-rivals` | Green land, two against two: one ally, two enemies, fighting at the border has already begun |
| `green-harbour` | Green land with sea, three harbours and a shipyard of your own, allied |
| `wasteland-five-nations` | Wasteland, all five nations, allied |
| `winter-five-nations` | Winter, all five nations, allied |

The maps belong to Return to the Roots (GPL-3.0).

**Saved games and presets from Return to the Roots:** If RttR is already installed, Rise from the Roots takes over its
saved games, replays, add-on presets (unlimited play → add-ons) and own maps at every start (Linux `~/.s25rttr`, Windows
`Saved Games\Return To The Roots`). You find them under "Load game" and simply play on. Only new or changed files are
copied; nothing changes in RttR itself, and what you save in Rise from the Roots stays here. Saved games from RttR 0.9
onwards load; a saved game from an RttR version newer than the one Rise from the Roots is based on may be refused with a
message.

## Finished set from another computer (no graphics card)

You can convert on a strong computer and play on a weaker one. On the strong computer, after the setup:
`./setup.sh --set-exportieren set.zip`; on the other one (with your own Settlers II copy of the same version):
`./setup.sh --set-uebernehmen set.zip --s2 ~/games/S2`, or in the browser "Import a finished set". The interface asks for the
install location (default `~/Games/RiseFromTheRoots`, on the Steam Deck the SD card works too) and can add an application menu
entry and a desktop icon; on the command line the same with `--ziel ~/Games/RiseFromTheRoots`. The setup checks every file and
every graphic; whatever fails is shown as the original. The set is derived from your copy of Settlers II: only pass it between your
own computers.

## Windows

The Windows package (`RiseFromTheRoots-<version>-windows.zip`, containing the folder `RiseFromTheRoots-<version>`) brings the game and its own Python (nothing to install, no administrator rights).
It can **import a finished set** converted on another computer of yours, or **convert by itself on an AMD or NVIDIA card**
(experimental, see below).

1. Extract the whole zip (right-click, "Extract All"), do not start from inside the zip.
2. Double-click `RiseFromTheRootsSetup.exe`. The setup page opens in a window of its own (Edge in app mode,
   without Edge the default browser).
3. Enter the folder of your Settlers II installation (the one with `DATA` and `GFX`, for GOG e.g.
   `C:\GOG Games\Settlers 2 Gold Edition`) and press "Detect".
4. Under "Import a finished set" enter the set's zip file (if it lies next to the folder `RiseFromTheRoots-<version>` it is already filled in).
5. Install location: by default `%LOCALAPPDATA%\Programs\RiseFromTheRoots` (no administrator rights), changeable with
   "Browse …" or in the field, with the boxes "Start menu entry" and "Desktop icon" (both on, created only once the set is
   installed). An existing installation there
   is updated; saves and settings (`userdata\`) are kept.
6. "Install" installs the game, checks every file and graphic and installs the set. This takes a few minutes; the log
   below the progress bar shows every stage. If the set contains no usable graphics, there is no start and no shortcut
   (without the graphics only Return to the Roots starts, with an error message).
7. Play: "Start the game" on the page, or later from the start menu or the desktop. The setup window may then be
   closed; the setup ends with it. The remaining steps (system, model, conversion) are only for converting yourself; for
   an imported set the system check only asks for what the game needs.

If the exe does not start (e.g. held up by a virus scanner), `setup.bat` does the same and shows its output in a black
window; on the command line `--ziel FOLDER` installs there (with start menu and desktop entries, `--verknuepfungen keine` for none). The setup's messages are in `arbeit\setup-log.txt`.

### Convert yourself on Windows (experimental)

You need a graphics card with at least 8 GB of video memory (AMD from the RX 5000 series on, or NVIDIA from the RTX 20
series on), a current driver from its manufacturer, 10 GB of RAM and 40 GB of free space (30 GB with a recognised AMD card). For AMD
cards Windows 11 is intended; on Windows 10 the setup only warns. Choose "convert it yourself" in the setup. It downloads its own full Python (from python.org, checksum verified),
PyTorch, ComfyUI and the model to `%LOCALAPPDATA%\rfr`. An existing Python, the PATH and the registry stay untouched; only if the
Microsoft Visual C++ runtime is missing, its installer asks for administrator rights. To remove everything, delete `%LOCALAPPDATA%\rfr`.
Try it first: `quicktest.bat` converts three graphics (`QUICKTEST.md`).
**AMD cards: experimental, not yet tried on a real Windows computer with a Radeon.** The setup downloads PyTorch with ROCm from
AMD's package index (about 1.5 GB for one card) and runs a small computation on the card before it starts; if that fails, a newer
driver from amd.com usually helps. On older AMD cards (such as RX 580, Vega) and on Intel cards the conversion does not work on
Windows; the setup says so and does not silently fall back to the processor.
With less than 10 GB of RAM, `--ram-ignorieren` continues at your own risk
(swaps to disk, very slow).

## Hardware requirements (measured values)

Test machine: Radeon RX 9070 XT, Ryzen 7 5800X, Fedora 44.

| Playing | Value |
|---|---|
| Lower limit | Steam Deck, 1280×800, full look: 33 to 60 fps depending on the map. Measured 2026-12-22 at zoom 1 with VSync (default): wasteland game with five nations 60 fps (1% low 59), large greenland game 33 fps (median 33.3 ms, 1% low 30); uncapped 33 to 64 fps. Greenland maps with lots of meadow and some zoom levels cost the most (down to 25 fps around 2×). Not a reliable 60 fps device, no guarantee below that. |
| 4K (measured) | Ryzen 7 5800X and RX 9070 XT, default settings, no VSync (2026-12-22): zoom 1 65 to 80 fps depending on the map (12.4 to 15.3 ms per frame), dips to about 40 fps; zoomed in (1.5 to 3) above 100 fps; fully zoomed out (0.5 to 0.75) about 50 fps, dips to 30 fps on large green maps. 4K does not hold 60 fps throughout. 1440p on the same machine: above 100 fps. |

| Converting (one time) | VRAM | RAM | Time (RX 9070 XT) |
|---|---|---|---|
| FLUX.2 klein | card with 8 GB or more. Measured under a hard 6 GiB limit with the same images (process 5.8 GiB), not yet tried on a real 8 GB card | ComfyUI at most 6.7 GB | about 1.5 h (239 buildings at about 20 s each, 21 loading screens at about 37 s each), plus ground about 1 h |
| Ground | no GPU | – | about 1 h on the CPU |
| Import a finished set | no GPU | – | not measured |

**Not measured:** NVIDIA, Intel, Radeon RX 580, Windows, conversion without a suitable graphics card.

## Known limits

- Linux first. On Windows converting yourself is experimental and needs an AMD card (RX 5000 series or newer) or an NVIDIA card (RTX 20 series or newer); neither has been tried on a real Windows computer yet. NVIDIA on Linux is untested, Intel is not supported. Depending on the graphics card the conversion takes hours.
- There is no updater yet: a new version brings a new recipe, then run the setup again (it
  recomputes all entries so far).
- No texture packs are included; you can put your own into the game folder under `userdata/.s25rttr/textures/<name>/`
  (Windows `userdata\textures\<name>\`), and the game then offers them for selection.
- A new version extracted into the folder of an older one: on its next start the setup moves the older game folder
  (`spiel/`) with saves, settings and graphics set to `game/`.

## What goes back

The timing is written to `messungen/messung-computer-<date>.json`: hardware, times per graphic and total duration, no graphics, no names or folders.
Please attach this file to an issue at https://github.com/FechtfederDev/RiseFromTheRoots/issues.

## Legal notice

The new graphics are **not included**: they are derived from the original graphics and therefore must not be distributed. The setup
creates them on your computer from your own copy of *The Settlers II*. `data/`, `game/hd/` and `game/share/s25rttr/S2/` contain
data from your Settlers II copy or graphics generated from it. They are meant for your own computers only; do not pass them on.
