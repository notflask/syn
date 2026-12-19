"""Local topic routing and explicit MCP space creation."""
import json
import re
import unicodedata

from .core import SynError, bounded


def normalize(text):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold()))


TOPICS = {
    "trading": ("trading trade trades trader backtest backtesting backtests orderflow futures forex "
                "aktien börse börsenhandel depot gex flz openmarket ferrum scalping daytrading "
                "optionshandel candlestick stoploss chartanalyse tradingjournal"),
    "mathe": ("mathe mathematik mathematics algebra geometrie analysisaufgaben integral integrale "
              "differentialrechnung ableitung ableitungen gleichungen quadratisch vektoren "
              "stochastik hochschulmathematik trigonometrie bruchrechnung"),
    "studium": ("studium studieren studienkolleg studiengang hochschule universität uni klausur "
                "semester vorlesung prüfung fsp prüfungen studienplatz informatikstudium "
                "immatrikulation bachelor masterarbeit bafög wohnheim"),
    "ich": ("familie freundin beziehung partnerin gesundheit schlaf schlafroutine tagesablauf "
            "wohnort vorlieben antwortvorlieben haarpflege krafttraining hevy ernährung "
            "persönlichkeit steckbrief routinen hobbys schach"),
}
PHRASES = {
    "ich": ("über mich", "mein profil", "persönliche daten", "meine vorlieben"),
    "trading": ("volume profile", "order flow", "stop loss", "take profit", "gamma exposure"),
}


def choose_space(db, principal, title, body):
    choices = list(db.execute("""SELECT s.id,s.name FROM spaces s JOIN grants g ON s.id=g.space
        WHERE s.enabled=1 AND g.principal=? AND g.role IN ('writer','owner') ORDER BY s.id""",
        (principal,)))
    if not choices:
        raise SynError("Kein beschreibbarer Bereich")
    if len(choices) == 1:
        return choices[0][0]
    header = re.search(r"(?im)^\s*(?:projekt|thema|project)\s*:\s*([^\n]{1,140})", body[:1500])
    fields = [normalize(title), normalize(header[1]) if header else "", normalize(body[:6000])]
    scores = []
    for sid, name in choices:
        key = normalize(sid)
        if key == "project":
            continue
        names = {normalize(name), key} - {"", "ich", "über mich", "projekt"}
        terms = set(TOPICS.get(key, "").split())
        score = 0
        for field, weight in zip(fields, (6, 5, 1)):
            padded = f" {field} "
            named = any(f" {n} " in padded for n in names)
            phrase = any(f" {n} " in padded for n in PHRASES.get(key, ()))
            matches = len(terms.intersection(field.split()))
            score += weight * max(3 if named or phrase else 0, min(3, matches))
        if key == "mathe" and score and "studium" in fields[0].split():
            score += 1
        scores.append((score, sid))
    scores.sort(reverse=True)
    if scores and scores[0][0] >= 2 and (len(scores)==1 or scores[0][0] > scores[1][0]):
        return scores[0][1]
    if any(s[0] == "project" for s in choices):
        return "project"
    raise SynError("Zuordnung unklar. Bitte eine konkrete Bereichs-ID wählen.")


def create_for_client(store, principal, name):
    name = " ".join(unicodedata.normalize("NFKC", bounded(name, 80)).split())
    key = normalize(name)
    if not key or key in {"auto", "all", "alle"} or not re.fullmatch(
            r"[\w][\w .&+()/\-]{0,79}", name):
        raise SynError("Ungültiger oder reservierter Bereichsname")
    with store.connection(True) as db:
        if not db.execute("""SELECT 1 FROM grants g JOIN spaces s ON s.id=g.space
                WHERE g.principal=? AND g.role IN ('writer','owner') AND s.enabled=1""",(principal,)).fetchone():
            raise SynError("Schreibrecht erforderlich")
        for sid, label in db.execute("SELECT id,name FROM spaces"):
            if key in (normalize(sid), normalize(label)):
                store.authorize(db, principal, sid, "writer")
                return dict(id=sid, name=label, created=False)
        if db.execute("""SELECT count(*) FROM activity WHERE principal=? AND action='create_space'
                         AND at>=unixepoch()-86400""",(principal,)).fetchone()[0] >= 10:
            raise SynError("Tageslimit für neue Bereiche erreicht")
        row = db.execute("SELECT value FROM settings WHERE name='ai_space_members'").fetchone()
        cohort = set(json.loads(store.archive.cipher.decrypt(row[0]))) if row else set()
        members = {principal}
        if principal in cohort:
            active = db.execute("""SELECT c.principal FROM clients c WHERE
                (c.digest IS NOT NULL OR EXISTS (SELECT 1 FROM oauth_tokens t
                 WHERE t.principal=c.principal AND t.refresh_expires_at>unixepoch()))
                AND EXISTS (SELECT 1 FROM grants g JOIN spaces s ON s.id=g.space
                 WHERE g.principal=c.principal AND s.enabled=1 AND g.role IN ('writer','owner'))""")
            members.update(p for p, in active if p in cohort)
        sid = re.sub(r"[^\w.-]+", "-", name.replace("+", "plus")).strip("-")
        if len(sid) > 80 or db.execute("SELECT 1 FROM spaces WHERE id=?",(sid,)).fetchone():
            raise SynError("Bitte einen anderen Bereichsnamen wählen")
        db.execute("INSERT INTO spaces(id,name) VALUES(?,?)",(sid,name))
        db.executemany("INSERT INTO grants VALUES(?,?,'writer')", [(p,sid) for p in members])
        db.execute("INSERT INTO activity(at,principal,action) VALUES(unixepoch(),?,'create_space')",(principal,))
        return dict(id=sid, name=name, created=True, writers=len(members))
