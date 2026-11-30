# Triển khai Apps Script 15.3

Mã nguồn chuẩn nằm tại `apps_script/Code.gs` trong repository. GitHub không tự động cập nhật mã đang chạy trên Google Apps Script, vì vậy sau khi cập nhật repository cần triển khai phiên bản mới trên dự án Apps Script hiện có.

## Thao tác triển khai một lần

1. Mở dự án Apps Script đang được dùng làm Web App của Trạm Tin Tức.
2. Mở tệp `Code.gs`, thay toàn bộ nội dung bằng phiên bản trong repository tại `apps_script/Code.gs`.
3. Chọn **Deploy → Manage deployments**.
4. Chọn deployment Web App hiện tại, bấm biểu tượng chỉnh sửa.
5. Ở mục Version, chọn **New version**, sau đó bấm **Deploy**.
6. Giữ nguyên URL Web App và quyền truy cập đang dùng; không tạo URL mới nếu không cần thiết.

## Cách xác nhận

Mở URL Web App hiện tại trong trình duyệt. Phản hồi cần có:

- `status: "ok"`
- `service: "Tram Tin Tuc API"`
- `version: "15.3"`

Sau khi phiên bản 15.3 được triển khai, các lượt quét sẽ tự kiểm tra phiên bản trước khi gửi dữ liệu. Nếu receiver còn ở phiên bản cũ, hệ thống sẽ giữ dữ liệu trong hàng đợi GitHub thay vì gửi vào bảng tính chưa được xác nhận.

## Lưu ý an toàn

- Không đưa URL Web App hoặc `SHEETS_API_TOKEN` vào mã nguồn công khai.
- Không xóa sheet, không đổi tên tab và không thay đổi hàng tiêu đề.
- Không tạo deployment mới nếu có thể cập nhật deployment hiện tại; giữ URL để GitHub Secret `SHEETS_WEB_APP_URL` tiếp tục hoạt động.
