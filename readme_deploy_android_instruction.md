# FCM Implementation Guide

Tài liệu này mô tả cách triển khai Firebase Cloud Messaging giống flow hiện tại của app để có thể ráp sang project Android khác. Flow hiện tại dùng **topic theo timezone**, app tự parse `data` payload, tự localize nội dung, tự tạo local notification và điều hướng khi user bấm notification.

## Mục tiêu

- Android app nhận FCM bằng `FirebaseMessagingService`.
- App subscribe đúng 1 topic hiện tại theo timezone device.
- BE gửi push vào topic timezone, ví dụ `topic_asia_ho_chi_minh`.
- Không dùng các topic language legacy như `topic_en`, `topic_vi`.
- Không dùng topic language-timezone legacy như `topic_en__asia_ho_chi_minh`.
- App nhận **data-only message** để tự xử lý localization và navigation đồng nhất.

## Source Of Truth Trong Project Này

- `app/src/main/java/com/swift/chatbot/ai/assistant/service/FcmTopicManager.kt`
- `app/src/main/java/com/swift/chatbot/ai/assistant/service/AppFirebaseMessagingService.kt`
- `app/src/main/java/com/swift/chatbot/ai/assistant/service/NotificationService.kt`
- `app/src/main/java/com/swift/chatbot/ai/assistant/database/local/datastore/AppDataStore.kt`
- `app/src/main/java/com/swift/chatbot/ai/assistant/app/MainApplication.kt`
- `app/src/main/java/com/swift/chatbot/ai/assistant/ui/screen/chooseLanguage/ChooseLanguageViewModel.kt`
- `app/src/main/AndroidManifest.xml`

## Firebase Console Setup

1. Tạo Firebase project hoặc dùng project hiện có.
2. Add Android app với đúng `applicationId` của build cần chạy.
3. Download `google-services.json`.
4. Đặt file vào module app:

```text
app/google-services.json
```

5. Bật Firebase Cloud Messaging trong Firebase project.
6. Với backend, tạo service account hoặc dùng Firebase Admin SDK để gửi HTTP v1 message.

Lưu ý: `applicationId` trong Gradle phải khớp với package app đã add trong Firebase Console. Nếu có nhiều flavor/build type thì mỗi `applicationId` cần app config tương ứng.

## Gradle Setup

Root `build.gradle` cần Google Services plugin:

```gradle
plugins {
    id("com.google.gms.google-services") version "4.4.2" apply false
}
```

`app/build.gradle` apply plugin:

```gradle
plugins {
    id "com.android.application"
    id "org.jetbrains.kotlin.android"
    id "com.google.gms.google-services"
}
```

Dependencies tối thiểu:

```gradle
dependencies {
    implementation platform("com.google.firebase:firebase-bom:<latest-version>")
    implementation "com.google.firebase:firebase-messaging-ktx"
    implementation "org.jetbrains.kotlinx:kotlinx-coroutines-android:<version>"
    implementation "org.jetbrains.kotlinx:kotlinx-coroutines-play-services:<version>"
    implementation "androidx.datastore:datastore-preferences:<version>"
}
```

Nếu dùng Hilt như project này:

```gradle
plugins {
    id "dagger.hilt.android.plugin"
    id "kotlin-kapt"
}

dependencies {
    implementation "com.google.dagger:hilt-android:<version>"
    kapt "com.google.dagger:hilt-android-compiler:<version>"
}
```

## AndroidManifest Setup

Permissions:

```xml
<uses-permission android:name="android.permission.INTERNET" />
<uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
```

Default Firebase notification channel:

```xml
<meta-data
    android:name="com.google.firebase.messaging.default_notification_channel_id"
    android:value="FCM_PUSH" />
```

Firebase messaging service:

```xml
<service
    android:name=".service.AppFirebaseMessagingService"
    android:exported="false">
    <intent-filter>
        <action android:name="com.google.firebase.MESSAGING_EVENT" />
    </intent-filter>
</service>
```

Không khai báo receiver timezone nếu không muốn sync ngay khi timezone đổi:

```xml
<!-- Không cần nếu chỉ sync khi app start/token đổi -->
<!-- <action android:name="android.intent.action.TIMEZONE_CHANGED" /> -->
```

## DataStore Keys

App cần lưu token và topic hiện tại. Topic hiện tại dùng để biết topic cũ nào cần unsubscribe khi target topic đổi.

```kotlin
class AppDataStore(
    private val appStore: DataStore<Preferences>,
) {
    suspend fun setFcmToken(token: String) {
        appStore.edit { it[KEY_FCM_TOKEN] = token }
    }

    suspend fun getFcmToken(): String? {
        return appStore.data.map { it[KEY_FCM_TOKEN] }.firstOrNull()
    }

    suspend fun setFcmTopic(topic: String) {
        appStore.edit { it[KEY_FCM_TOPIC] = topic }
    }

    suspend fun getFcmTopic(): String? {
        return appStore.data.map { it[KEY_FCM_TOPIC] }.firstOrNull()
    }

    suspend fun clearFcmTopic() {
        appStore.edit { it.remove(KEY_FCM_TOPIC) }
    }

    companion object {
        val KEY_FCM_TOKEN = stringPreferencesKey("KEY_FCM_TOKEN")
        val KEY_FCM_TOPIC = stringPreferencesKey("KEY_FCM_TOPIC")
    }
}
```

Nếu project chưa có DataStore, có thể thay bằng `SharedPreferences`, nhưng cần đảm bảo các thao tác subscribe/unsubscribe chạy tuần tự và topic hiện tại được persist.

## Topic Contract Với BE

BE chỉ cần tạo topic theo timezone:

```text
topic_<normalized_timezone>
```

Rule normalize:

1. Lấy timezone ID chuẩn, ví dụ `Asia/Ho_Chi_Minh`.
2. Lowercase theo locale ổn định.
3. Thay mọi cụm ký tự không phải `a-z` hoặc `0-9` bằng `_`.
4. Trim `_` ở đầu/cuối.
5. Nếu rỗng thì fallback `utc`.

Ví dụ:

| Timezone ID | FCM topic |
| --- | --- |
| `Asia/Ho_Chi_Minh` | `topic_asia_ho_chi_minh` |
| `America/New_York` | `topic_america_new_york` |
| `Europe/London` | `topic_europe_london` |
| `UTC` | `topic_utc` |

Không dùng các topic này vì app hiện tại không còn subscribe/clean chúng:

```text
topic_en
topic_vi
topic_fil
topic_en__asia_ho_chi_minh
topic_vi__asia_ho_chi_minh
```

Hàm normalize tương đương trên backend JavaScript:

```js
function normalizeTimezoneKey(timezoneId) {
  const normalized = String(timezoneId || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");

  return normalized || "utc";
}

function resolveTopic(timezoneId) {
  return `topic_${normalizeTimezoneKey(timezoneId)}`;
}
```

## FcmTopicManager

Manager này chỉ quản lý topic hiện tại. Nếu topic đã lưu khác target topic mới thì unsubscribe topic cũ, subscribe topic mới và lưu lại.

```kotlin
@Singleton
class FcmTopicManager @Inject constructor(
    private val dataStore: AppDataStore,
) {
    suspend fun syncTopicForCurrentAppLanguage(forceResubscribe: Boolean = false) {
        val language = dataStore.getAppLanguage() ?: TranslateLanguage.getPredictAppLanguage()
        syncTopicForLanguage(language, forceResubscribe)
    }

    suspend fun syncTopicForLanguage(
        language: TranslateLanguage,
        forceResubscribe: Boolean = false,
    ) {
        val timezoneId = TimeZone.getDefault().id
        val targetTopic = resolveTopic(
            languageCode = language.languageCode,
            timezoneId = timezoneId,
        )
        val currentTopic = dataStore.getFcmTopic()

        if (!currentTopic.isNullOrBlank() && currentTopic != targetTopic) {
            FirebaseMessaging.getInstance().unsubscribeFromTopic(currentTopic).await()
        }

        if (!forceResubscribe && currentTopic == targetTopic) {
            return
        }

        FirebaseMessaging.getInstance().subscribeToTopic(targetTopic).await()
        dataStore.setFcmTopic(targetTopic)
    }

    suspend fun unsubscribeAllTopics() {
        val currentTopic = dataStore.getFcmTopic()
        if (!currentTopic.isNullOrBlank()) {
            FirebaseMessaging.getInstance().unsubscribeFromTopic(currentTopic).await()
        }
        dataStore.clearFcmTopic()
    }

    @Suppress("UNUSED_PARAMETER")
    fun resolveTopic(
        languageCode: String?,
        timezoneId: String = TimeZone.getDefault().id,
    ): String {
        return "topic_${normalizeTimezoneKey(timezoneId)}"
    }

    fun normalizeTimezoneKey(timezoneId: String?): String {
        val normalized = timezoneId
            ?.trim()
            ?.lowercase(Locale.US)
            ?.replace(Regex("[^a-z0-9]+"), "_")
            ?.trim('_')
            .orEmpty()

        return normalized.ifBlank { "utc" }
    }
}
```

`languageCode` hiện được giữ trong signature để không phải đổi call site khi project đang có flow app language, nhưng topic không phụ thuộc language.

## Khi Nào Sync Topic

### 1. Khi app start

Trong `Application.onCreate()`:

```kotlin
FirebaseMessaging.getInstance().token
    .addOnSuccessListener { token ->
        appScope.launch {
            dataStore.setFcmToken(token)
        }
    }

appScope.launch {
    runCatching {
        fcmTopicManager.syncTopicForCurrentAppLanguage()
    }.onFailure { error ->
        Log.e("FcmTrace", "initialTopicSyncFailed", error)
    }
}
```

### 2. Khi FCM token đổi

Trong `FirebaseMessagingService.onNewToken()`:

```kotlin
override fun onNewToken(token: String) {
    super.onNewToken(token)
    serviceScope.launch {
        dataStore.setFcmToken(token)
        fcmTopicManager.syncTopicForCurrentAppLanguage(forceResubscribe = true)
    }
}
```

`forceResubscribe = true` giúp token mới chắc chắn được subscribe vào topic hiện tại.

### 3. Khi user đổi app language

Vì topic không phụ thuộc language nữa, call này không bắt buộc. Có thể giữ nếu muốn đảm bảo app đã subscribe topic hiện tại:

```kotlin
fcmTopicManager.syncTopicForLanguage(appliedAppLanguage)
```

Nếu timezone không đổi và topic đã đúng, hàm sẽ return, không unsubscribe/subscribe lại.

### 4. Khi user đổi timezone

Project hiện tại **không dùng `TIMEZONE_CHANGED` receiver**. Nghĩa là đổi timezone không sync ngay lập tức. Lần app start sau, hoặc khi token đổi, app sẽ:

1. Resolve target topic theo timezone mới.
2. Unsubscribe `currentTopic` cũ đã lưu.
3. Subscribe target topic mới.
4. Lưu target topic mới.

Nếu project khác cần sync ngay khi timezone đổi, có thể thêm receiver, nhưng chỉ được gọi `syncTopicForCurrentAppLanguage()`; không được loop clean các topic không tồn tại trên BE.

## FirebaseMessagingService

Service nhận push, parse `data`, chọn nội dung localized, rồi gọi `NotificationService` để show local notification.

```kotlin
@AndroidEntryPoint
class AppFirebaseMessagingService : FirebaseMessagingService() {
    @Inject lateinit var notificationService: NotificationService
    @Inject lateinit var dataStore: AppDataStore
    @Inject lateinit var fcmTopicManager: FcmTopicManager

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onNewToken(token: String) {
        super.onNewToken(token)
        serviceScope.launch {
            dataStore.setFcmToken(token)
            fcmTopicManager.syncTopicForCurrentAppLanguage(forceResubscribe = true)
        }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        super.onMessageReceived(message)
        val data = message.data

        val title = data["title"] ?: getString(R.string.app_name)
        val body = data["shortDesc"]
            ?: data["des"]
            ?: data["body"]
            ?: data["description"]
            ?: message.notification?.body
            ?: ""

        if (title.isBlank() && body.isBlank()) return

        val notificationId = ((message.messageId?.hashCode()
            ?: System.currentTimeMillis().hashCode()) and Int.MAX_VALUE)

        notificationService.showPushNotification(
            title = title,
            content = body,
            navigation = data["navigation"],
            notificationId = notificationId
        )
    }

    override fun onDestroy() {
        serviceScope.cancel()
        super.onDestroy()
    }
}
```

Project này có thêm logic `localized_content` nâng cao. Nếu bê nguyên flow localization, giữ các key ở phần payload bên dưới.

## Payload Contract

Nên gửi **data-only message**. Không nên gửi block `notification` nếu cần app tự parse localization/navigation. Nếu gửi block `notification`, khi app ở background Firebase SDK có thể tự hiển thị notification và `onMessageReceived()` không chạy theo logic custom.

Tất cả value trong FCM `data` phải là string.

### Supported Keys

| Key | Required | Ý nghĩa |
| --- | --- | --- |
| `localized_content` | Recommended | JSON object đã stringify, map language code sang nội dung. |
| `default_language` | Optional | Language fallback nếu app language không có trong `localized_content`. |
| `title` | Fallback | Title phẳng nếu không có localized title. |
| `shortDesc` | Fallback | Body ưu tiên cao nhất trong flat payload. |
| `des` | Fallback | Body fallback sau `shortDesc`. |
| `body` | Fallback | Body fallback sau `des`. |
| `description` | Optional | Long description hoặc body fallback. |
| `navigation` | Optional | Điều hướng khi user bấm notification, ví dụ `CHAT`. |
| `notificationType` | Optional | Metadata nội bộ, default trong app. |
| `action` | Optional | Metadata nội bộ, default trong app. |
| `extraData` | Optional | Metadata thêm. |
| `botId` | Optional | Metadata bot. |
| `avatarConfig` | Optional | Metadata avatar. |

Nếu title và body sau khi resolve đều rỗng, app bỏ qua message và không show notification.

### Localized Content Format

`localized_content` là JSON object nhưng phải gửi dưới dạng string trong FCM `data`.

Mỗi key là app language code:

```text
en, vi, fil, it, pt, ko, ar, ja, tr, in, zh, hi, es
```

Mỗi value hỗ trợ:

- `title`
- `des`
- `body`
- `description`

App chọn body trong mỗi localized entry theo thứ tự:

```text
des -> body -> description
```

App chọn language theo thứ tự:

```text
current app language -> default_language -> en -> first valid localized entry
```

Raw JSON trước khi stringify:

```json
{
  "en": {
    "title": "Daily reminder",
    "des": "Ask me anything today."
  },
  "vi": {
    "title": "Nhắc nhở hằng ngày",
    "des": "Hỏi mình bất cứ điều gì hôm nay."
  }
}
```

Khi đưa vào FCM `data`, backend phải stringify:

```json
{
  "localized_content": "{\"en\":{\"title\":\"Daily reminder\",\"des\":\"Ask me anything today.\"},\"vi\":{\"title\":\"Nhắc nhở hằng ngày\",\"des\":\"Hỏi mình bất cứ điều gì hôm nay.\"}}"
}
```

## Backend Send Examples

### Firebase HTTP v1

```json
{
  "message": {
    "topic": "topic_asia_ho_chi_minh",
    "android": {
      "priority": "HIGH"
    },
    "data": {
      "default_language": "en",
      "navigation": "CHAT",
      "localized_content": "{\"en\":{\"title\":\"Daily reminder\",\"des\":\"Ask me anything today.\"},\"vi\":{\"title\":\"Nhắc nhở hằng ngày\",\"des\":\"Hỏi mình bất cứ điều gì hôm nay.\"}}"
    }
  }
}
```

### Firebase Admin SDK

```js
import { getMessaging } from "firebase-admin/messaging";

const timezoneId = "Asia/Ho_Chi_Minh";
const topic = resolveTopic(timezoneId);

const localizedContent = {
  en: {
    title: "Daily reminder",
    des: "Ask me anything today."
  },
  vi: {
    title: "Nhắc nhở hằng ngày",
    des: "Hỏi mình bất cứ điều gì hôm nay."
  }
};

await getMessaging().send({
  topic,
  android: {
    priority: "high"
  },
  data: {
    default_language: "en",
    navigation: "CHAT",
    localized_content: JSON.stringify(localizedContent)
  }
});
```

### Flat Fallback Payload

```json
{
  "message": {
    "topic": "topic_asia_ho_chi_minh",
    "android": {
      "priority": "HIGH"
    },
    "data": {
      "title": "Daily reminder",
      "shortDesc": "Ask me anything today.",
      "navigation": "CHAT"
    }
  }
}
```

## NotificationService

App tự tạo local notification để kiểm soát channel, style, permission và navigation.

Checklist:

- Tạo channel `FCM_PUSH` trước khi notify trên Android 8+.
- Dùng `NotificationCompat.Builder(context, "FCM_PUSH")`.
- Set `smallIcon`, `contentTitle`, `contentText`, `BigTextStyle`.
- Set `priority = PRIORITY_HIGH`.
- Set `category = CATEGORY_MESSAGE`.
- Set `autoCancel = true`.
- Với Android 13+, check `POST_NOTIFICATIONS` trước khi gọi `notify()`.

Skeleton:

```kotlin
@Singleton
class NotificationService @Inject constructor(
    @ApplicationContext private val context: Context,
) {
    private val notificationManager by lazy {
        context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
    }

    fun showPushNotification(
        title: CharSequence,
        content: CharSequence,
        navigation: String?,
        notificationId: Int,
    ) {
        createPushNotificationChannel()

        val intent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
            if (!navigation.isNullOrBlank()) {
                putExtra(MainActivity.EXTRA_NAVIGATION, navigation)
            }
        }

        val pendingIntent = PendingIntent.getActivity(
            context,
            notificationId,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val notification = NotificationCompat.Builder(context, PUSH_CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(content)
            .setStyle(NotificationCompat.BigTextStyle().bigText(content))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setDefaults(NotificationCompat.DEFAULT_ALL)
            .setContentIntent(pendingIntent)
            .setAutoCancel(true)
            .build()

        if (canPostNotifications()) {
            notificationManager.notify(notificationId, notification)
        }
    }

    private fun createPushNotificationChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel = NotificationChannel(
            PUSH_CHANNEL_ID,
            PUSH_CHANNEL_NAME,
            NotificationManager.IMPORTANCE_HIGH
        )
        notificationManager.createNotificationChannel(channel)
    }

    private fun canPostNotifications(): Boolean {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
    }

    companion object {
        const val PUSH_CHANNEL_ID = "FCM_PUSH"
        const val PUSH_CHANNEL_NAME = "Push notifications"
    }
}
```

## Navigation

Payload `navigation = "CHAT"` hiện được truyền vào `MainActivity.EXTRA_NAVIGATION`. Project mới cần tự implement cách đọc extra này ở `MainActivity`.

Ví dụ:

```kotlin
class MainActivity : AppCompatActivity() {
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleNavigation(intent)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handleNavigation(intent)
    }

    private fun handleNavigation(intent: Intent?) {
        when (intent?.getStringExtra(EXTRA_NAVIGATION)) {
            "CHAT" -> openChatTab()
        }
    }

    companion object {
        const val EXTRA_NAVIGATION = "extra_navigation"
    }
}
```

## Android 13 Notification Permission

Trên Android 13+, app cần request runtime permission:

```kotlin
Manifest.permission.POST_NOTIFICATIONS
```

Nếu permission chưa granted:

- FCM vẫn có thể đến app.
- App parse payload được.
- Nhưng `NotificationManager.notify()` nên bị skip để tránh crash/không đúng behavior.

## Test Checklist

1. App install lần đầu.
2. Mở app, kiểm tra log:

```text
subscribeInternal success topic=topic_<timezone>
syncTopicForLanguage ...
```

3. Không được thấy log unsubscribe các topic không có trên BE:

```text
unsubscribeInternal success topic=topic_en
unsubscribeInternal success topic=topic_vi
unsubscribeInternal success topic=topic_en__...
```

4. Gửi test message từ BE vào topic hiện tại.
5. App foreground: `onMessageReceived()` phải chạy.
6. App background: với data-only high priority, app vẫn nhận và tự tạo local notification.
7. Bấm notification, app mở đúng màn theo `navigation`.
8. Đổi timezone, mở lại app, kiểm tra app unsubscribe topic cũ đã lưu và subscribe topic timezone mới.
9. Đổi app language, nếu topic không phụ thuộc language thì không được subscribe topic language.
10. Android 13+: test cả khi permission notification chưa granted và đã granted.

## Logs Nên Có

Khi app đã đúng topic:

```text
FcmTopicManager D syncTopicForLanguage already subscribed topic=topic_asia_ho_chi_minh timezone=Asia/Ho_Chi_Minh
```

Khi topic đổi:

```text
FcmTopicManager D unsubscribeInternal success topic=topic_old_timezone
FcmTopicManager D subscribeInternal success topic=topic_new_timezone
FcmTopicManager D syncTopicForLanguage language=vi timezone=... targetTopic=... previousTopic=...
```

Khi token đổi:

```text
FcmTrace D onNewToken length=...
FcmTopicManager D subscribeInternal success topic=topic_asia_ho_chi_minh
```

## Migration Từ Flow Topic Cũ

Nếu project cũ từng dùng topic theo language:

```text
topic_en
topic_vi
topic_fil
```

hoặc language-timezone:

```text
topic_en__asia_ho_chi_minh
```

không nên loop unsubscribe toàn bộ các topic đó mỗi lần app start. Nếu cần cleanup thật sự, chỉ chạy một lần bằng migration flag local, hoặc tốt hơn bỏ qua vì Firebase unsubscribe topic không tồn tại trên BE không mang lại giá trị và làm log nhiễu.

Flow hiện tại chỉ cleanup `currentTopic` mà app đã lưu:

```text
currentTopic != targetTopic -> unsubscribe currentTopic -> subscribe targetTopic
```

## Troubleshooting

### Không nhận được push

- Kiểm tra `google-services.json` đúng Firebase project và đúng `applicationId`.
- Kiểm tra app có internet.
- Kiểm tra topic app subscribe có đúng với topic BE gửi không.
- Kiểm tra BE gửi `data` chứ không chỉ gửi `notification`.
- Kiểm tra Firebase HTTP v1 response có lỗi `UNREGISTERED`, `INVALID_ARGUMENT`, hoặc permission service account không.

### Notification không hiện

- Android 13+ cần `POST_NOTIFICATIONS`.
- Channel `FCM_PUSH` phải được tạo trước khi notify.
- `smallIcon` phải là drawable hợp lệ.
- Payload sau resolve không được rỗng cả title/body.

### `onMessageReceived()` không chạy khi background

- Không gửi block `notification` nếu cần app tự xử lý.
- Gửi data-only message.
- Set Android priority `HIGH` nếu cần realtime hơn.

### Topic sai format

So sánh normalize giữa Android và BE. Android dùng:

```kotlin
timezoneId
    .trim()
    .lowercase(Locale.US)
    .replace(Regex("[^a-z0-9]+"), "_")
    .trim('_')
```

BE phải tạo ra cùng key.

## Minimal File List Khi Ráp Sang Project Khác

1. `FcmTopicManager`
2. `AppFirebaseMessagingService`
3. `NotificationService`
4. DataStore hoặc SharedPreferences lưu `KEY_FCM_TOKEN`, `KEY_FCM_TOPIC`
5. Manifest service + permissions + default channel metadata
6. `Application.onCreate()` sync token/topic
7. `MainActivity` handle `EXTRA_NAVIGATION`
8. Backend send topic `topic_<normalized_timezone>` với data-only payload
