import re
from typing import Any


PAGE_MARKER_RE = re.compile(
    r"^---\s*СТРАНИЦА\s+(\d+)\s*---$",
    re.IGNORECASE,
)

BLOCK_MARKER_RE = re.compile(
    r"^---\s*БЛОК\s+(\d+)\s*:[^\n]*---$",
    re.IGNORECASE,
)

# Format used by many methodical guides:
# "Лабораторная работа № 1. Title"
LAB_HEADING_RE = re.compile(
    r"^\s*Лабораторная\s+работа\s*(?:№|N|#)?\s*(\d{1,2})\s*\.\s*(.*?)\s*$",
    re.IGNORECASE,
)

# Legacy format used in the algorithms/data-structures methodical guide:
# "2. Работа с массивами..." followed by "2.1. Цель работы".
SECTION_HEADING_RE = re.compile(
    r"^\s*(\d{1,2})\.\s+(.+?)\s*$"
)

LEGACY_GOAL_HEADING_RE = re.compile(
    r"^\s*(\d{1,2})\s*\.\s*1\s*\.?\s*Цель\s+работы\b",
    re.IGNORECASE,
)

# Explicit-lab documents often number the goal as "1. Цель работы",
# regardless of the lab number. Also accept "N.1. Цель работы".
GOAL_HEADING_RE = re.compile(
    r"^\s*(?:(\d{1,2})\s*\.\s*)?(?:(\d{1,2})\s*\.\s*)?"
    r"Цель\s+работы\b",
    re.IGNORECASE,
)

# Stop extracting the goal at the first next structural section.
GOAL_STOP_HEADING_RE = re.compile(
    r"^\s*\d{1,2}\s*\.\s*(?:\d{1,2}\s*\.\s*)?"
    r"(?:методические\s+указания|подготовка\s+к\s+работе|"
    r"порядок\s+выполнения\s+работы|задание\s+на\s+выполнение\s+работы|"
    r"требование\s+к\s+отчету|требования\s+к\s+отчету|"
    r"содержание\s+отчета|контрольные\s+вопросы|"
    r"рекомендуемая\s+литература|указания\s+по\s+выполнению\s+работы)\b",
    re.IGNORECASE,
)

APPENDIX_HEADING_RE = re.compile(
    r"^\s*Приложение\s*(?:№|N)?\s*\d*\b",
    re.IGNORECASE,
)

REFERENCES_HEADING_RE = re.compile(
    r"^\s*Рекомендуемая\s+литература\b",
    re.IGNORECASE,
)


def split_source_units(text: str) -> list[dict[str, Any]]:
    """Split extracted text into PDF pages or DOCX blocks."""

    units: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        page_match = PAGE_MARKER_RE.match(stripped)
        block_match = BLOCK_MARKER_RE.match(stripped)

        if page_match or block_match:
            if current is not None:
                units.append(current)

            if page_match:
                current = {
                    "location_type": "page",
                    "index": int(page_match.group(1)),
                    "lines": [],
                }
            else:
                current = {
                    "location_type": "block",
                    "index": int(block_match.group(1)),
                    "lines": [],
                }
            continue

        if current is None:
            current = {
                "location_type": "line",
                "index": 1,
                "lines": [],
            }

        current["lines"].append(raw_line)

    if current is not None:
        units.append(current)

    return units


def is_toc_unit(lines: list[str]) -> bool:
    """Identify a table-of-contents page/block."""

    body = "\n".join(lines)

    if re.search(r"\b(?:Содержание|Оглавление)\b", body, re.IGNORECASE):
        return True

    leader_count = len(re.findall(r"\.{3,}|…{2,}", body))
    return leader_count >= 3


def mark_toc_units(units: list[dict[str, Any]]) -> None:
    """Mark table-of-contents units so their entries are not treated as labs."""

    contents_positions = [
        index
        for index, unit in enumerate(units)
        if re.search(
            r"\b(?:Содержание|Оглавление)\b",
            "\n".join(unit["lines"]),
            re.IGNORECASE,
        )
    ]

    introduction_positions = [
        index
        for index, unit in enumerate(units)
        if re.search(
            r"^\s*Введение\s*$",
            "\n".join(unit["lines"]),
            re.IGNORECASE | re.MULTILINE,
        )
    ]

    if contents_positions and introduction_positions:
        start = contents_positions[0]
        end = next(
            (position for position in introduction_positions if position > start),
            None,
        )
        if end is not None:
            for index in range(start, end):
                units[index]["is_toc"] = True

    for unit in units:
        unit.setdefault("is_toc", is_toc_unit(unit["lines"]))


def normalize_wrapped_text(lines: list[str]) -> str:
    """Join wrapped lines and words split by a hyphen at line end."""

    parts: list[str] = []

    for line in lines:
        value = line.strip()
        if not value:
            continue

        if parts and parts[-1].endswith("-"):
            parts[-1] = parts[-1][:-1] + value
        else:
            parts.append(value)

    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def _build_records(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    for unit_index, unit in enumerate(units):
        for line in unit["lines"]:
            records.append({
                "text": line,
                "location_type": unit["location_type"],
                "source_index": unit["index"],
                "unit_index": unit_index,
                "is_toc": unit["is_toc"],
            })

    return records


def _find_explicit_candidates(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    for record_index, record in enumerate(records):
        if record["is_toc"]:
            continue

        match = LAB_HEADING_RE.match(record["text"])
        if not match:
            continue

        candidates.append({
            "record_index": record_index,
            "lab_number": int(match.group(1)),
            "title_first_line": match.group(2).strip(),
            "format": "explicit",
        })

    return candidates


def _find_legacy_candidates(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    raw_candidates: list[dict[str, Any]] = []

    for record_index, record in enumerate(records):
        if record["is_toc"]:
            continue

        match = SECTION_HEADING_RE.match(record["text"])
        if match:
            raw_candidates.append({
                "record_index": record_index,
                "lab_number": int(match.group(1)),
                "title_first_line": match.group(2).strip(),
                "format": "legacy",
            })

    # Keep only headings followed by a matching N.1 "Цель работы".
    candidates: list[dict[str, Any]] = []

    for index, candidate in enumerate(raw_candidates):
        next_index = (
            raw_candidates[index + 1]["record_index"]
            if index + 1 < len(raw_candidates)
            else len(records)
        )

        expected_number = candidate["lab_number"]
        has_goal = any(
            (match := LEGACY_GOAL_HEADING_RE.match(records[position]["text"]))
            and int(match.group(1)) == expected_number
            for position in range(candidate["record_index"] + 1, next_index)
        )

        if has_goal:
            candidates.append(candidate)

    return candidates


def _find_goal_record(
    records: list[dict[str, Any]],
    candidate: dict[str, Any],
    next_record_index: int,
) -> int | None:
    start = candidate["record_index"] + 1
    lab_number = candidate["lab_number"]

    for index in range(start, next_record_index):
        line = records[index]["text"]

        if candidate["format"] == "legacy":
            match = LEGACY_GOAL_HEADING_RE.match(line)
            if match and int(match.group(1)) == lab_number:
                return index
        elif GOAL_HEADING_RE.match(line):
            return index

    return None


def _extract_title(
    records: list[dict[str, Any]],
    candidate: dict[str, Any],
    goal_record_index: int,
) -> str:
    title_lines: list[str] = []
    first_line = candidate["title_first_line"]
    if first_line:
        title_lines.append(first_line)

    for index in range(candidate["record_index"] + 1, goal_record_index):
        line = records[index]["text"].strip()

        if not line:
            if title_lines:
                break
            continue

        # Page-number lines may appear when a title is wrapped over a page break.
        if re.fullmatch(r"\d{1,3}", line):
            continue

        if GOAL_HEADING_RE.match(line) or LEGACY_GOAL_HEADING_RE.match(line):
            break

        # Do not absorb a numbered section heading into a title.
        if GOAL_STOP_HEADING_RE.match(line):
            break

        title_lines.append(line)

    return normalize_wrapped_text(title_lines)


def _extract_goal(
    records: list[dict[str, Any]],
    goal_record_index: int,
    next_record_index: int,
) -> str:
    goal_lines: list[str] = []

    for index in range(goal_record_index + 1, next_record_index):
        line = records[index]["text"]
        if GOAL_STOP_HEADING_RE.match(line.strip()):
            break
        goal_lines.append(line)

    return normalize_wrapped_text(goal_lines)


def _find_final_end_index(
    records: list[dict[str, Any]],
    units: list[dict[str, Any]],
    location_type: str,
    current_start: int,
) -> int:
    # Prefer the page/block before an appendix. This keeps the final lab's
    # last task page even if the references are printed on that same page.
    appendix_indices = [
        record["source_index"]
        for record in records
        if (
            record["location_type"] == location_type
            and record["source_index"] >= current_start
            and APPENDIX_HEADING_RE.match(record["text"].strip())
        )
    ]
    if appendix_indices:
        return max(current_start, min(appendix_indices) - 1)

    reference_indices = [
        record["source_index"]
        for record in records
        if (
            record["location_type"] == location_type
            and record["source_index"] >= current_start
            and REFERENCES_HEADING_RE.match(record["text"].strip())
        )
    ]
    if reference_indices:
        # Include the references page, because the lab's final tasks may share it.
        return max(current_start, min(reference_indices))

    return max(
        (unit["index"] for unit in units if unit["location_type"] == location_type),
        default=current_start,
    )


def detect_lab_sections(
    extracted_text: str,
    material_id: str,
) -> dict[str, Any]:
    """Detect labs from either explicit lab headings or legacy numbered sections.

    Supported formats:
      1. "Лабораторная работа № 1. Title" + "1. Цель работы".
      2. "2. Title" + "2.1. Цель работы".

    This is only a preview: it does not save records to MongoDB.
    """

    units = split_source_units(extracted_text)
    mark_toc_units(units)
    records = _build_records(units)

    candidates = _find_explicit_candidates(records)
    if not candidates:
        candidates = _find_legacy_candidates(records)

    detected: list[dict[str, Any]] = []

    for candidate_index, candidate in enumerate(candidates):
        record_index = candidate["record_index"]
        next_record_index = (
            candidates[candidate_index + 1]["record_index"]
            if candidate_index + 1 < len(candidates)
            else len(records)
        )

        goal_record_index = _find_goal_record(
            records,
            candidate,
            next_record_index,
        )
        if goal_record_index is None:
            continue

        title = _extract_title(records, candidate, goal_record_index)
        goal = _extract_goal(records, goal_record_index, next_record_index)

        heading_record = records[record_index]
        goal_record = records[goal_record_index]
        location_type = heading_record["location_type"]
        source_start = heading_record["source_index"]

        detected.append({
            "lab_number": candidate["lab_number"],
            "title": title,
            "goal": goal,
            "topics": [],
            "tools": [],
            "review_status": "needs_review",
            "source_material": {
                "material_id": material_id,
                "location_type": location_type,
                "start": source_start,
            },
            "goal_source": {
                "material_id": material_id,
                "location_type": goal_record["location_type"],
                "index": goal_record["source_index"],
            },
        })

    # Calculate page/block ranges using the next detected lab heading.
    for index, lab in enumerate(detected):
        current_start = lab["source_material"]["start"]
        location_type = lab["source_material"]["location_type"]

        if index + 1 < len(detected):
            next_start = detected[index + 1]["source_material"]["start"]
            lab["source_material"]["end"] = max(current_start, next_start - 1)
        else:
            lab["source_material"]["end"] = _find_final_end_index(
                records=records,
                units=units,
                location_type=location_type,
                current_start=current_start,
            )

    return {
        "recognition_method": "rule_based_preview",
        "requires_manual_review": True,
        "detected_count": len(detected),
        "labs": detected,
        "message": (
            "Предварительное распознавание выполнено по заголовкам "
            "лабораторных работ и разделам целей. Проверьте найденные "
            "названия, цели и границы источников перед подтверждением."
        ),
    }

