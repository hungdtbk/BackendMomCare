# Setup Cloud Cho Backend

File này viết theo kiểu thao tác trên giao diện web, dành cho người không rành kỹ thuật.

Project hiện tại:

```text
vibe-88f57
```

Các link chính:

- Firebase Console: [https://console.firebase.google.com/](https://console.firebase.google.com/)
- Google Cloud Console: [https://console.cloud.google.com/](https://console.cloud.google.com/)
- Billing: [https://console.cloud.google.com/billing](https://console.cloud.google.com/billing)
- API Library: [https://console.cloud.google.com/apis/library](https://console.cloud.google.com/apis/library)
- IAM: [https://console.cloud.google.com/iam-admin/iam](https://console.cloud.google.com/iam-admin/iam)
- Service Accounts: [https://console.cloud.google.com/iam-admin/serviceaccounts](https://console.cloud.google.com/iam-admin/serviceaccounts)
- Cloud Functions: [https://console.cloud.google.com/functions/list](https://console.cloud.google.com/functions/list)
- Logs Explorer: [https://console.cloud.google.com/logs/query](https://console.cloud.google.com/logs/query)

## 1. Tạo hoặc mở project

1. Mở [Firebase Console](https://console.firebase.google.com/).
2. Nếu chưa có project thì bấm `Add project`.
3. Nếu đã có project thì mở đúng project cần dùng.
4. Kiểm tra project id đúng với backend.

Ví dụ project hiện tại:

```text
vibe-88f57
```

## 2. Bật billing

1. Mở [Billing](https://console.cloud.google.com/billing).
2. Chọn đúng project.
3. Gắn billing account vào project.

## 3. Bật các API cần thiết

1. Mở [API Library](https://console.cloud.google.com/apis/library).
2. Chọn đúng project.
3. Tìm và bấm `Enable` cho từng API sau:

- `Cloud Functions API`
- `Cloud Build API`
- `Artifact Registry API`
- `Cloud Scheduler API`
- `Cloud Run Admin API`
- `Eventarc API`
- `Pub/Sub API`
- `Cloud Storage API`

## 4. Tạo service account

1. Mở `Service Accounts` trên Firebase / project settings
2. Trong Admin SDK configuration snippet chọn `Python`
3. Bấm `Generate new private key`.
4. Tải file về máy.

Đổi tên file thành:

```text
serviceAccountKey.json
```


## 5. Cấp quyền IAM

1. Mở [IAM](https://console.cloud.google.com/iam-admin/iam).
2. Tìm service account vừa tạo (có dạng: firebase-adminsdk-fbsvc@vibe-88f57.iam.gserviceaccount.com).
3. Bấm `Edit principal`.
4. Gán đúng các quyền dưới đây.
5. Bấm `Save`.

Danh sách quyền cần cấp:

- `Cloud Functions Admin`
- `Cloud Functions Developer`
- `Cloud Scheduler Admin`
- `Firebase Admin SDK Administrator Service Agent`
- `Logs Viewer`
- `Service Account Token Creator`
- `Service Account User`
- `Service Usage Consumer`

Đây là đúng bộ quyền giống ảnh đang dùng.

## 6. Đặt file key vào backend

1. Mở thư mục backend trên máy.
2. Chép file `serviceAccountKey.json` vào thư mục đó.
3. Đảm bảo trong file `.env` có dòng:

```text
SERVICE_ACCOUNT_KEY_PATH=serviceAccountKey.json
```

## 7. Deploy BE 
Sử dụng Cursor mở folder code BE này rồi promt "deploy to server"

## 8. Kiểm tra backend đã lên cloud chưa

Mở link health:

[https://us-central1-vibe-88f57.cloudfunctions.net/health](https://us-central1-vibe-88f57.cloudfunctions.net/health)

Nếu backend chạy bình thường thì sẽ thấy JSON có `status: ok`.

## 9. Xem function và log

### Xem function

1. Mở [Cloud Functions](https://console.cloud.google.com/functions/list).
2. Chọn đúng project.
3. Kiểm tra có các function:

- `health`
- `notifications_webhook`
- `jobs_status`
- `clear_scheduled_state`
- `dispatch_scheduled_notifications`

### Xem log

1. Mở [Logs Explorer](https://console.cloud.google.com/logs/query).
2. Chọn đúng project.
3. Tìm theo từ khóa:

```text
dispatch_event=
```

hoặc:

```text
scheduler_event=
```

## 10. Checklist ngắn

1. Tạo hoặc mở đúng project Firebase
2. Bật billing
3. Bật các API cần thiết
4. Tạo service account
5. Gán đúng 8 quyền IAM
6. Tạo file key JSON
7. Đặt `serviceAccountKey.json` vào thư mục backend
8. Kiểm tra `SERVICE_ACCOUNT_KEY_PATH` trong `.env`
9. Nhờ người kỹ thuật deploy backend
10. Mở link health để kiểm tra
11. Vào Functions / Logs để xem hệ thống chạy

## 11. Link tài liệu chính thức

- Firebase project + Google Cloud: [https://firebase.google.com/docs/projects/use-firebase-with-existing-cloud-project](https://firebase.google.com/docs/projects/use-firebase-with-existing-cloud-project)
- Billing: [https://docs.cloud.google.com/billing/docs/how-to/modify-project](https://docs.cloud.google.com/billing/docs/how-to/modify-project)
- Tạo service account: [https://cloud.google.com/iam/docs/creating-managing-service-accounts](https://cloud.google.com/iam/docs/creating-managing-service-accounts)
- Gán quyền IAM: [https://cloud.google.com/iam/docs/grant-role-console](https://cloud.google.com/iam/docs/grant-role-console)
