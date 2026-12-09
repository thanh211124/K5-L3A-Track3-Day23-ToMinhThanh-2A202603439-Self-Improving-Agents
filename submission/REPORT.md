# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | _(điền)_ |
| Lý do chọn ngưỡng trước val | Chốt trước khi có ứng viên (commit CP2). b − c ≥ 4: trên 40 cặp là +10 pp, đủ lớn so với dao động 2–4 cặp thấy ở phép đo live; c ≤ 2: tăng ròng không được che việc làm hỏng nhiều bài; c_protected = 0 và critical = 0 cố định; Δtoken ≤ 20 %: ứng viên chỉ thêm 1–3 câu vào prompt (~+5–10 % token) nên 20 % đủ rộng mà vẫn chặn kiểu nhồi context; không bắt buộc significance (alpha 0,10 vẫn được báo) vì với 40 cặp McNemar chỉ có sức mạnh khi b − c rất lớn, nên dùng ngưỡng tăng ròng làm tiêu chí chính và báo p, CI để tham khảo. |
| Có dùng ứng viên mẫu hoặc sửa tay không | _(điền)_ |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Cấu hình khóa, ứng viên và cụm dev | _(điền)_ |
| Dự đoán, bảng ghép cặp và thống kê | _(điền)_ |
| Token, quyết định và rollback | _(điền)_ |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | _(điền)_ |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | _(điền)_ |
| Δpass và Δtoken: dự đoán so với đo thật | _(điền)_ |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | _(điền)_ |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | _(điền)_ |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | _(điền)_ |
| Bước tiếp theo và cách kiểm chứng | _(điền)_ |
