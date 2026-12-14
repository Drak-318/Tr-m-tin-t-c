# Browser Worker B (thử nghiệm)
 
## Luồng dữ liệu
GitHub quản lý `apps_script/worker_sources.json` (29 nguồn tại thời điểm viết) và giao các nguồn lỗi đủ điều kiện qua bảng Điều phối nguồn lỗi. GitHub gửi danh sách giao việc đã lọc qua API xác thực; Apps Script chỉ lưu bản sao để chuyển cho Chrome. Cần ít nhất một lượt GitHub sau khi triển khai cổng nhận. Tiện ích nhận danh sách nguồn qua cổng nhận; không giữ token GitHub. Mỗi lần chỉ mở một tab riêng, đọc liên kết công khai, đóng tab. Quét một nguồn rồi gửi lô ở chu kỳ sau; không phải cam kết quét mọi nguồn trong 5 phút.

Kho quét Chrome B là tab đệm riêng trong cùng Google Sheets; Nhật ký Chrome B ghi từng lượt. GitHub đọc tối đa 30 đầu mối B trong tổng số 100 đầu mối mỗi lượt exchange, dùng quy tắc xác minh hiện có. Không ghi vào Văn Bản Mới từ Chrome. Không xác nhận ngày chỉ từ tiêu đề. Chặn CAPTCHA/đăng nhập/giới hạn truy cập; không tự vượt rào. Một tab riêng vẫn dùng ngữ cảnh trình duyệt hiện tại: nên dùng hồ sơ Chrome chỉ dành cho nguồn công khai, không đăng nhập website nguồn.

## Kích hoạt sau khi kiểm thử
1. Cập nhật `apps_script/Code.gs` cho Web App nhận dữ liệu hiện tại và triển khai phiên bản mới (giữ nguyên URL deployment nếu có thể). Không thay WorkerA.gs.
2. Trong Script Properties tạo BROWSER_B_TOKEN bằng chuỗi ngẫu nhiên riêng ít nhất 32 ký tự. Không dùng SHEETS_API_TOKEN, không commit token hay URL triển khai.
3. Tải repo, giải nén, mở chrome://extensions, bật Developer mode, Load unpacked và chọn thư mục browser_worker.
4. Bấm biểu tượng tiện ích, nhập URL Web App hiện tại và mã riêng, bật quét tự động. Dữ liệu được lưu cục bộ, không đồng bộ tài khoản Chrome. Tắt tiện ích để dừng.
5. Kiểm tra tab Nhật ký Chrome B và Kho quét Chrome B; đợi lượt GitHub tiếp theo, đối chiếu hồ sơ cụ thể. Chưa có nhật ký thực tế không được kết luận hoạt động thành công.

## Giới hạn v0.1
Một máy, một tiện ích, chưa cấp lease riêng cho nhiều máy. Nguồn giao bổ sung không làm đổi trạng thái nhiệm vụ của A. Không nhận diện đầy đủ mọi cấu trúc website, không tải PDF trong browser, không xử lý toàn bộ lịch sử. Chỉ thử nguồn HTTPS thuộc phạm vi cho phép. Lô đợi xác nhận giữ tại máy và không bị xóa khi lỗi mạng. Nếu nguồn bị xóa khỏi cấu hình khi đang chờ, cần quản trị viên xử lý lô, không tự bỏ. Chưa có bảng điều hành tổng hợp và chưa có kiểm thử live deployment.

## v0.1.1
Nhận diện số hiệu QH, Bộ luật và tiêu đề luật chưa có số hiệu trên danh mục công khai; lọc liên kết menu TVPL. Hộp đăng nhập ẩn không làm mất toàn bộ danh mục; nếu cửa sổ đăng nhập hoặc CAPTCHA hiển thị thì dừng. Cập nhật thư mục tiện ích và bấm Tải lại, giữ cấu hình cũ. Không sử dụng tài khoản, cookie hoặc phiên đăng nhập để vượt giới hạn truy cập.

## v0.1.4
Khởi động ngay khi tải lại hoặc mở Chrome; lưu thông tin lần thử, kết nối, gửi thành công và số nguồn được giao. Lô quét sâu gặp cổng nhận chưa hỗ trợ được tạm giữ, không chặn các lượt quét thường; chỉ phục hồi khi cổng nhận báo hỗ trợ. Không thay đổi giới hạn truy cập, nguồn HOLD hay quy tắc xác minh. Tải lại cùng thư mục tiện ích để giữ cấu hình và lô đang chờ.


## Thông báo trên máy này

Cập nhật Web App hiện hữu bằng mã trong `apps_script/Code.gs` v15.17 và tạo phiên bản triển khai mới trong cùng deployment. Sau đó mở biểu tượng Worker B trong Chrome và bật **Báo khi có văn bản mới trên Google Sheets**.

Worker B kiểm tra mỗi 5 phút khi Chrome mở. Lần đầu ghi mốc để tránh báo dồn văn bản cũ. Bấm thông báo để mở tab **Văn Bản Mới**. Công tắc lưu trên từng máy và có thể bật độc lập với quét tự động.
