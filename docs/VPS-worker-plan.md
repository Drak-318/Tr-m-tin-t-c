# VPS bổ sung — triển khai theo từng bước
- Không cần thuê ngay. Chạy kiểm tra đọc-only trên GitHub trước để xác định tỷ lệ nguồn có ứng viên văn bản, nguồn lỗi thật, nguồn chỉ có menu và thời gian phản hồi.
- Nếu cần máy ảo, thử một máy Linux 2 vCPU / 4 GB RAM cho Python và một vài phiên Chromium có giới hạn; điều chỉnh theo phép đo thực tế. Không chạy thêm bản quét ghi Sheets độc lập vì có thể tranh chấp bộ nhớ và tạo trùng.
- Cài Python 3.11, clone repo, tạo môi trường ảo, cài requirements. Lệnh kiểm tra không cần bất kỳ secret nào:
  `python -m scripts.fleet_probe --inventory-only`
  `python -m scripts.fleet_probe --offset 0 --limit 30 --budget 180 --output fleet_probe.json`
- So sánh báo cáo cùng URL giữa GitHub và VPS, theo số ứng viên có số hiệu, lỗi, và độ trễ; không coi HTTP 200 hoặc mục thô là văn bản mới.
- Không dùng máy ảo để vượt CAPTCHA, HTTP 403, hay giới hạn truy cập. Các URL bị hạn chế ghi nhận và tìm nguồn công khai độc lập.
- Giai đoạn sau mới kết nối worker bổ sung qua hàng đợi có xác nhận, GitHub xác minh ngày, chống trùng và ghi Sheets duy nhất. Không chạy hai bộ ghi đồng thời; không đưa token hoặc endpoint vào repo.
