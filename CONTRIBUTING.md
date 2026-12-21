# Contributing

(Deutsch: siehe unten)

Bugs, ideas and questions: open an issue at https://github.com/FechtfederDev/RiseFromTheRoots/issues. Improved graphics are
passed on as a recipe entry, as described here.

## Improving a graphic

In the Asset Converter you can regenerate a building with your own description and seed, compare the result with the original
and the current graphic, and **replace** it in your installed package. If you like the result you can pass on the **recipe
entry**, so that others (and later versions) can generate the same picture on their own machine.

**Only text is passed on.** A recipe entry is a text file (format `rfr-rezept`) with the building name, model, description,
seed and checksums. It contains **no image** and nothing from the original Settlers II data: the graphics are derived from the
originals and must not be distributed (the recipe is the permitted way). Note that the **description is your own text**;
do not put anything into it that must not become public.

Steps:

1. Pick a building, adjust the description, let it compute seeds, compare ("original", "old: currently installed in the game",
   "new").
2. **Replace** (a second click confirms). The converter computes the picture the way the setup does, checks it (size, origin,
   transparent margin) and swaps it in only if the check passes. The old graphic is backed up (`<library>/sicherung/`), **undo
   replacement** restores it. The game reads the package at start-up: restart a running game afterwards.
   In a release folder the converter finds the game by itself; from the source tree set it once: `./RfR_AssetConverter.sh --spiel <game folder> --paket <package id> --rezept <recipe folder> --s2 <S2 folder>`.
3. **Export recipe entry** (or `./RfR_AssetConverter.sh --rezept-eintrag <building>`). The file is written to
   `<library>/rezepte/<building>.rfr-rezept` (library: `~/.local/share/rfr`, Windows `%LOCALAPPDATA%\rfr`).
4. Check it before passing it on: `./RfR_AssetConverter.sh --rezept-einreihen <your.rfr-rezept> <copy-of-erzeugen.rfr>` merges the entry
   into a **copy** of the package's recipe file (`deploy/pakete/<package>/erzeugen.rfr` in the source tree); a text diff shows
   exactly one changed or new line.
5. Passing it on: attach the file to an issue at https://github.com/FechtfederDev/RiseFromTheRoots/issues. It stays valid in later versions
   (format `rfr-rezept` version 1). The converter never uploads anything by itself.

---

# Mitmachen

Fehler, Ideen und Fragen: ein Issue auf https://github.com/FechtfederDev/RiseFromTheRoots/issues öffnen. Verbesserte Grafiken
gibst du als Rezept-Eintrag weiter, wie hier beschrieben.

## Eine Grafik verbessern

Im Asset Converter kannst du ein Gebäude mit eigener Beschreibung und eigenem Seed neu erzeugen, das Ergebnis mit dem Original
und der aktuellen Grafik vergleichen und es in dein eingesetztes Paket **ersetzen**. Gefällt dir das Ergebnis, kannst du den
**Rezept-Eintrag** weitergeben, damit andere (und spätere Versionen) dasselbe Bild auf ihrem Rechner erzeugen können.

**Was weitergegeben wird: nur Text.** Ein Rezept-Eintrag ist eine Textdatei (Format `rfr-rezept`) mit Gebäudename, Modell,
Beschreibung, Seed und Prüfsummen. Er enthält **kein Bild** und nichts aus den Originaldaten von Die Siedler 2, denn die
Grafiken sind aus den Originalen abgeleitet und dürfen nicht verteilt werden (das Rezept ist der erlaubte Weg).
Beachte: Die **Beschreibung ist dein Text**. Schreibe nichts hinein, das nicht öffentlich werden soll.

Ablauf:

1. Gebäude wählen, Beschreibung anpassen, Seeds rechnen lassen, Bilder vergleichen („Original“, „alt: aktuell im Spiel
   eingesetzt“, „neu“).
2. **Ersetzen** (zweiter Klick bestätigt). Der Converter rechnet das Bild wie das Setup, prüft es (Größe, Ursprung, Rand) und
   tauscht es nur, wenn die Prüfung besteht. Die alte Grafik wird gesichert (`<Bibliothek>/sicherung/`), **Ersetzung
   zurücknehmen** stellt sie wieder her. Das Spiel liest das Paket beim Start: ein laufendes Spiel danach neu starten.
   Im Release-Ordner findet der Converter das Spiel selbst; im Quellbaum einmal angeben: `./RfR_AssetConverter.sh --spiel <Spielordner> --paket <Paket-Id> --rezept <Rezeptordner> --s2 <S2-Ordner>`.
3. **Rezept-Eintrag exportieren** (oder `./RfR_AssetConverter.sh --rezept-eintrag <gebaeude>`). Die Datei liegt unter
   `<Bibliothek>/rezepte/<gebaeude>.rfr-rezept` (Bibliothek: `~/.local/share/rfr`, Windows `%LOCALAPPDATA%\rfr`).
4. Prüfen, bevor du sie weitergibst: `./RfR_AssetConverter.sh --rezept-einreihen <deine.rfr-rezept> <kopie-von-erzeugen.rfr>` reiht den
   Eintrag in eine **Kopie** der Rezeptdatei des Pakets ein (`deploy/pakete/<paket>/erzeugen.rfr` im Quellbaum); ein Textvergleich
   (`diff`) zeigt genau eine geänderte oder neue Zeile.
5. Weitergeben: Hänge die Datei an ein Issue auf https://github.com/FechtfederDev/RiseFromTheRoots/issues. Sie bleibt in späteren Versionen
   gültig (Format `rfr-rezept` Version 1). Der Converter lädt von sich aus nichts hoch.
