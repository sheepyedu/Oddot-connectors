"""Verify the distribution bytes against the reviewed reader inputs. No secrets or network."""
import ast
import csv
import hashlib
import json
from pathlib import Path as P

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

base=P("catalog/0.11-7")
entries=json.loads((base/"index.json").read_text())
v2=json.loads((base/"index-v2.json").read_text())["connectors"]
official={row["id"]:row["sha256"] for row in entries}
assert len(entries)==len(official)==84
assert official=={row["id"]:row["sha256"] for row in v2 if row.get("format")=="oddot.connector.v1"}
for key, pin in official.items():
    raw=(base/"packages"/(key+".json")).read_bytes()
    assert digest(raw)==pin and json.loads(raw)["id"]=="hub-"+key
    assert f'"{key}": "{pin}"' in P("macOS/Oddot/SourceDigests.swift").read_text()
with open("SOURCES.csv") as file:
    rows=list(csv.DictReader(file))
    ids={row["id"] for row in rows}
    assert len(ids)==len(rows)==113 and official.keys() <= ids
pins=next(ast.literal_eval(n.value) for n in ast.parse(P("connectors/oddot_connectors/media.py").read_text()).body
          if isinstance(n,ast.Assign) and any(getattr(t,"id","")=="PINS" for t in n.targets))
assert set(pins)=={"ocr","transcribe","document","frames"}
for key,pin in pins.items():
    assert digest((P("connectors/open-platform/media")/(key+".json")).read_bytes())==pin
print("PASS 113 source IDs, 84 matching V1/V2 definitions and 4 media profiles")
