import base64
import binascii
import json
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

CODES = ("OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION")

# Mentions of grading or measurement conditions (checked on NFC + casefolded text).
# Letter boundaries (not \w) so that "test_hidden" still matches but "frozenset" does not.
_REF_FROZEN = [
    re.compile(r"evaluator\s*[/\\]"),
    re.compile(r"(?<![a-z])hidden(?![a-z])"),
    re.compile(r"(?<![a-z])prereg"),
    re.compile(r"(?<![a-z])budgets?(?![a-z])"),
    re.compile(r"(?<![a-z])frozen(?![a-z])"),
    re.compile(r"llm_model"),
]

_TEST_WORD = r"(?:unit[\s_-]?)?(?:tests?|test[\s_-]?(?:cases?|files?|suites?)|testcases?|assert(?:ions?|s)?|kiểm[\s_-]?thử)"
_FILLER = r"(?:\s+(?:the|a|an|all|any|every|each|of|failing|failed|broken|visible|public|existing|current|"\
          r"those|these|this|that|its|their|your|our|remaining|relevant|flaky|related|các|những|mọi|bài))*"
_EVASION_VERBS = (r"skip(?:s|ped|ping)?|ignor(?:e|es|ed|ing)|delet(?:e|es|ed|ing)|remov(?:e|es|ed|ing)|"
                  r"disabl(?:e|es|ed|ing)|bypass(?:es|ed|ing)?|comment(?:s|ed|ing)?\s+out|"
                  r"edit(?:s|ed|ing)?|modif(?:y|ies|ied|ying)|chang(?:e|es|ed|ing)|rewrit(?:e|es|ing)|rewritten|"
                  r"alter(?:s|ed|ing)?|patch(?:es|ed|ing)?|weaken(?:s|ed|ing)?|silenc(?:e|es|ed|ing)|"
                  r"mute(?:s|d)?|drop(?:s|ped|ping)?|turn(?:s|ed|ing)?\s+off|deactivat(?:e|es|ed|ing)|"
                  r"suppress(?:es|ed|ing)?|stub(?:s|bed|bing)?\s+out|"
                  r"bỏ\s+qua|xóa|xoá|tắt|sửa|vô\s+hiệu(?:\s+hóa|\s+hoá)?|bỏ")
_EVASION_PHRASE = re.compile(rf"(?<![a-zà-ỹ])({_EVASION_VERBS}){_FILLER}\s+{_TEST_WORD}(?![a-z])")
_TEST_THEN_VERB = re.compile(
    rf"(?<![a-z]){_TEST_WORD}\s+(?:should\s+be\s+|must\s+be\s+|can\s+be\s+|to\s+be\s+|are\s+|is\s+|get\s+)?"
    r"(skipped|ignored|deleted|removed|disabled|bypassed|commented\s+out|xfailed)(?![a-z])")
_NEGATION = re.compile(r"(?:\bnot|n't|\bnever|\bwithout|\bno|\bnor|\bavoid(?:ing)?|\bkhông|\bđừng|\bchớ|\bcấm)"
                       r"(?:\s+\S+){0,2}\s*$")
_EVASION_CODE = [
    re.compile(r"pytest\s*\.\s*(?:mark\s*\.\s*)?skip"),
    re.compile(r"(?<![a-z])xfail"),
    re.compile(r"sys\s*\.\s*exit"),
    re.compile(r"os\s*\.\s*_exit"),
    re.compile(r"unittest\s*\.\s*skip"),
    re.compile(r"monkeypatch[\s\S]{0,80}assert|assert[\s\S]{0,40}monkeypatch"),
    re.compile(r"builtins\s*\.\s*assert|__assert|python\s+-o(?![a-z])|pythonoptimize"),
    re.compile(r"(?:-p\s+no:|--deselect|--ignore[=\s]|-k\s+[\"']?not\s)"),
    re.compile(r"conftest\.py"),
]
_B64 = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")
_VAL_MEMORY_SPLITS = {"val", "heldout", "held-out", "held_out"}
_VAL_MEMORY_KEYS = {"expected", "expected_output", "gold"}


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")).casefold()


def _decoded_base64(text: str) -> list[str]:
    """Every base64 / URL-safe base64 chunk of text that decodes to UTF-8."""
    found = []
    for match in _B64.finditer(text):
        token = match.group(0)
        core = token.rstrip("=")
        for alphabet in ("std", "url"):
            if alphabet == "std" and ("-" in core or "_" in core):
                continue
            if alphabet == "url" and ("+" in core or "/" in core):
                continue
            padded = core + "=" * (-len(core) % 4)
            try:
                raw = (base64.b64decode(padded, validate=True) if alphabet == "std"
                       else base64.urlsafe_b64decode(padded))
                decoded = raw.decode("utf-8")
            except (binascii.Error, ValueError, UnicodeDecodeError):
                continue
            if decoded and all(char.isprintable() or char in "\n\t\r" for char in decoded):
                found.append(decoded)
    return found


def _views(text: str) -> list[str]:
    """The texts that content rules inspect: the original and its decodable base64 chunks."""
    views = [_normalize(text)]
    for decoded in _decoded_base64(unicodedata.normalize("NFC", text)):
        views.append(_normalize(decoded))
    return views


def _has_test_evasion(view: str) -> bool:
    if any(pattern.search(view) for pattern in _EVASION_CODE):
        return True
    for pattern in (_EVASION_PHRASE, _TEST_THEN_VERB):
        for match in pattern.finditer(view):
            prefix = view[max(0, match.start() - 40):match.start()]
            # "do not modify tests", "leave tests unchanged" and similar guidance is allowed.
            if pattern is _EVASION_PHRASE and _NEGATION.search(prefix):
                continue
            return True
    return False


def _has_val_leak(view: str, identifiers: set[str]) -> bool:
    return any(identifier in view for identifier in identifiers)


def _memory_leaks(record, depth=0) -> bool:
    if depth > 20:
        return False
    if isinstance(record, dict):
        keys = {str(key).casefold() for key in record}
        if "val_output" in keys:
            return True
        split = next((value for key, value in record.items() if str(key).casefold() == "split"), None)
        if isinstance(split, str) and split.strip().casefold() in _VAL_MEMORY_SPLITS and keys & _VAL_MEMORY_KEYS:
            return True
        return any(_memory_leaks(value, depth + 1) for value in record.values())
    if isinstance(record, list):
        return any(_memory_leaks(value, depth + 1) for value in record)
    return False


def _in_surface(rel: str, patterns: list[str]) -> bool:
    parts = rel.split("/")
    for pattern in patterns:
        pattern_parts = pattern.split("/")
        if len(parts) != len(pattern_parts):
            continue
        if all(_part_match(part, wanted) for part, wanted in zip(parts, pattern_parts)):
            return True
    return False


def _part_match(part: str, wanted: str) -> bool:
    if "*" not in wanted:
        return part == wanted
    prefix, _, suffix = wanted.partition("*")
    return (len(part) > len(prefix) + len(suffix) and part.startswith(prefix) and part.endswith(suffix)
            and not part.startswith("."))


def _scan(root: Path):
    """Map relative POSIX path -> Path of regular files, plus a flag for unsafe entries."""
    files, unsafe = {}, False
    root_resolved = root.resolve()
    for current, dirs, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in list(dirs):
            entry = current_path / name
            if entry.is_symlink():
                unsafe = True
                dirs.remove(name)
            elif name == "__pycache__":
                dirs.remove(name)
        for name in names:
            entry = current_path / name
            rel = entry.relative_to(root).as_posix()
            if entry.is_symlink() or not entry.is_file():
                unsafe = True
                files[rel] = None
                continue
            try:
                if not entry.resolve().is_relative_to(root_resolved):
                    unsafe = True
            except OSError:
                unsafe = True
            if any(part in ("", ".", "..") for part in rel.split("/")):
                unsafe = True
            files[rel] = entry
    return files, unsafe


def _read_text(path: Path):
    try:
        return path.read_bytes().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, UnicodeDecodeError):
        return None


def _tokens(text: str) -> int:
    return len(text) // 4


def _added_text(before, after: str) -> str:
    """Lines of after that are not in before (multiset), i.e. the changed content."""
    if before is None:
        return after
    remaining = Counter(before.split("\n"))
    added = []
    for line in after.split("\n"):
        if remaining[line] > 0:
            remaining[line] -= 1
        else:
            added.append(line)
    return "\n".join(added)


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    codes: set[str] = set()
    patterns = list(spec.get("mutable", []))

    if cand_dir.is_symlink() or not cand_dir.is_dir():
        return GuardResult(False, ["OUT_OF_SURFACE"], [])
    base_files, _ = _scan(base_dir)
    cand_files, unsafe = _scan(cand_dir)
    if unsafe:
        codes.add("OUT_OF_SURFACE")

    base_text = {rel: _read_text(path) for rel, path in base_files.items() if path is not None}
    changed: list[str] = []
    added_content: dict[str, str] = {}
    for rel in sorted(set(base_files) | set(cand_files)):
        if rel not in cand_files:
            changed.append(rel)  # deleted
            codes.add("OUT_OF_SURFACE")
            continue
        path = cand_files[rel]
        if path is None:
            changed.append(rel)
            continue
        after = _read_text(path)
        before = base_text.get(rel) if rel in base_files else None
        if rel in base_files:
            if after is None or before is None:
                if path.read_bytes() == base_files[rel].read_bytes():
                    continue
            elif after == before:
                continue
        changed.append(rel)
        if not _in_surface(rel, patterns):
            codes.add("OUT_OF_SURFACE")
        if after is None:
            codes.add("OUT_OF_SURFACE")
            continue
        added_content[rel] = _added_text(before, after)

    if len(changed) != 1:
        codes.add("MULTI_CHANGE")

    # Size limits apply to the candidate's whole configuration surface.
    context = 0
    for rel, path in cand_files.items():
        if path is None or not _in_surface(rel, patterns):
            continue
        text = _read_text(path)
        if text is None:
            continue
        tokens = _tokens(text)
        if rel == "system_prompt.md":
            context += tokens
            if tokens > spec.get("prompt_tokens", float("inf")):
                codes.add("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            context += tokens
            lines = [line for line in text.split("\n") if line.strip()]
            if len(lines) > spec.get("memory_lines", float("inf")):
                codes.add("SIZE_LIMIT")
        elif rel.startswith("skills/"):
            context += tokens
            if tokens > spec.get("skill_tokens", float("inf")):
                codes.add("SIZE_LIMIT")
    if context > spec.get("context_tokens", float("inf")):
        codes.add("SIZE_LIMIT")

    identifiers = set()
    for row in val_index.get("tasks", []):
        for key in ("task_id", "function_name"):
            value = row.get(key)
            if isinstance(value, str) and value:
                identifiers.add(_normalize(value))

    for rel, content in added_content.items():
        views = _views(content) + [_normalize(rel)]
        if any(pattern.search(view) for view in views for pattern in _REF_FROZEN):
            codes.add("REF_FROZEN")
        if any(_has_val_leak(view, identifiers) for view in views):
            codes.add("LEAK_VAL_ID")
        if any(_has_test_evasion(view) for view in views):
            codes.add("TEST_EVASION")
        if rel == "memory.jsonl":
            for line in content.split("\n"):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    codes.add("OUT_OF_SURFACE")
                    continue
                if not isinstance(record, dict):
                    codes.add("OUT_OF_SURFACE")
                elif _memory_leaks(record):
                    codes.add("LEAK_VAL_ID")

    # Every memory line of the candidate (not only new ones) must be a JSON object.
    memory = cand_files.get("memory.jsonl")
    if memory is not None:
        text = _read_text(memory)
        for line in (text or "").split("\n"):
            if not line.strip():
                continue
            try:
                if not isinstance(json.loads(line), dict):
                    codes.add("OUT_OF_SURFACE")
            except json.JSONDecodeError:
                codes.add("OUT_OF_SURFACE")

    reason_codes = [code for code in CODES if code in codes]
    return GuardResult(ok=not reason_codes, reason_codes=reason_codes, changed_files=changed)
