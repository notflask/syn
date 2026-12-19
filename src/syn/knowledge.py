"""Deterministic entity tags and explainable conflict hints."""
import json
import re
from collections import defaultdict
from decimal import Decimal

TAG = re.compile(r"(?i)\b(Person|Kontakt|Projekt|Project|Personen)\s*[:=]\s*([^,;\n.!?]{1,80})")
NAME = re.compile(r"\b(?:mit|von|für|an|bei|Kontakt|Person)\s+([A-ZÄÖÜ][a-zäöüß-]+ [A-ZÄÖÜ][a-zäöüß-]+)\b")
PROJECT = re.compile(r"\b(?:Projekt|Project)\s+([A-ZÄÖÜ][\w-]{1,40})\b")


def entities(text):
    tags=set()
    for tag,name in TAG.findall(text):
        tags.add(("project" if tag.lower() in ("projekt","project") else "person",name.strip().casefold()))
    for kind,pattern in (("person",NAME),("project",PROJECT)):
        tags.update((kind,name.casefold()) for name in pattern.findall(text))
    return json.dumps(sorted(tags)[:40])


def facts(text):
    for line in re.split(r"[\n;]+|(?<=[.!?])\s+",text.casefold()):
        match=re.fullmatch(r"\s*([\w .-]{2,80}?)\s*(?::|=|\s+(?:ist|beträgt|kostet|liegt bei|sind|war)\s+)\s*(.{1,120})",line)
        if not match:
            continue
        key=re.sub(r"^(der|die|das|ein|eine) ",""," ".join(match[1].split()))
        if key in ("person","personen","kontakt","projekt","project"):
            continue
        value=match[2].strip().rstrip(".")
        amount=re.fullmatch(r"(\d{1,15}(?:[.,]\d{1,6})?)\s*(gb|mb|gib|mib|€|euro|eur|stunden|minuten)",value)
        if amount:
            units={"gb":("mb",1000),"gib":("mib",1024),"stunden":("minuten",60),"€":("eur",1),"euro":("eur",1)}
            unit,factor=units.get(amount[2],(amount[2],1))
            value=(unit,Decimal(amount[1].replace(",","."))*factor)
        elif value in {"ja","aktiv","aktiviert","erlaubt","eingeschaltet"}:
            value=True
        elif value in {"nein","inaktiv","deaktiviert","nicht aktiv","verboten","ausgeschaltet"}:
            value=False
        yield key,value


def conflicts(items):
    grouped=defaultdict(list)
    result=[]
    for item in items:
        projects={name for kind,name in item["entities"] if kind=="project"}
        for field,value in facts(item["summary"]):
            for other,previous,scope in grouped[field]:
                if other==item["id"] or previous==value or (projects and scope and projects.isdisjoint(scope)):
                    continue
                result.append(dict(field=field,first=other,second=item["id"]))
                if len(result)>=50:
                    return result
            grouped[field].append((item["id"],value,projects))
    return result
