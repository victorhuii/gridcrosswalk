import csv
import io
import json
import re
import unicodedata
from collections import Counter, defaultdict

from .sources import digest, json_bytes

ROW_FIELDS = ("sched_table_name", "report_year", "row_number", "row_literal")
LABEL_FIELDS = ("xbrl_factoid", "row_type", "dbfonly")
LOCATION_FIELDS = (
    "Form", "Schedule", "Column", "Row", "Period", "ValueType", "Dimension",
    "ColumnName", "RowStart", "RowEnd", "FixedMember", "DoNotConvert", "MemberValue", "Sign",
)


def normalize(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


def project_mapping(data, source_hash):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    fields = reader.fieldnames or []
    if len(set(fields)) != len(fields) or not set(ROW_FIELDS + LABEL_FIELDS).issubset(fields):
        raise ValueError("mapping CSV is missing required fields or has duplicate headers")
    by_coordinate = defaultdict(list)
    rejected = []
    count = 0
    for record, row in enumerate(reader, 2):
        count += 1
        if None in row or None in row.values():
            rejected.append((record, "wrong_column_count"))
            continue
        schedule, year, number, literal = (row[field] for field in ROW_FIELDS)
        if not re.fullmatch(r"[a-zA-Z0-9_]+", schedule.strip()) or not (
            re.fullmatch(r"[0-9]{4}", year) and 1900 <= int(year) <= 2100
            and re.fullmatch(r"[0-9]{1,6}", number)
        ):
            rejected.append((record, "invalid_coordinate"))
            continue
        normalized = normalize(literal)
        if not normalized:
            rejected.append((record, "empty_literal"))
            continue
        by_coordinate[(schedule.strip(), int(year), int(number))].append(
            (record, literal, normalized, tuple(row[field] for field in LABEL_FIELDS))
        )
    rows, labels = [], []
    for coordinate, occurrences in sorted(by_coordinate.items()):
        if len({entry[1] for entry in occurrences}) != 1:
            rejected.extend((entry[0], "conflicting_coordinate") for entry in occurrences)
            continue
        record, literal, normalized, _ = occurrences[0]
        row_id = digest(json_bytes(coordinate))
        rows.append((row_id, source_hash, record, *coordinate, literal, normalized))
        rejected.extend((entry[0], "duplicate_row") for entry in occurrences[1:])
        for locator, _, _, (target, row_type, dbf_only) in occurrences:
            labels.append({
                "row_id": row_id, "csv_record": locator, "target": target.strip(),
                "row_type": row_type, "dbf_only": dbf_only,
            })
    if not rows:
        raise ValueError("mapping CSV has no usable rows")
    return rows, labels, sorted(rejected), count


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON keys")
    return obj


def pointer_token(value):
    return value.replace("~", "~0").replace("/", "~1")


def project_taxonomy(data):
    groups = json.loads(data, object_pairs_hook=unique_object)
    if not isinstance(groups, dict) or not groups:
        raise ValueError("expected nonempty taxonomy groups")
    occurrences, locations, rejected = [], [], []
    for group, entries in sorted(groups.items()):
        if not group.strip() or not isinstance(entries, list):
            raise ValueError("invalid taxonomy group")
        for offset, entry in enumerate(entries):
            pointer = f"/{pointer_token(group)}/{offset}"
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not normalize(entry["name"]):
                rejected.append((pointer, "invalid_concept"))
                continue
            references = entry.get("references")
            if not isinstance(references, dict) or not {"account", "form_location"} <= references.keys():
                raise ValueError(f"missing required taxonomy references at {pointer}")
            account = references["account"]
            forms = references["form_location"]
            if (account is not None and not isinstance(account, str)) or not isinstance(forms, list):
                raise ValueError(f"unexpected taxonomy reference shape at {pointer}")
            occurrences.append((entry["name"], group, account, pointer))
            seen = set()
            for index, fields in enumerate(forms):
                position = f"{pointer}/references/form_location/{index}"
                if not isinstance(fields, dict):
                    rejected.append((position, "invalid_location"))
                    continue
                projected = {key: fields[key] for key in LOCATION_FIELDS if key in fields}
                if not projected or any(type(value) not in {str, int, bool, type(None)} for value in projected.values()):
                    rejected.append((position, "invalid_location"))
                    continue
                serialized = json_bytes(projected).decode().strip()
                if serialized in seen:
                    rejected.append((position, "duplicate_location"))
                    continue
                seen.add(serialized)
                locations.append((pointer, position, projected.get("Form"), projected.get("Schedule"), serialized))
    if not occurrences:
        raise ValueError("taxonomy has no usable names")
    return occurrences, locations, sorted(rejected)


def reason_counts(rejected):
    return dict(sorted(Counter(reason for _, reason in rejected).items()))
