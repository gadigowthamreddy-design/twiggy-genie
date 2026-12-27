import json
from pathlib import Path

DATA_DIR = Path("data")

for filename in ["restaurants.json", "dishes.json", "intents.json"]:
    path = DATA_DIR / filename

    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)

    print("\nFILE:", filename)

    if isinstance(data, list):
        print("Total records:", len(data))
        print("First record:")
        print(json.dumps(data[0], indent=2))

    else:
        print(json.dumps(data, indent=2)[:2000])