import re

from .project import normalize

POOL = 48
EXACT = "exact"
JACCARD = "jaccard"
BM25 = "bm25"
HYBRID = "hybrid"
METHODS = (EXACT, JACCARD, BM25, HYBRID)

SCHEDULE_WORDS = {
    "elc": "electric", "elctrc": "electric", "op": "operating",
    "oper": "operating", "mnt": "maintenance", "expn": "expenses",
    "expns": "expenses", "rev": "revenues", "srvce": "service",
    "incm": "income", "stmnt": "statement", "dep": "depreciation",
    "depr": "depreciation", "prvsn": "provision",
}


def query_features(literal):
    account = re.match(r"^\s*\(([0-9]{3}(?:\.[0-9]+)?)\)(?=\s|$)", literal)
    text = normalize(literal[account.end():] if account else literal)
    return text, account[1] if account else None


def grams(text):
    return {text[index:index + 3] for index in range(len(text) - 2)}


def jaccard(left, right):
    return len(left & right) / max(1, len(left | right))


def baseline(db, text, method, group=None, limit=10):
    if method == BM25:
        return bm25(db, text, group, limit)
    if method == EXACT:
        return exact(db, text, group, limit)
    if method != JACCARD:
        raise ValueError("unknown baseline")
    terms = set(re.findall(r"[a-z]+", text.lower()))
    scored = [
        (row["id"], jaccard(terms, set(re.findall(r"[a-z]+", row["name"].lower()))))
        for row in db.execute(
            """SELECT id, name FROM concept
               WHERE (? IS NULL OR EXISTS (
                   SELECT 1 FROM concept_occurrence WHERE concept_id = concept.id AND native_group = ?))""",
            (group, group),
        )
    ]
    return sorted(scored, key=lambda item: (-item[1], item[0]))[:limit]


def exact(db, text, group, limit):
    return [(row[0], 1.0) for row in db.execute(
        """SELECT id FROM concept WHERE normalized = ? AND
           (? IS NULL OR EXISTS (
               SELECT 1 FROM concept_occurrence WHERE concept_id = concept.id AND native_group = ?))
           ORDER BY id LIMIT ?""",
        (text, group, group, limit),
    )]


def bm25(db, text, group, limit):
    tokens = tuple(dict.fromkeys(normalize(text).split()))
    if not tokens:
        return []
    expression = " OR ".join(f'"{term}"' for term in tokens)
    return [(row[0], -row[1]) for row in db.execute(
        """SELECT rowid, bm25(concept_fts) AS score FROM concept_fts WHERE concept_fts MATCH ?
           AND (? IS NULL OR EXISTS (
               SELECT 1 FROM concept_occurrence WHERE concept_id = concept_fts.rowid AND native_group = ?))
           ORDER BY score, rowid LIMIT ?""",
        (expression, group, group, limit),
    )]


def trigram_candidates(db, text, group):
    trigrams = sorted(grams(text))
    if not trigrams:
        return []
    marks = ",".join("?" for _ in trigrams)
    return [row[0] for row in db.execute(
        f"""SELECT concept_id, COUNT(*) AS overlap FROM concept_trigram WHERE gram IN ({marks})
            AND (? IS NULL OR EXISTS (
                SELECT 1 FROM concept_occurrence AS occurrence
                WHERE occurrence.concept_id = concept_trigram.concept_id AND native_group = ?))
            GROUP BY concept_id HAVING overlap >= ? ORDER BY overlap DESC, concept_id LIMIT ?""",
        (*trigrams, group, group, min(2, len(trigrams)), POOL),
    )]


def schedule_features(schedule, native_group, native_page):
    if not schedule:
        return 0.0
    page = schedule_page(schedule)
    if page and native_page == page:
        return 1.0
    legacy = {SCHEDULE_WORDS.get(token, token) for token in normalize(schedule).split()
              if token.isalpha()}
    native = {token for token in normalize(native_group).split()
              if token.isalpha() and token not in {"duration", "instant"}}
    return jaccard(legacy, native) if len(legacy & native) >= 2 else 0.0


def hybrid(db, text, account, schedule, group, *, use_trigrams=True):
    lexical = dict(bm25(db, text, group, POOL))
    best_bm25 = max(lexical.values(), default=1.0)
    trigram_ids = trigram_candidates(db, text, group) if use_trigrams else []
    candidate_ids = sorted(set(lexical) | set(trigram_ids)
                           | {key for key, _ in exact(db, text, group, POOL)})
    if not candidate_ids:
        return []
    marks = ",".join("?" for _ in candidate_ids)
    rows = db.execute(
        f"""SELECT c.id, c.name, c.normalized, o.id AS occurrence_id, o.account, o.native_group,
            (SELECT substr(l.schedule, 1, instr(l.schedule, ' - ') - 1)
             FROM concept_location l WHERE l.occurrence_id = o.id AND l.form = 'Form 1'
             AND l.schedule LIKE '% - %' AND substr(l.schedule, 1, instr(l.schedule, ' - ') - 1) = ?
             LIMIT 1) AS native_page
            FROM concept c JOIN concept_occurrence o ON o.concept_id = c.id
            WHERE c.id IN ({marks}) AND (? IS NULL OR o.native_group = ?) ORDER BY c.id, o.id""",
        (schedule_page(schedule), *candidate_ids, group, group),
    )
    candidates = {}
    query_terms, query_grams = set(text.split()), grams(text) if use_trigrams else set()
    for row in rows:
        key = row["id"]
        account_match = bool(account and row["account"] == account)
        schedule_match = schedule_features(schedule, row["native_group"], row["native_page"])
        metadata = (account_match, schedule_match, -row["occurrence_id"])
        if key not in candidates:
            lexical_features = {
                "exact": row["normalized"] == text,
                "bm25": lexical.get(key, 0.0) / best_bm25 if best_bm25 else 0.0,
                "token_jaccard": jaccard(query_terms, set(row["normalized"].split())),
                "trigram_jaccard": jaccard(query_grams, grams(row["normalized"])) if use_trigrams else 0.0,
            }
            candidates[key] = {"candidate_id": key, "name": row["name"], "features": lexical_features,
                               "account_match": False, "has_account": False, "metadata": None}
        candidate = candidates[key]
        candidate["account_match"] |= account_match
        candidate["has_account"] |= bool(row["account"])
        if candidate["metadata"] is None or metadata > candidate["metadata"]:
            candidate["metadata"] = metadata
            candidate["occurrence_id"] = row["occurrence_id"]
            candidate["native_page"] = row["native_page"]
    for candidate in candidates.values():
        features = candidate["features"]
        features["account"] = float(candidate.pop("account_match"))
        features["schedule"] = candidate.pop("metadata")[1]
        features["lexical"] = 1.0 if features["exact"] else (
            0.40 * features["bm25"] + 0.40 * features["token_jaccard"] + 0.20 * features["trigram_jaccard"]
        )
        if not use_trigrams and not features["exact"]:
            features["lexical"] /= 0.8
        candidate["score"] = round(0.80 * features["lexical"] + 0.12 * features["account"]
                                   + 0.08 * features["schedule"], 8)
    return sorted(candidates.values(), key=lambda item: (-item["score"], item["candidate_id"]))


def schedule_page(schedule):
    match = re.match(r"^f1_([0-9]{3}[a-z]?)(?:_|$)", schedule or "")
    return match[1] if match else None
