"""Is this already agreed? A new request, wherever it was written, against the scope of the engagement it belongs to."""
from __future__ import annotations

import re

from . import engagements, scope
from .errors import err

GREETING = re.compile(r"^(hola|buen[oa]s|hi|hello|dear|estimad[oa]s?|gracias|thanks|un saludo|saludos|regards|best|atentamente|enviado desde|sent from)\b", re.I)
ASKING = re.compile(r"\b(necesit\w+|quer(?:emos|ría|ríamos|íamos)|podrí?a[ins]?\w*|puedes|podéis|añad\w+|inclu\w+|cambi\w+|falta\w*|también|además|hace falta|haría falta|agrega\w*|quita\w*|need\w*|want\w*|could you|"
                    r"can you|please|add\w*|include\w*|change\w*|also|remove\w*)\b", re.I)


def requests_in(text: str) -> list[str]:
    """The sentences of a message that ask for something; a plain list is taken line by line."""
    rows = [line.strip() for line in text.replace("\r", "").split("\n") if line.strip() and not line.lstrip().startswith(">")]
    listed = [re.sub(r"^(?:[-*•+]|\d+[.)])\s+(?:\[[ x]\]\s*)?", "", row) for row in rows if re.match(r"^(?:[-*•+]|\d+[.)])\s+", row)]
    if listed:
        return listed[:40]
    sentences = [part.strip() for row in rows for part in re.split(r"(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡])", row)]
    sentences = [part for part in sentences if len(part.split()) > 2 and not GREETING.match(part)]
    asking = [part for part in sentences if ASKING.search(part)]
    return (asking or sentences)[:40]


def _belongs(text: str, title: str) -> dict | None:
    """The open engagement a message is about: its client or its name in the text, then the words of its scope."""
    words, best = set(scope.tokens(f"{title} {text}")), None
    for row in engagements.list_engagements():
        if row["status"] == "closed":
            continue
        found = engagements.get(row["id"])
        named = set(scope.tokens(row["name"])) | set(scope.tokens(row["client_name"]))
        body = {word for item in found["items"]["scope"] for word in scope.tokens(item["title"])} | {word for item in found["deliverables"] for word in scope.tokens(item["name"])}
        points = 3 * len(words & named) / max(1, len(named)) + len(words & body) / max(1, min(len(words), len(body) or 1))
        if body and (best is None or points > best[0]):
            best = (points, found)
    return best[1] if best and best[0] >= .25 else None


def scope_check(text: str, engagement_id: str | None = None, title: str = "", about: str | None = None, compare=None) -> dict:
    found = engagements.get(engagement_id) if engagement_id else _belongs(text, title)
    if not found:
        return _result(None, [], "unknown", "No se sabe de qué encargo es: ningún encargo abierto habla de esto.", "No open engagement is about this.")
    asked = requests_in(text)
    if not asked:
        raise err("e.nothing_asked")
    report = compare({"engagement_id": found["id"], "request": asked, "request_mode": "delta"})
    outside = [item for item in report["items"] if item["class"] in ("added", "ambiguous")]
    inside = [item for item in report["items"] if item["class"] in ("already_included", "unchanged")]
    hours = report["totals"]["hours"]
    unknown = report["totals"]["unestimated_items"]
    name = found["name"]
    rows = [{"text": item["text"], "class": item["class"], "hours": (item.get("effort") or {}).get("hours"), "matches": (item.get("match") or {}).get("text")} for item in report["items"]]
    if not outside:
        return _result(found, rows, "yes", f"Todo entra en lo acordado en «{name}».", f"All of it is within what was agreed in “{name}”.")
    many = len(outside)
    span = f"{hours['min']:g}" if hours["min"] == hours["max"] else f"{hours['min']:g} a {hours['max']:g}"
    cost = f", {span} h" if hours["max"] else ""
    es = f"{'Una cosa queda' if many == 1 else f'{many} cosas quedan'} fuera de lo acordado en «{name}»{cost}{f' y {unknown} sin estimar' if unknown and hours['max'] else ''}."
    en = f"{'One thing is' if many == 1 else f'{many} things are'} outside what was agreed in “{name}”{cost.replace(' a ', ' to ')}{f', and {unknown} not estimated' if unknown and hours['max'] else ''}."
    return _result(found, rows, "partly" if inside else "no", es, en, [{"label": {"es": "Fuera", "en": "Outside"}, "value": item["text"][:90]} for item in outside[:3]])


def _result(found, rows, verdict, es, en, facts=()):
    return {"engagement_id": found and found["id"], "engagement": found and found["name"], "items": rows, "answer": {"verdict": verdict, "text": {"es": es, "en": en}, "facts": list(facts)}}
