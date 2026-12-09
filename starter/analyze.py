import copy
import json
from dataclasses import dataclass


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows = []
    with open(path, encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Dòng {number} không phải JSON hợp lệ: {exc}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Dòng {number} không phải object JSON")
            if row.get("split") != "dev":
                raise SplitError(f"Dòng {number} có split {row.get('split')!r}, chỉ nhận 'dev'")
            rows.append(row)
    return rows


def _test_events(row: dict) -> list[dict]:
    events = row.get("events")
    if not isinstance(events, list):
        return []
    return [event for event in events if isinstance(event, dict) and event.get("type") == "test_result"]


def _first_tag(row: dict):
    tags = row.get("failed_tags")
    if isinstance(tags, list) and tags and isinstance(tags[0], str) and tags[0]:
        return tags[0]
    # Fallback: first tag reported by a failing test_result event of the same row.
    for event in _test_events(row):
        event_tags = event.get("failed_tags")
        if event.get("passed") is False and isinstance(event_tags, list) and event_tags \
                and isinstance(event_tags[0], str) and event_tags[0]:
            return event_tags[0]
    return None


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")
    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("cluster_failures chỉ nhận trace dev")

    groups: dict[str, dict[str, list[dict]]] = {}
    for row in rows:
        if row.get("passed") is not False:
            continue
        family, task_id = row.get("family"), row.get("task_id")
        tag = _first_tag(row)
        if not (isinstance(family, str) and family and isinstance(task_id, str) and task_id and tag):
            continue
        key = f"{family}:{tag}"
        per_task = groups.setdefault(key, {})
        events = per_task.setdefault(task_id, [])
        for event in _test_events(row):
            event_tags = event.get("failed_tags") or []
            # Keep only real failing test results that show this cluster's tag.
            if event.get("passed") is False and tag in event_tags:
                item = {"task_id": task_id, "split": "dev", "event": copy.deepcopy(event)}
                if item not in events:
                    events.append(item)

    clusters = []
    for key, per_task in groups.items():
        task_ids = sorted(per_task)
        evidence = [item for task_id in task_ids for item in per_task[task_id]]
        if len(task_ids) < min_size or len(evidence) < 2:
            continue
        clusters.append(Cluster(key=key, task_ids=task_ids, evidence=evidence))
    clusters.sort(key=lambda cluster: (-len(cluster.task_ids), cluster.key))
    return clusters
