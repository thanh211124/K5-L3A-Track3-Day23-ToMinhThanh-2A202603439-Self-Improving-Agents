import json
import shutil
from dataclasses import asdict
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

SYSTEM_MESSAGE = (
    "You improve the configuration of a Python bugfix agent. You receive summaries of the agent's "
    "repeated failures on the dev split and its current configuration (system prompt, skills, memory). "
    "Propose exactly one small change that addresses one failure cluster without hurting other task "
    "families. Reply with exactly one JSON object and nothing else, with the keys change_type "
    "(edit_prompt, add_skill or add_memory), target_file, content, target_cluster, hypothesis, "
    "predicted_delta_pp and predicted_token_change_pct. For edit_prompt, content is the complete new "
    "system prompt. For add_skill, target_file is skills/<name>.md. For add_memory, content is 1 to 5 "
    "JSON object lines. Never refer to tests you cannot see, never ask to skip or edit tests."
)
EVENT_FIELDS = ("suite", "passed", "attempt", "failed_tags")


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _config(config_dir: Path) -> dict:
    config_dir = Path(config_dir)
    config = {}
    prompt = config_dir / "system_prompt.md"
    if prompt.is_file():
        config["system_prompt.md"] = _text(prompt)
    skills = config_dir / "skills"
    if skills.is_dir():
        for skill in sorted(skills.glob("*.md")):
            if skill.is_file() and not skill.is_symlink():
                config["skills/" + skill.name] = _text(skill)
    memory = config_dir / "memory.jsonl"
    if memory.is_file():
        config["memory.jsonl"] = _text(memory)
    return config


def _card(cluster: dict) -> dict:
    events = []
    for item in cluster.get("evidence") or []:
        event = item.get("event") if isinstance(item, dict) else None
        if isinstance(event, dict):
            events.append({key: event[key] for key in EVENT_FIELDS if key in event})
    return {"key": cluster.get("key"), "count": len(cluster.get("task_ids") or []), "events": events}


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if not isinstance(clusters, list):
        raise ValueError("clusters phải là danh sách")
    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Proposer chỉ nhận cụm từ dev")
        for item in cluster.get("evidence") or []:
            if isinstance(item, dict) and item.get("split", "dev") != "dev":
                raise ValueError("Evidence của cụm phải thuộc dev")
    if isinstance(max_cards, bool) or not isinstance(max_cards, int):
        raise ValueError("max_cards phải là số nguyên")
    count = max(0, min(3, max_cards))
    cards = [_card(cluster) for cluster in clusters[:count]]
    payload = {"split": "dev", "cards": cards, "config": _config(config_dir)}
    return [
        {"role": "system", "content": SYSTEM_MESSAGE},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    # Re-validate through the strict parser so a hand-built Proposal follows the same schema.
    proposal = parse_proposal(json.dumps(asdict(proposal)))
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại, không ghi đè")
    if not base_dir.is_dir():
        raise ValueError("Thiếu snapshot gốc")

    target = proposal.target_file
    source = base_dir / target
    content = proposal.content.replace("\r\n", "\n")
    if proposal.change_type == "edit_prompt":
        before = _text(source) if source.is_file() else ""
        after = content if content.endswith("\n") else content + "\n"
    elif proposal.change_type == "add_skill":
        if source.exists():
            raise ValueError("Skill đã tồn tại")
        before = ""
        after = content if content.endswith("\n") else content + "\n"
    elif proposal.change_type == "add_memory":
        before = _text(source) if source.is_file() else ""
        lines = [line.strip() for line in content.strip().split("\n") if line.strip()]
        if not lines:
            raise ValueError("Memory mới rỗng")
        records = [json.loads(line) for line in lines]
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
                                 for record in records)
    else:
        raise ValueError("change_type không hợp lệ")
    if not after.strip() or after == before:
        raise ValueError("Thay đổi rỗng")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir, symlinks=False, ignore=shutil.ignore_patterns("__pycache__"))
    try:
        destination = out_dir / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open(destination, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(after)
        write_candidate_record(out_dir, proposal, before, after)
    except BaseException:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    return out_dir
