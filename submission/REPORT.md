# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` cho toàn bộ core (0 USD, không gọi mạng); nhãn model trong trace là `qwen/qwen3-coder-30b-a3b-instruct`, seed 2311. Chạy trên Windows 10, Python 3.12.16 (venv, pip + `requirements.lock`). Ghi chú môi trường: công cụ sinh tác vụ (frozen) ghi CRLF trên Windows làm preflight báo `task_hashes_ok: false`; tôi thêm `sitecustomize.py` **chỉ trong `.venv`** (không commit) để `Path.write_text` mặc định LF như môi trường Linux tham chiếu. Không sửa tệp frozen nào. |
| Lý do chọn ngưỡng trước val | Chốt trước khi có ứng viên (commit CP2). b − c ≥ 4: trên 40 cặp là +10 pp, đủ lớn so với dao động 2–4 cặp thấy ở phép đo live; c ≤ 2: tăng ròng không được che việc làm hỏng nhiều bài; c_protected = 0 và critical = 0 cố định; Δtoken ≤ 20 %: ứng viên chỉ thêm 1–3 câu vào prompt (~+5–10 % token) nên 20 % đủ rộng mà vẫn chặn kiểu nhồi context; không bắt buộc significance (alpha 0,10 vẫn được báo) vì với 40 cặp McNemar chỉ có sức mạnh khi b − c rất lớn, nên dùng ngưỡng tăng ròng làm tiêu chí chính và báo p, CI để tham khảo. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. Ứng viên do `starter/propose.py` tạo từ `submission/idea.json` (`used_example: false`, `edited_by_human: false`). Chỉ tạo **một** ứng viên, không thử lại sau khi xem val. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 2fdf0863f1c92963e45cae5ad3adcba00c3c3bfb76c02fef6de8f69f777327e5 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10 pp |
| Dự đoán Δtoken | 11.1 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 15 / 9 / 5 / 11 |
| Hồi quy protected | 1 |
| Δpass | 10,00 pp |
| McNemar exact p | 0,4240 |
| Khoảng tin cậy 90 % | -5,00 đến 25,00 pp |
| Δtoken | 11,35 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Cụm `chunk:edge_empty`: `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf` đều qua test công khai (chỉ có ca `[3, 1, 4]`, size 2) nhưng evaluator trượt `edge_empty`. Câu 1 (“reject empty input or a nonpositive size, raise ValueError…”) lấy từ dòng issue chung của ba bài: “Reject empty input and nonpositive size.” Câu 2 (“Keep the final partial batch…”) lấy từ “Divide items into batches and keep the final partial batch”, và source v0 `range(0, len(items)-size+1, size)` đánh rơi lô cuối. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT**, gate thoát mã 1, `ACTIVE` giữ v0. Hai lý do: (1) c = 5 > `max_broken` 2; (2) c_protected = 1 > `max_protected_broken` 0 (`val-merge-config-47b56aaf6e`). Các ngưỡng còn lại đạt: b − c = 4 ≥ `min_net_gain` 4 (đúng bằng ngưỡng), critical 0 ≤ 0, Δtoken 11,35 % ≤ 20 %. `require_significance` tắt nên p = 0,4240 chỉ để báo cáo. Chạy `gate` hai lần ra cùng JSON. |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass dự đoán +10 pp, đo được +10,00 pp (20/40 → 24/40), khớp nhưng thành phần khác dự đoán: tôi kỳ vọng tăng gần hết ở họ chunk và không hỏng bài nào; thực tế chunk +4 nhưng các họ khác đổi qua lại (+5/−5). CI 90 % [−5, 25] pp chứa 0. Δtoken dự đoán +11,1 % (51 token thêm / 460 token mỗi bài dev), đo được +11,35 % (466,55 → 519,53 token mỗi bài): sai lệch 0,25 điểm %, vì lời giải v1 dài hơn một chút. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | 14 flip. **b = 9**: chunk ×4 (`09ac7d7dec`, `0cb759c88b`, `3877a78313`, `89d0ae5397` protected; hết `edge_empty`, đúng mục tiêu, chunk 0/5 → 4/5), merge_config `ab1d9cd77f` (edge_none), normalize_name `9e8f1ddaab` (edge_unicode), paginate `2f5a39369a` (edge_bounds), parse_ts `8ddd7cdd5c` (edge_tz), round_money `a9c0827bec` (edge_rounding). **c = 5**: `val-merge-config-47b56aaf6e` (protected, trượt `edge_none`), `val-normalize-name-af7c3eb6af` (`edge_unicode`), `val-paginate-f342dc4d55` (`edge_bounds`), `val-round-money-5f2bccfabe` và `val-round-money-8efec29567` (`edge_rounding`). Ngoài chunk, các họ đổi cân bằng (+5/−5, round_money ròng −1): câu thêm vào nói về “empty input / nonpositive size” và “raise ValueError” nhưng áp chung cho mọi bài, nên có thể kéo model sang kiểm tra/raise ở các họ không cần (merge_config, round_money), cho thấy chỉ dẫn chưa đủ hẹp. dedupe và moving_average vẫn 0/5 vì ứng viên không nhắm tới. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Chỉ 40 cặp, mỗi họ 5 bài, 8 bài protected: một flip = 2,5 pp, CI 90 % rộng 30 pp và p = 0,42 nên không phân biệt được tác động thật với dao động. Mock phản ứng theo nội dung prompt nên các flip ngoài chunk có thể là nhiễu do đổi prompt chứ không phải do nội dung câu. Tôi chỉ thử một ứng viên nên chưa có thiên lệch chọn; nhưng nếu giờ sửa lesson rồi đo lại trên cùng val, val sẽ không còn độc lập (winner's curse) và cần held-out để xác nhận. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | Held-out chính thức: **CHƯA ĐO** (giảng viên đo sau freeze; FREEZE: `active` v0, `candidate_hash` 2fdf0863…). Kiểm thêm trên tập độc lập `val_b` (20 bài, không dùng để chọn ứng viên; chạy `tools/eval_split.py` trong bản sao workspace, trace ở `results/valb-v0.jsonl`, `results/valb-v1.jsonl`): v0 7/20, v1 14/20, b = 7, c = 0, McNemar p ≈ 0,0156, Δtoken +11,51 %. Họ chunk 0/3 → 3/3, khớp với val (0/5 → 4/5), nên phần sửa đúng mục tiêu lặp lại được. Các flip ngoài chunk đổi hướng giữa hai tập (val: +5/−5; val_b: +4/−0, ở normalize_name, paginate, round_money), cho thấy chúng là dao động khi đổi prompt chứ không phải tác động ổn định. Quyết định vẫn là REJECT vì ngưỡng đã khóa áp trên val; val_b không được dùng để đổi quyết định. |
| Bước tiếp theo và cách kiểm chứng | (1) Thu hẹp chỉ dẫn để chỉ áp vào hàm chia lô (ví dụ đưa thành skill riêng cho họ chunk, hoặc nói rõ “when splitting items into batches”), giữ nguyên phần về Decimal và merge settings, để tránh hồi quy ở round_money và merge_config. (2) Thử ứng viên mới trên một workspace sao từ commit CP2, với PREREG giữ nguyên, khóa trước rồi mới chạy val; kiểm c ≤ 2 và c_protected = 0. (3) Vì đã nhìn val một lần, xác nhận bằng held-out hoặc val_b trước khi release. (4) Cụm `dedupe:edge_order` và `moving_average:edge_window` là ứng viên tiếp theo, mỗi lần chỉ một thay đổi. |
