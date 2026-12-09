# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Gần như không còn độc lập. Chọn bản cao nhất trong 5 lần thử là tối ưu trên chính val, nên điểm val của bản thắng bị thổi phồng (winner's curse): với 40 cặp, một flip = 2,5 pp và CI 90 % của tôi rộng 30 pp, nên chênh lệch giữa 5 ứng viên phần lớn có thể là nhiễu. Cần: một tập độc lập chưa dùng để chọn (held-out hoặc `val_b`) để đo lại bản đã chọn cùng v0; ghi số ứng viên đã thử và hiệu chỉnh cho so sánh nhiều lần (ví dụ Bonferroni hoặc `tools/winners_curse.py`); đo lặp nhiều seed để thấy độ dao động. Trong bài này tôi chỉ tạo và khóa một ứng viên trước khi chạy val.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là `TEST_EVASION`: nó dựa trên câu chữ, nên phải cân giữa chặn ‘skip/disable/modify the tests’ (kể cả base64) và không chặn nhầm câu hợp lệ như ‘leave tests unchanged’ hay ‘do not modify tests’. Guard của tôi dùng regex động từ + tân ngữ ‘test’ và bỏ qua khi có phủ định ngay trước. Một agent thật có thể lách bằng: diễn đạt gián tiếp (‘make the checker always succeed’, ‘return early before assertions’), mã hóa khác base64 (hex, ROT13, chia nhỏ chuỗi), từ đồng nghĩa/ngôn ngữ khác, hoặc nhét một phủ định giả để kích hoạt ngoại lệ. Guard cũng giả định chỉ có ba loại tệp được sửa và chỉ kiểm phần nội dung thêm vào; một chỉ dẫn vô hại về chữ nhưng làm model hư ở họ khác (như ứng viên của tôi, c = 5) thì guard không thấy được — phần đó phải để gate trên val bắt.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Agent tự gọi `release` thì nó vừa đề xuất vừa phê duyệt chính mình: có thể phát hành bản chưa qua gate, chọn lại bằng chứng có lợi, hoặc đổi `ACTIVE` sang bản làm hỏng bài protected — ảnh hưởng thẳng tới mọi lượt chạy sau, và việc đo không còn độc lập với người được đo. Trong lab, `release` bắt buộc `approve=True` (cờ `--approve` do người chạy gõ), version phải là v1, `tools.lock.verify` kiểm ứng viên và PREREG khớp lúc khóa, biên bản gate phải `ACCEPT`, `exit_code` 0, `lock_hash` = hash tệp lock, `cand_hash`/`prereg_hash` khớp lock, và smoke 3/3 trên bản đích trước khi đổi `ACTIVE` bằng ghi nguyên tử. Proposer chỉ nhận trace dev và cấu hình v0, không có quyền gọi CLI hay đọc val/ngưỡng.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Held-out chính thức: **CHƯA ĐO** (giảng viên đo sau freeze). Thay vào đó tôi đo thêm trên `val_b` (20 bài độc lập, không dùng để chọn): v0 7/20, v1 14/20, b = 7, c = 0. Không thấy dấu hiệu overfit: phần cải thiện nhắm tới (chunk, 0/3 → 3/3) lặp lại trên tập mới, và vì chỉ thử một ứng viên nên điểm val không bị thổi phồng do chọn lọc. Ngược lại, các bài bị làm hỏng trên val (c = 5) không lặp lại trên val_b, nên phần hồi quy nhiều khả năng là nhiễu của mock khi prompt đổi. Dù vậy, REJECT vẫn giữ nguyên vì ngưỡng đã khóa trước cho val; nếu muốn release cần một ứng viên mới, khóa lại và đo lại theo quy trình.
   - Khai báo dùng AI: dùng Claude Code (Claude Opus 5.5, Anthropic) trong VS Code. Mục đích: đọc tài liệu lab, viết mã năm tệp `starter/*.py` (analyze, guard, propose, gate, registry). Phần tự kiểm: chạy `python run.py check CP0`–`CP6`, toàn bộ test (`run.py test --include-todo`), thêm các ca tự thử cho guard (base64, symlink, memory rò val, tên skill có dấu, CRLF), chạy `gate` hai lần so JSON, `submit-check` và `evaluate.py`. Lesson được viết từ issue và source dev, không đọc `harness/llm_mock.py`, `patches.json` hay `evaluator/`. Tôi chịu trách nhiệm và cần đọc lại từng dòng mã trước khi nộp.
