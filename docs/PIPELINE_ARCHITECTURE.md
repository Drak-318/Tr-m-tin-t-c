# Kiến trúc phân công chuyên trách – Trạm Tin Tức

## Nguyên tắc

Mỗi bộ phận có một nhiệm vụ chính, một đầu ra có cấu trúc và một giới hạn quyền hạn. Bộ điều phối chỉ chuyển giao dữ liệu, không tự ý thay thế quyết định chuyên môn của từng bộ phận.

## Sơ đồ trách nhiệm

| Bộ phận | Thành phần hiện có | Chịu trách nhiệm | Không được tự làm |
|---|---|---|---|
| 1. Đăng ký nguồn | `source_registry.py`, `source_discovery.py`, CSV | Danh sách URL, nhóm nguồn, trạng thái bật/tắt; chỉ kích hoạt trang danh mục đã kiểm định | Tự thu thập hoặc xóa URL nguồn |
| 2. Thu thập | `collectors.py` | HTTP, RSS và trích xuất mục thô | Kết luận ngày hợp lệ, ghi Sheets |
| 2a. Truy cập dự phòng | `fallback_policy.py`, `browser_collector.py` | Chọn Chromium khi lỗi có thể xử lý bằng trình duyệt; không vượt qua HTTP 403/429 | Coi lỗi mạng tổng thể là lỗi riêng của website |
| 3. Xác minh ngày | `date_verifier.py`, `collectors.py` (đọc trang chi tiết), hàng chờ review | Ngày ban hành, ngày đăng, bằng chứng, hồ sơ chưa rõ ngày | Dùng thời điểm quét thay ngày ban hành |
| 4. Phân loại | `classification.py` (nhãn), `normalizer.py` (chấm điểm tiếp nhận) | Gắn nhóm Văn bản Đảng, Dự thảo, Công văn, VBQPPL, địa phương hoặc khác | Không tự thay đổi ngày và định danh |
| 5. Định danh và chống trùng | `deduplication.py`, `persistent_memory.py` | URL chuẩn hóa, số hiệu + cơ quan + địa phương | Xóa hồ sơ còn mơ hồ |
| 6. Đồng bộ | `sheets.py`, Apps Script | Gửi theo lô, retry, xác nhận đã nhận | Sửa nội dung pháp lý |
| 7. Kiểm định chất lượng | `run_health.py`, stage ledger | Đối chiếu đầu vào/đầu ra, phát hiện khâu lỗi | Đánh dấu đủ dữ liệu khi chưa có bằng chứng |
| 8. Điều phối | `quet_vb.py`, GitHub Actions | Gọi đúng bộ phận, giới hạn thời gian và số luồng | Nuốt lỗi của bộ phận hoặc tự biến dữ liệu không rõ thành dữ liệu hợp lệ |

## Kiểm soát nguồn tự phát hiện

Nguồn do hệ thống tự tìm thấy được lưu riêng với danh sách URL người dùng quản lý. Bộ lọc mới nhận diện URL có đặc điểm là trang chi tiết văn bản và giữ chúng trong bộ nhớ ở trạng thái hiện có, nhưng không đưa chúng vào danh sách nguồn quét tự động. Trang danh mục, trang phân trang và trang lọc hợp lệ vẫn được giữ. Không xóa hoặc sửa URL trong `danh_sach_nguon.csv`.

## Quyền hạn từng bộ phận

Mỗi vai trò trong `scanner/pipeline_roles.py` khai báo rõ dữ liệu được đọc (`reads`), kết quả được ghi (`writes`) và hành vi bị cấm (`must_not`). Đây là ranh giới quyền hạn ở cấp logic của ứng dụng, được kiểm tra bằng unit test và rà soát khi bàn giao; không phải cơ chế phân quyền tài khoản hệ điều hành.

- Điều phối chỉ phân công và chuyển giao, không tự sửa quyết định chuyên môn.
- Bộ thu thập chỉ tạo dữ liệu thô; không được ghi trực tiếp Google Sheets.
- Xác minh ngày chỉ ghi quyết định ngày và hàng chờ cần xác minh.
- Phân loại chỉ ghi nhãn nhóm văn bản.
- Định danh chỉ tạo quyết định trùng/không trùng; hồ sơ mơ hồ phải giữ lại.
- Chỉ bộ phận đồng bộ được ghi dữ liệu sang Google Sheets.
- Thanh tra chỉ đọc kết quả các khâu và ghi cảnh báo/chẩn đoán.

## Quy tắc bàn giao

1. Bộ thu thập bàn giao mục thô kèm URL nguồn, thời điểm truy cập, phương thức truy cập và lỗi nếu có.
2. Bộ xác minh ngày bàn giao ngày cùng căn cứ: ngày ban hành, ngày đăng nguồn hoặc chưa rõ.
3. Bộ phân loại chỉ nhận hồ sơ có thông tin đủ để phân loại; trường hợp thiếu thông tin được gắn trạng thái cần xem xét.
4. Bộ chống trùng phải giữ hồ sơ nếu chưa đủ căn cứ kết luận trùng.
5. Bộ đồng bộ chỉ gửi hồ sơ đã qua các cổng chất lượng; mỗi lô phải có phản hồi xác nhận.
6. Bộ kiểm định đối chiếu số mục qua từng khâu và phân biệt: truy cập được, có mục, nhận diện được văn bản, đủ điều kiện 60 ngày, mới, trùng, chờ xác minh, đồng bộ thành công.

## Giám sát

`scanner.pipeline_roles.StageLedger` ghi nhận số liệu bàn giao của từng bộ phận vào `scan_history.json`. Đây là nhật ký kiểm toán của một lượt quét, không thay thế dữ liệu văn bản hay bộ nhớ chống trùng.

## Lộ trình tách module

- Đợt 1: xác lập ranh giới trách nhiệm, ghi nhật ký từng khâu và kiểm thử hợp đồng bàn giao.
- Đợt 2a: đã tách bộ phân tích ngày sang `date_verifier.py`; `normalizer.py` giữ import tương thích cho các module cũ.
- Đợt 2b: đã tách nhãn phân loại sang `classification.py`; `normalizer.py` giữ import tương thích cho các module cũ. Bộ chấm điểm/điều kiện tiếp nhận vẫn ở `normalizer.py`, sẽ được tách riêng sau khi kiểm thử.
- Đợt 3a: đã tách định danh văn bản theo số hiệu + cơ quan + địa phương sang `deduplication.py`; URL canonicalization giữ nguyên quy tắc bỏ tham số tracking.
- Đợt 3c: đã bổ sung chính sách truy cập dự phòng theo loại lỗi, không tự gọi Chromium khi lỗi kết nối mạng không có dấu hiệu trình duyệt có thể xử lý.
- Đợt 3d: đã bổ sung lọc trang chi tiết trong nguồn tự phát hiện; URL vẫn được lưu, không bị xóa.
- Đợt 3b: tách bộ nhớ chống trùng nhiều lượt chạy và bổ sung kiểm tra xung đột định danh địa phương.
- Đợt 4: tách kiểm tra độ đầy đủ theo từng nguồn và cảnh báo khi nguồn có văn bản mới nhưng bộ thu thập không lấy được.
- Đợt 5: tích hợp các phương thức HTTP, Chromium và Google Fetch dưới một bộ quản lý truy cập nguồn; không để từng module tự retry không kiểm soát.

Không thay đổi cấu trúc Google Sheets trong các đợt này nếu chưa có kiểm tra tương thích.

### Kiểm tra hàng đợi qua MCP

`scripts/mcp_server.py` cung cấp `delivery_health` chỉ đọc dữ liệu đã lưu, không gọi mạng hoặc ghi Sheets. Các tổng `pdf_completion_queue` và `review_queue` được giữ để tương thích, nhưng bao gồm hồ sơ lịch sử đã đóng. Dùng `pdf_backlog.numbered_active` cho số PDF có số hiệu còn chờ (pending, ready, manual_review), `ready_manual_conflicts` cho hồ sơ cần xử lý xung đột, và `unnumbered_by_status.pending` riêng cho hồ sơ chưa xác định số hiệu. `review_by_status` cho biết lý do từng nhóm hồ sơ; trạng thái không nhận diện được là unknown, không phải đã xử lý. Thiếu dữ liệu được báo unavailable, không suy thành 0. Số hồ sơ ready không xung đột chưa phải cam kết gửi thành công; trạng thái delivered và biên nhận đã lưu không thay thế đối chiếu Google Sheets thực tế.
