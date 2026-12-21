"""Readable names of the buildings in the prompt database, from its field `gruppe`
(gebaeude/<nation>/<season>/<type>/<state>)."""

VOLK = {"Romans": ("Römer", "Romans"), "Vikings": ("Wikinger", "Vikings"), "Africans": ("Nubier", "Nubians"),
        "Japanese": ("Japaner", "Japanese"), "Babylonians": ("Babylonier", "Babylonians")}
TYP = {"Headquarters": ("Hauptquartier", "Headquarters"), "Barracks": ("Baracke", "Barracks"),
       "Guardhouse": ("Wachstube", "Guardhouse"), "Watchtower": ("Wachturm", "Watchtower"),
       "Fortress": ("Festung", "Fortress"), "LookoutTower": ("Spähturm", "Lookout tower"),
       "Catapult": ("Katapult", "Catapult"), "GraniteMine": ("Granitbergwerk", "Granite mine"),
       "CoalMine": ("Kohlebergwerk", "Coal mine"), "IronMine": ("Eisenbergwerk", "Iron mine"),
       "GoldMine": ("Goldbergwerk", "Gold mine"), "Woodcutter": ("Holzfäller", "Woodcutter"),
       "Fishery": ("Fischerei", "Fishery"), "Quarry": ("Steinbruch", "Quarry"), "Forester": ("Förster", "Forester"),
       "Slaughterhouse": ("Metzgerei", "Slaughterhouse"), "Hunter": ("Jäger", "Hunter"),
       "Brewery": ("Brauerei", "Brewery"), "Armory": ("Zeughaus", "Armory"), "Metalworks": ("Schlosserei", "Metalworks"),
       "Ironsmelter": ("Eisenschmelze", "Iron smelter"), "Charburner": ("Köhlerei", "Charburner"),
       "PigFarm": ("Schweinezucht", "Pig farm"), "Storehouse": ("Lagerhaus", "Storehouse"), "Mill": ("Mühle", "Mill"),
       "Bakery": ("Bäckerei", "Bakery"), "Sawmill": ("Sägewerk", "Sawmill"), "Mint": ("Münzprägerei", "Mint"),
       "Well": ("Brunnen", "Well"), "Shipyard": ("Werft", "Shipyard"), "Farm": ("Bauernhof", "Farm"),
       "DonkeyBreeder": ("Eselzucht", "Donkey breeder"), "HarborBuilding": ("Hafen", "Harbor building"),
       "Vineyard": ("Weinberg", "Vineyard"), "Winery": ("Winzerei", "Winery"), "Temple": ("Tempel", "Temple"),
       "Skinner": ("Abdeckerei", "Skinner"), "Tannery": ("Gerberei", "Tannery"),
       "LeatherWorks": ("Lederwerkstatt", "Leather works")}
ZUSATZ = {"winter": ("Winter", "winter"), "rohbau": ("im Bau", "under construction")}


def benennen(gruppe: str, name: str, sprache: str = "de") -> dict[str, str]:
    """{volk, titel} for the page; without a usable `gruppe` the title is the file name."""
    i = 0 if sprache == "de" else 1
    teile = gruppe.split("/")
    if len(teile) != 5 or teile[1] not in VOLK or teile[3] not in TYP:
        return {"volk": "", "titel": name}
    zusatz = ", ".join(ZUSATZ[x][i] for x in (teile[2], teile[4]) if x in ZUSATZ)
    return {"volk": VOLK[teile[1]][i], "titel": TYP[teile[3]][i] + (f" ({zusatz})" if zusatz else "")}
