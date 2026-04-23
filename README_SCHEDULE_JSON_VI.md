# JSON Schedule Backend

Backend da duoc doi sang mo hinh don gian:

- khong dung Firestore queue/history de lap lich
- dung file [schedules.json](/Users/namtran/Documents/WorkStation/backend/schedules.json) lam nguon du lieu lap lich
- Firebase Scheduler goi backend moi phut
- backend doc `schedules.json`, tim item den gio, roi ban FCM theo `topic_<timezone>`
- Android chi subscribe theo timezone
- payload FCM mang toan bo noi dung da ngon ngu, app tu chon dung ngon ngu dang su dung
- neu mot schedule khong khai bao `timezone`, backend tu dong fan-out den toan bo timezone IANA canonical

## 1. Topic moi

Topic khong con tach theo ngon ngu nua.

Cong thuc moi:

`topic_<timezone_key>`

Vi du:

- `topic_asia_ho_chi_minh`
- `topic_america_new_york`

## 2. Schema schedules.json

Vi du:

```json
{
  "default_language": "en",
  "schedules": [
    {
      "id": "daily_morning_global",
      "enabled": true,
      "when": {
        "type": "daily",
        "time": "09:00, 12:00, 18:00"
      },
      "title": {
        "en": "Good morning from Momcare",
        "vi": "Chao buoi sang tu Momcare"
      },
      "des": {
        "en": "Open the app for your morning reflection.",
        "vi": "Mo app de xem goi y buoi sang cua ban."
      }
    }
  ]
}
```

## 3. Y nghia tung field

- `default_language`: ngon ngu fallback phong thu, nhung schedule hop le van phai co du 13 ngon ngu bat buoc
- `schedules`: danh sach notification can lap lich
- `id`: ma duy nhat cua notification
- `enabled`: bat/tat item
- `timezone`: optional. Neu co, chi ap dung cho 1 timezone. Neu bo trong, schedule se ap dung cho toan bo timezone canonical
- `when.type`: `daily` hoac `once`
- `when.time`: gio local khi dung `daily`. Co the la 1 gio duy nhat `09:00`, chuoi nhieu gio cach nhau boi dau phay nhu `09:00, 12:00`, hoac array `["09:00", "12:00"]`
- `when.datetime`: ngay gio local khi dung `once`
- `title`: string hoac object `language -> title/title[]`
- `des`: string hoac object `language -> description/description[]`
- `data`: custom key/value gui them qua FCM data payload

## 3.1. Quy uoc content da ngon ngu bat buoc

Team dang ap dung quy uoc viet schedule nhu sau:

- moi schedule moi phai co du `title` va `des` cho tat ca cac language codes bat buoc
- danh sach bat buoc la: `en`, `vi`, `fil`, `it`, `pt`, `ko`, `ar`, `ja`, `tr`, `in`, `zh`, `hi`, `es`
- khong duoc chi viet `en` roi de backend fallback
- moi language co the truyen 1 cau hoac toi da 10 cau trong `title` va `des`
- backend luu state theo `schedule_id + timezone_key` de biet variant nao da gui, moi lan gui thanh cong se chon variant chua gui tiep theo; gui het 10 variant thi quay lai variant 1

Huong dan viet day du va mau copy-paste nam o:

- [README_SCHEDULE_AUTHORING_VI.md](/Users/namtran/Documents/WorkStation/backend/README_SCHEDULE_AUTHORING_VI.md)

## 4. Payload FCM moi

Backend gui data-only FCM, khong dong goi `notification.title/body` co dinh.

Payload se co cac field chinh:

- `id`
- `schedule_id`
- `timezone`
- `timezone_key`
- `default_language`
- `scheduled_time_local`
- `scheduled_time_utc`
- `title`
- `des`
- `localized_content`

`localized_content` la JSON string co dang:

```json
{
  "en": {
    "title": "Good morning from Momcare",
    "des": "Open the app for your morning reflection."
  },
  "vi": {
    "title": "Chao buoi sang tu Momcare",
    "des": "Mo app de xem goi y buoi sang cua ban."
  }
}
```

Android can:

1. canonicalize timezone cua may ve timezone canonical backend dang dung
2. subscribe theo timezone canonical do
3. nhan data payload
4. doc ngon ngu app hien tai
5. lay dung `localized_content[language]`
6. tu render notification local

## 5. Global timezone mode

Neu schedule khong co `timezone`, backend se:

1. load danh sach timezone canonical
2. moi phut kiem tra timezone nao dang den gio local cua schedule
3. gui tung message den `topic_<timezone_key>` cua timezone do

Vi du schedule:

```json
{
  "id": "daily_morning_global",
  "enabled": true,
  "when": {
    "type": "daily",
    "time": "09:00, 12:00, 18:00"
  }
}
```

co nghia la:

- 09:00 o Viet Nam se gui `topic_asia_ho_chi_minh`
- 12:00 o Viet Nam se gui `topic_asia_ho_chi_minh`
- 18:00 o Viet Nam se gui `topic_asia_ho_chi_minh`
- 09:00 o New York se gui `topic_america_new_york`
- 09:00 o Paris se gui `topic_europe_paris`

Backend se co gang canonicalize alias de tranh ban topic trung kieu `Asia/Saigon` neu `Asia/Ho_Chi_Minh` da la topic chuan.

## 6. Endpoint chinh

- `GET /health`
- `GET /schedules`
- `POST /jobs/process-scheduled`
- `POST /webhook/notifications`
- `GET /jobs/status`
- `DELETE /jobs/status?id=<dispatch_key>`
- `POST /jobs/clear-scheduled`

## 7. Luu y quan trong

- Khong co DB nen khong the dam bao chong gui trung 100% khi cloud retry tren instance moi.
- Backend dang dung file state nhe trong `/tmp` de giam trung lap theo kieu best-effort.
- Neu `localized_content` qua lon thi FCM se bi vuot gioi han payload. Backend da chan truoc cac payload qua lon.
