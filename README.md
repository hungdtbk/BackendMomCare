# Momcare Notification Backend

Backend này đang chạy theo mô hình đơn giản:

- lịch notification nằm trong [schedules.json](/Users/namtran/Documents/WorkStation/backend/schedules.json)
- scheduler cloud gọi backend mỗi phút
- backend kiểm tra timezone nào đã tới giờ local
- backend gửi FCM data-only vào topic `topic_<timezone_key>`
- app tự chọn `title/des` đúng theo ngôn ngữ hiện tại từ `localized_content`

## Luồng chính

1. Team khai báo lịch trong [schedules.json](/Users/namtran/Documents/WorkStation/backend/schedules.json)
2. `dispatch_scheduled_notifications` chạy mỗi phút
3. Backend fan-out theo timezone canonical IANA
4. Mỗi timezone đến giờ sẽ nhận 1 message vào topic tương ứng
5. Trạng thái gửi gần nhất được lưu best-effort trong file state tạm

Ví dụ:

- `09:00` ở `Asia/Ho_Chi_Minh` gửi vào `topic_asia_ho_chi_minh`
- `09:00` ở `America/New_York` gửi vào `topic_america_new_york`

## Những gì backend còn hỗ trợ

Production Firebase Functions:

- `GET /health`
- `POST /notifications_webhook`
- `GET /jobs_status`
- `DELETE /jobs_status?id=<dispatch_key>`
- `POST /clear_scheduled_state`
- scheduled function `dispatch_scheduled_notifications`

Local Flask:

- `GET /health`
- `GET /schedules`
- `POST /jobs/process-scheduled`
- `POST /webhook/notifications`
- `GET /jobs/status`
- `DELETE /jobs/status?id=<dispatch_key>`
- `POST /jobs/clear-scheduled`

## Những gì đã bỏ

- không còn catalog nội dung hardcode trong code
- không còn Firestore queue/history để lập lịch
- không còn webhook payload kiểu `id + scheduled_time + content.<country>`
- không còn topic theo `language + timezone`
- không còn alias `make_webhook` và `/webhook/make`

## File nên đọc

- schema lịch: [README_SCHEDULE_JSON_VI.md](/Users/namtran/Documents/WorkStation/backend/README_SCHEDULE_JSON_VI.md)
- cách viết schedule đúng chuẩn content đa ngôn ngữ: [README_SCHEDULE_AUTHORING_VI.md](/Users/namtran/Documents/WorkStation/backend/README_SCHEDULE_AUTHORING_VI.md)
- cách gọi service: [README_SERVICE_VI.md](/Users/namtran/Documents/WorkStation/backend/README_SERVICE_VI.md)
- cách cấu hình Make.com: [README_MAKE_VI.md](/Users/namtran/Documents/WorkStation/backend/README_MAKE_VI.md)
- cách setup cloud / deploy từ đầu: [README_CLOUD_SETUP_VI.md](/Users/namtran/Documents/WorkStation/backend/README_CLOUD_SETUP_VI.md)

## Ghi chú vận hành

- scheduler hiện chống gửi trùng theo kiểu best-effort bằng state file trong `/tmp`
- nếu instance cloud đổi hoặc retry chéo instance, không đảm bảo exactly-once tuyệt đối
- topic hiện chỉ theo timezone, không theo language
- backend tự fan-out sang các alias topic tương đương của cùng timezone để khớp `TimeZone.getDefault().id` từ Android
