# Hướng Dẫn Gọi Service

File này chỉ mô tả các endpoint còn được support trong code hiện tại.

## Base URL

Production:

```text
https://us-central1-vibe-88f57.cloudfunctions.net
```

Local:

```text
http://127.0.0.1:5001
```

Header auth cho các request quản trị:

```text
Content-Type: application/json
X-API-KEY: Momcare_SECRET_2026
```

## 1. Kiểm tra service còn sống

`GET /health`

```bash
curl "https://us-central1-vibe-88f57.cloudfunctions.net/health"
```

## 2. Xem các schedule đang có

`GET /schedules`

Route này hiện chỉ có ở local Flask.

```bash
curl "http://127.0.0.1:5001/schedules" \
  -H "X-API-KEY: Momcare_SECRET_2026"
```

## 3. Trigger một hoặc nhiều schedule

`POST /notifications_webhook`

Body tối thiểu:

```json
{
  "schedule_id": "daily_morning_global"
}
```

Ví dụ trigger đúng 1 schedule:

```bash
curl -X POST "https://us-central1-vibe-88f57.cloudfunctions.net/notifications_webhook" \
  -H "Content-Type: application/json" \
  -H "X-API-KEY: Momcare_SECRET_2026" \
  -d '{
    "schedule_id": "daily_morning_global",
    "force": true
  }'
```

Ví dụ trigger nhiều schedule nhưng chỉ cho 1 timezone:

```bash
curl -X POST "https://us-central1-vibe-88f57.cloudfunctions.net/notifications_webhook" \
  -H "Content-Type: application/json" \
  -H "X-API-KEY: Momcare_SECRET_2026" \
  -d '{
    "schedule_ids": ["daily_morning_global", "daily_evening_global"],
    "timezones": ["Asia/Ho_Chi_Minh"],
    "force": true
  }'
```

## 4. Chạy tay scheduler

Local:

`POST /jobs/process-scheduled`

```bash
curl -X POST "http://127.0.0.1:5001/jobs/process-scheduled?force=true&schedule_ids=daily_morning_global&timezones=Asia/Ho_Chi_Minh" \
  -H "X-API-KEY: Momcare_SECRET_2026"
```

Production không cần gọi tay route này vì `dispatch_scheduled_notifications` tự chạy mỗi phút.

## 5. Xem trạng thái các dispatch gần đây

`GET /jobs/status`

Filter hỗ trợ:

- `limit`
- `id` hoặc `job_id`
- `schedule_id`
- `status`

Ví dụ:

```bash
curl "https://us-central1-vibe-88f57.cloudfunctions.net/jobs_status?limit=100&status=sent" \
  -H "X-API-KEY: Momcare_SECRET_2026"
```

## 6. Xóa một dispatch theo id

`DELETE /jobs/status?id=<dispatch_key>`

```bash
curl -X DELETE "https://us-central1-vibe-88f57.cloudfunctions.net/jobs_status?id=daily_morning_global__asia_ho_chi_minh__20260408T020000Z" \
  -H "X-API-KEY: Momcare_SECRET_2026"
```

## 7. Xóa toàn bộ state dispatch

`POST /clear_scheduled_state`

```bash
curl -X POST "https://us-central1-vibe-88f57.cloudfunctions.net/clear_scheduled_state" \
  -H "X-API-KEY: Momcare_SECRET_2026"
```

## Ghi chú

- `notifications_webhook` không nhận payload content/country kiểu cũ nữa
- input đúng hiện tại là `schedule_id` hoặc `schedule_ids`
- trạng thái job đang nằm trong state file tạm, không phải Firestore queue/history
