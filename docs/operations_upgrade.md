# Điều phối, trạng thái và phát hành có kiểm soát

## Điều phối
AI chỉ làm việc theo yêu cầu. GitHub Actions và Apps Script tiếp tục quét/giám sát độc lập. Xem AGENTS.md để phân vai. Từ Actions > Tram Tin Tuc - Source Diagnostics, chọn nguồn, xem log và artifact. Các workflow cũ vẫn được giữ đến khi chẩn đoán chung được kiểm chứng live; không bật thêm cron.

## Tách dữ liệu: giai đoạn 1
Dùng `python -m scripts.state_inventory` trên checkout đầy đủ để kiểm tra 13 JSON trạng thái bộ quét + scheduler_health. Danh sách nguồn tĩnh và legal_baseline_registry/new_sources vẫn thuộc mã/config chính. Các writer: hai job auto_scan, priority_backup, recovery_scan_once, drain_delivery, source_audit; watchdog đọc lịch sử và ghi scheduler health. Không chạy hai nhánh dữ liệu song song; export/PDF queue là snapshot, union có thể hồi sinh hồ sơ đã giao.
Giai đoạn 2: chuẩn hóa writer/reader và lock; đợi tất cả job cũ hoàn tất; seed nhánh dữ liệu từ snapshot main mới nhất; so SHA256; hydrate file từ nhánh data, ghi duy nhất về nhánh data bằng worktree; kiểm tra kết quả và readback, sau đó mới ngừng ghi state main. Nếu lỗi, dừng writer, phục hồi snapshot mới nhất, không dùng snapshot cũ chưa đối chiếu queue. Hiện chưa đổi storage.

## Apps Script: preflight trước khi tự động triển khai
1. Chủ tài khoản bật Apps Script API tại https://script.google.com/home/usersettings; sử dụng clasp được pin phiên bản đã kiểm thử, OAuth đăng nhập tại máy chủ tài khoản.
2. Clone dự án thực tế vào thư mục tạm **ngoài repo**, không lưu .clasprc.json hoặc .clasp.json lên GitHub. Giữ đầy đủ manifest, tên file thực tế (receiver có thể là Mã.gs) và mọi file bổ sung. Ghi nhận phiên bản/deployment hiện tại để rollback.
3. Chạy `python -m scripts.apps_script_preflight /path/to/clone` từ repo. Preflight chỉ đọc; không tải hoặc đẩy code. Xem file nào thay đổi. Không tự thêm WorkerA.gs vào receiver, không xóa HealthMonitor.
4. Chỉ sau kiểm thử receiver, monitor và phê duyệt release mới cập nhật đúng file đã so sánh trong clone, push HEAD và tạo version; update deployment ID hiện tại để giữ URL. Lưu ý trigger chạy HEAD, rollback deployment không tự rollback trigger; phục hồi HEAD riêng nếu cần.
5. Kiểm tra read-only delivery_receiver_health và Google Sheets thực tế. Nếu lỗi, quay về phiên bản và HEAD trước đó.
Chưa bật CI deploy: thiếu bản clone/manifest live và OAuth được cấp quyền. Không dùng push --force từ thư mục apps_script hiện có.
