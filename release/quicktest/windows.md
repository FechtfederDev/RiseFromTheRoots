# Quick test for Windows with an AMD or NVIDIA card

(Deutsch: siehe unten)

You need Windows 10 or 11 (64 bit; Windows 11 for AMD), a graphics card with at least 8 GB of video memory (AMD from the RX 5000 series
on, or NVIDIA from the RTX 20 series on), 10 GB of RAM or more, 40 GB of free space on C: and your own copy of The Settlers II (Gold Edition, folder with `DATA` and `GFX`).
Nothing is installed in Windows, with one exception: if the Microsoft Visual C++ runtime is missing, its installer asks for permission.

AMD on Windows is experimental and has not been tried on a real computer with a Radeon yet. Your result helps, also a failure.

1. Update the graphics driver (amd.com or AMD Software; nvidia.com or the NVIDIA App), then restart the computer.
2. Extract the whole zip (right-click, "Extract All"), best into a short path such as `C:\rfr`.
3. Double-click `quicktest.bat`. If it does not find the game, it asks for the folder. Then read the licence of the model and answer `j` or `y`.
   The first run downloads about 12 GB (AMD: up to 16 GB if the card is not recognised) and then converts 3 graphics.
4. Attach the file `quicktest-result.txt` from this folder to an issue at https://github.com/FechtfederDev/RiseFromTheRoots/issues, also if it says NOT PASSED.
   It is plain text without your user name and without images; you can read it before you upload it.

If the test passes, `RiseFromTheRootsSetup.exe` converts everything. It continues with what is already there.
To remove everything, delete this folder and `%LOCALAPPDATA%\rfr`.

---

# Kurzprobe für Windows mit AMD- oder NVIDIA-Karte

Nötig sind Windows 10 oder 11 (64 Bit; für AMD Windows 11), eine Grafikkarte mit mindestens 8 GB Grafikspeicher (AMD ab der
RX-5000-Reihe oder NVIDIA ab der RTX-20-Reihe), ab 10 GB RAM, 40 GB freier Platz auf C: und deine eigene Kopie von Die Siedler 2 (Gold Edition, Ordner mit `DATA` und `GFX`).
In Windows wird nichts installiert, mit einer Ausnahme: Fehlt die Visual-C++-Laufzeit von Microsoft, fragt deren Installer nach Erlaubnis.

AMD unter Windows ist experimentell und noch nicht auf einem echten Rechner mit Radeon erprobt. Dein Ergebnis hilft, auch ein Fehlschlag.

1. Grafiktreiber aktualisieren (amd.com oder AMD Software; nvidia.com oder NVIDIA App), danach den Rechner neu starten.
2. Das zip ganz entpacken (Rechtsklick, „Alle extrahieren“), am besten in einen kurzen Pfad wie `C:\rfr`.
3. `quicktest.bat` doppelklicken. Findet die Probe das Spiel nicht, fragt sie nach dem Ordner. Danach die Lizenz des Modells lesen und mit `j`
   antworten. Der erste Lauf lädt etwa 12 GB (AMD: bis 16 GB, wenn die Karte nicht erkannt wird) und wandelt dann 3 Grafiken um.
4. Die Datei `quicktest-result.txt` aus diesem Ordner an ein Issue auf https://github.com/FechtfederDev/RiseFromTheRoots/issues hängen, auch wenn darin NOT PASSED
   steht. Sie ist reiner Text ohne deinen Benutzernamen und ohne Bilder, du kannst sie vorher lesen.

Besteht die Probe, wandelt `RiseFromTheRootsSetup.exe` alles um und macht mit dem Vorhandenen weiter.
Alles wieder entfernen: diesen Ordner und `%LOCALAPPDATA%\rfr` löschen.
