# Quick test for Linux with an NVIDIA card

(Deutsch: siehe unten)

You need a 64 bit Linux with Python 3.10 or newer, the proprietary NVIDIA driver (`nvidia-smi` shows the card), at least 8 GB of video memory,
10 GB of RAM or more, 40 GB of free space in your home folder and your own copy of The Settlers II (Gold Edition, folder with `DATA` and `GFX`).
No root rights are needed.

1. `nvidia-smi` must show the card and a driver version of at least 570. If not, update the driver with your distribution first.
2. Extract the archive and go into the folder.
3. Run `./quicktest.sh --s2 /path/to/settlers2`. Read the licence of the model and answer `j` or `y`.
   The first run downloads about 12 GB and then converts 3 graphics.
4. Attach the file `quicktest-result.txt` from this folder to an issue at https://github.com/FechtfederDev/RiseFromTheRoots/issues, also if it says NOT PASSED.
   It is plain text without your user name and without images; you can read it before you upload it.

If the test passes, `./setup.sh` converts everything. It continues with what is already there.
To remove everything, delete this folder and `~/.local/share/rfr`.

---

# Kurzprobe für Linux mit NVIDIA-Karte

Nötig sind ein 64-Bit-Linux mit Python ab 3.10, der proprietäre NVIDIA-Treiber (`nvidia-smi` zeigt die Karte), mindestens 8 GB
Grafikspeicher, ab 10 GB RAM, 40 GB freier Platz im Home-Ordner und deine eigene Kopie von Die Siedler 2 (Gold Edition, Ordner mit `DATA` und
`GFX`). Root-Rechte braucht es nicht.

1. `nvidia-smi` muss die Karte und eine Treiberversion ab 570 zeigen. Sonst zuerst den Treiber über die Distribution aktualisieren.
2. Das Archiv entpacken und in den Ordner wechseln.
3. `./quicktest.sh --s2 /pfad/zu/siedler2` starten. Die Lizenz des Modells lesen und mit `j` antworten.
   Der erste Lauf lädt etwa 12 GB und wandelt dann 3 Grafiken um.
4. Die Datei `quicktest-result.txt` aus diesem Ordner an ein Issue auf https://github.com/FechtfederDev/RiseFromTheRoots/issues hängen, auch wenn darin NOT PASSED
   steht. Sie ist reiner Text ohne deinen Benutzernamen und ohne Bilder, du kannst sie vorher lesen.

Besteht die Probe, wandelt `./setup.sh` alles um und macht mit dem Vorhandenen weiter.
Alles wieder entfernen: diesen Ordner und `~/.local/share/rfr` löschen.
