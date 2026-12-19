# Trạm Tin Tức — quy chế phát triển
- Một AI điều phối chịu trách nhiệm kết quả cuối cùng. Chỉ phân công agent theo yêu cầu nâng cấp lớn; không lên lịch AI chạy nền và không gọi API LLM từ workflow quét.
- Nhóm nguồn: scanner/, browser_worker/, source_config.json, danh_sach_nguon.csv; không tự ý xóa nguồn, nới tuổi 60 ngày hoặc loại bỏ bằng số hiệu đơn lẻ.
- Nhóm Sheets: apps_script/ và giao thức giao nhận; đọc dữ liệu thật, không tự đổi cột, giữ HealthMonitor và Worker A độc lập. Không xuất endpoint/token/OAuth vào code/log.
- Nhóm QA: kiểm tra ngày, định danh theo cơ quan/tỉnh, dữ liệu chưa xác minh, test hồi quy, xem log live và biên nhận Sheets. Không đánh đồng CI xanh với độ bao phủ.
- Nhánh riêng và PR, đối chiếu head mới nhất trước merge. Không sửa data/*.json bằng tay trong PR code; các hàng đợi là trạng thái sản xuất.
- Chỉ một nhóm ghi mỗi tệp; nếu thay đổi hợp đồng giữa nhóm, điều phối viên duyệt mapping trước. Không tự merge nếu CI chưa đạt.
- Chẩn đoán chọn nguồn qua Source Diagnostics; không chạy quét toàn bộ chỉ để kiểm tra một nguồn.
- Triển khai Apps Script phải có bản sao HEAD và phiên bản live, xác nhận nguyên vẹn file, triển khai đúng deployment hiện hữu và hậu kiểm. Chưa có OAuth/manifest live thì dừng ở preflight.
- Không di chuyển runtime state khỏi main cho đến khi tất cả writer và reader đã chuyển đồng bộ, xác minh checksum/hàng đợi và có phương án rollback.
