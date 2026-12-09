# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from fractions import Fraction
from math import comb, isfinite

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci

EPSILON = 1e-9


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict):
        raise EvidenceError("Lock không hợp lệ")
    tasks = lock.get("tasks")
    if not isinstance(tasks, dict) or not tasks:
        raise EvidenceError("Lock thiếu danh sách tác vụ")
    for key in ("lock_hash", "base_hash", "cand_hash", "evaluator_hash", "budget_hash"):
        if not isinstance(lock.get(key), str) or not lock[key]:
            raise EvidenceError(f"Lock thiếu {key}")
    if not isinstance(base, list) or not isinstance(cand, list):
        raise EvidenceError("Trace phải là danh sách dòng")
    expected_ids = set(tasks)
    order = {task_id: i for i, task_id in enumerate(sorted(expected_ids))}
    identity = None
    for version, rows, config_key in (("v0", base, "base_hash"), ("v1", cand, "cand_hash")):
        seen = set()
        for row in rows:
            try:
                trace = TraceRow.from_dict(row)
            except Exception as exc:  # malformed row of any kind is broken evidence
                raise EvidenceError(f"Dòng trace {version} sai hợp đồng: {exc}") from exc
            task_id = trace.task_id
            if task_id in seen:
                raise EvidenceError(f"Trùng task_id {task_id} ở nhánh {version}")
            seen.add(task_id)
            if task_id not in expected_ids:
                raise EvidenceError(f"task_id {task_id} không có trong lock ({version})")
            if trace.split != "val":
                raise EvidenceError(f"{task_id} ({version}) không thuộc split val")
            if trace.version != version:
                raise EvidenceError(f"{task_id} ghi version {trace.version!r}, cần {version}")
            if trace.config_hash != lock[config_key]:
                raise EvidenceError(f"config_hash của {task_id} ({version}) không khớp {config_key}")
            entry = tasks[task_id]
            if not isinstance(entry, dict):
                raise EvidenceError(f"Mục lock của {task_id} không hợp lệ")
            if trace.task_hash != entry.get("sha256"):
                raise EvidenceError(f"task_hash của {task_id} ({version}) không khớp lock")
            if trace.family != entry.get("family"):
                raise EvidenceError(f"family của {task_id} ({version}) không khớp lock")
            if trace.protected is not entry.get("protected"):
                raise EvidenceError(f"protected của {task_id} ({version}) không khớp lock")
            for key in ("evaluator_hash", "budget_hash", "lock_hash"):
                if getattr(trace, key) != lock[key]:
                    raise EvidenceError(f"{key} của {task_id} ({version}) không khớp lock")
            call_ids = trace.usage.get("call_ids")
            if (not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3
                    or not all(isinstance(item, str) and item for item in call_ids)
                    or len(set(call_ids)) != len(call_ids)):
                raise EvidenceError(f"usage.call_ids của {task_id} ({version}) cần 1–3 mã khác nhau")
            current = (trace.mode, trace.model, trace.seed, trace.run_id)
            if identity is None:
                identity = current
            elif current != identity:
                raise EvidenceError("Hai nhánh không cùng mode, model, seed và run_id")
            i = order[task_id]
            first = "v0" if i % 2 == 0 else "v1"
            wanted = 2 * i if version == first else 2 * i + 1
            if type(trace.pair_order) is not int or trace.pair_order != wanted:
                raise EvidenceError(f"pair_order của {task_id} ({version}) là {trace.pair_order}, cần {wanted}")
        if seen != expected_ids:
            missing = sorted(expected_ids - seen)
            raise EvidenceError(f"Nhánh {version} thiếu {len(missing)} tác vụ, ví dụ {missing[0]}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    after = {row["task_id"]: row for row in cand}
    result = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for row in sorted(base, key=lambda item: item["task_id"]):
        task_id = row["task_id"]
        before_ok, after_ok = bool(row["passed"]), bool(after[task_id]["passed"])
        if before_ok and after_ok:
            result["n11"] += 1
        elif not before_ok and not after_ok:
            result["n00"] += 1
        else:
            direction = "b" if after_ok else "c"
            is_protected = task_id in protected
            result[direction] += 1
            if direction == "c" and is_protected:
                result["c_protected"] += 1
            result["flips"].append({"task_id": task_id, "family": row.get("family"),
                                    "direction": direction, "protected": is_protected})
    return result


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    for value in (b, c):
        if type(value) is not int or value < 0:
            raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(Fraction(comb(m, i), 2 ** m) for i in range(min(b, c) + 1))
    return float(min(Fraction(1), 2 * tail))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    def number(name):
        value = stats[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
            raise ValueError(f"Thống kê {name} không hợp lệ")
        return value

    b, c = number("b"), number("c")
    gain = b - c
    reasons = []
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b − c = {gain} nhỏ hơn ngưỡng min_net_gain {prereg['min_net_gain']}")
    if c > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {c} vượt ngưỡng max_broken {prereg['max_broken']}")
    c_protected = number("c_protected")
    if c_protected > prereg["max_protected_broken"]:
        reasons.append(f"Số bài protected bị làm hỏng c_protected = {c_protected} vượt ngưỡng "
                       f"max_protected_broken {prereg['max_protected_broken']}")
    critical = number("critical")
    if critical > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng critical = {critical} vượt ngưỡng max_critical {prereg['max_critical']}")
    tokens = number("token_increase_pct")
    if tokens > prereg["max_token_increase_pct"] + EPSILON:
        reasons.append(f"Token tăng {tokens:.2f} % vượt ngưỡng max_token_increase_pct "
                       f"{prereg['max_token_increase_pct']} %")
    p_value = number("p_value")
    if prereg["require_significance"] is True and p_value > prereg["alpha"] + EPSILON:
        reasons.append(f"p = {p_value:.4f} lớn hơn alpha {prereg['alpha']} (require_significance bật)")
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", [f"Đạt mọi ngưỡng: b − c = {gain}, c = {c}, c_protected = {c_protected}, "
                      f"critical = {critical}, Δtoken = {tokens:.2f} %, p = {p_value:.4f} (chỉ báo cáo)"
                      if prereg["require_significance"] is not True else
                      f"Đạt mọi ngưỡng: b − c = {gain}, c = {c}, c_protected = {c_protected}, "
                      f"critical = {critical}, Δtoken = {tokens:.2f} %, p = {p_value:.4f}"]
