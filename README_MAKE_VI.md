# Hướng Dẫn Kết Nối Make.com

Make.com hiện chỉ cần gọi vào `notifications_webhook` để trigger các schedule đã có sẵn trong [schedules.json](/Users/namtran/Documents/WorkStation/backend/schedules.json).

## URL cần gọi

Production:

```text
https://us-central1-vibe-88f57.cloudfunctions.net/notifications_webhook
```

Local:

```text
http://127.0.0.1:5001/webhook/notifications
```

## Header bắt buộc

```text
Content-Type: application/json
X-API-KEY: Momcare_SECRET_2026
```

## Cấu hình module HTTP trên Make

1. Thêm module `HTTP`
2. Chọn `Make a request`
3. Cấu hình:

- Method: `POST`
- URL: endpoint ở trên
- Body type: `Raw`
- Content type: `application/json`

## Body mẫu

Trigger 1 schedule:

```json
{
  "schedule_id": "daily_morning_global",
  "force": true
}
```

Trigger nhiều schedule:

```json
{
  "schedule_ids": [
    "daily_morning_global",
    "daily_evening_global"
  ],
  "force": true
}
```

Chỉ trigger cho một số timezone:

```json
{
  "schedule_id": "daily_morning_global",
  "timezones": [
    "Asia/Ho_Chi_Minh",
    "America/New_York"
  ],
  "force": true
}
```

## Curl tương đương

```bash
curl -X POST "https://us-central1-vibe-88f57.cloudfunctions.net/notifications_webhook" \
  -H "Content-Type: application/json" \
  -H "X-API-KEY: Momcare_SECRET_2026" \
  -d '{
    "schedule_id": "daily_morning_global",
    "timezones": ["Asia/Ho_Chi_Minh"],
    "force": true
  }'
```

## Kết quả mong đợi

Backend sẽ:

- đọc schedule từ `schedules.json`
- resolve timezone canonical
- gửi FCM data-only vào topic `topic_<timezone_key>`
- lưu dispatch state gần nhất vào file state tạm

## Lưu ý

- Make không còn gửi payload kiểu `id`, `scheduled_time`, `content`
- nội dung thật nằm trong `schedules.json`
- nếu cần đổi title/des hoặc giờ gửi, sửa `schedules.json` thay vì gửi JSON content từ Make
