# Huong Dan Viet Schedule

File nay dung de huong dan team viet [schedules.json](/Users/namtran/Documents/WorkStation/backend/schedules.json) theo dung convention hien tai.

## Quy tac bat buoc

Moi schedule moi deu phai khai bao day du `title` va `des` cho toan bo cac language codes sau:

- `en`: English
- `vi`: Vietnamese
- `fil`: Filipino
- `it`: Italian
- `pt`: Portuguese
- `ko`: Korean
- `ar`: Arabic
- `ja`: Japanese
- `tr`: Turkish
- `in`: Indonesian
- `zh`: Chinese
- `hi`: Hindi
- `es`: Spanish

Khong duoc:

- bo thieu bat ky language nao trong danh sach tren
- chi viet `en` roi de backend fallback cho cac ngon ngu con lai
- truyen `title` hoac `des` dang string neu noi dung do chua du 13 ngon ngu

Noi cach khac:

- `title` phai la object `language -> title`
- `des` phai la object `language -> description`
- moi object phai co du 13 keys ben tren
- moi language co the dung 1 cau string hoac toi da 10 cau string trong array

## Content variants chon lan luot

Backend hien support nhieu cau co dinh theo tung language:

- `title.<language>` co the la string hoac `string[]`
- `des.<language>` co the la string hoac `string[]`
- moi array toi da `10` cau
- moi lan dispatch backend se chon `1` cau cho `title` va `1` cau cho `des`
- backend luu state theo `schedule_id + timezone_key` de biet variant nao da gui
- moi lan gui thanh cong se mark variant do la da gui, lan sau chon variant chua gui tiep theo
- khi da gui het 10 variant trong mot vong, backend reset vong va quay lai variant 1
- neu gui fail hoan toan thi variant do khong bi mark la da gui

## Mau schedule daily

Vi du mot schedule `daily` cho toan bo device, co nhieu moc gio trong cung mot field `time`:

```json
{
  "id": "daily_evening_global",
  "enabled": true,
  "when": {
    "type": "daily",
    "time": "21:50, 21:55, 22:00"
  },
  "title": {
    "en": ["Hello", "Good morning", "Hi there"],
    "vi": "Xin chao",
    "fil": "Hello",
    "it": "Ciao",
    "pt": "Ola",
    "ko": "Annyeong",
    "ar": "Marhaban",
    "ja": "Konnichiwa",
    "tr": "Merhaba",
    "in": "Halo",
    "zh": "Ni hao",
    "hi": "Namaste",
    "es": "Hola"
  },
  "des": {
    "en": ["Hi", "Have a nice day", "Open the app now"],
    "vi": "Xin chao",
    "fil": "Hi",
    "it": "Ciao",
    "pt": "Oi",
    "ko": "Annyeong",
    "ar": "Ahlan",
    "ja": "Ya",
    "tr": "Selam",
    "in": "Hai",
    "zh": "Ni hao",
    "hi": "Namaste",
    "es": "Hola"
  }
}
```

## Mau schedule cho 1 timezone

Neu chi muon ban cho 1 timezone cu the, them field `timezone`:

```json
{
  "id": "daily_evening_ho_chi_minh",
  "enabled": true,
  "timezone": "Asia/Ho_Chi_Minh",
  "when": {
    "type": "daily",
    "time": "21:50, 21:55, 22:00"
  },
  "title": {
    "en": "Hello",
    "vi": "Xin chao",
    "fil": "Hello",
    "it": "Ciao",
    "pt": "Ola",
    "ko": "Annyeong",
    "ar": "Marhaban",
    "ja": "Konnichiwa",
    "tr": "Merhaba",
    "in": "Halo",
    "zh": "Ni hao",
    "hi": "Namaste",
    "es": "Hola"
  },
  "des": {
    "en": "Hi",
    "vi": "Xin chao",
    "fil": "Hi",
    "it": "Ciao",
    "pt": "Oi",
    "ko": "Annyeong",
    "ar": "Ahlan",
    "ja": "Ya",
    "tr": "Selam",
    "in": "Hai",
    "zh": "Ni hao",
    "hi": "Namaste",
    "es": "Hola"
  }
}
```

## Mau schedule once

```json
{
  "id": "once_launch_global",
  "enabled": true,
  "when": {
    "type": "once",
    "datetime": "2026-04-10T21:50:00"
  },
  "title": {
    "en": "Hello",
    "vi": "Xin chao",
    "fil": "Hello",
    "it": "Ciao",
    "pt": "Ola",
    "ko": "Annyeong",
    "ar": "Marhaban",
    "ja": "Konnichiwa",
    "tr": "Merhaba",
    "in": "Halo",
    "zh": "Ni hao",
    "hi": "Namaste",
    "es": "Hola"
  },
  "des": {
    "en": "Hi",
    "vi": "Xin chao",
    "fil": "Hi",
    "it": "Ciao",
    "pt": "Oi",
    "ko": "Annyeong",
    "ar": "Ahlan",
    "ja": "Ya",
    "tr": "Selam",
    "in": "Hai",
    "zh": "Ni hao",
    "hi": "Namaste",
    "es": "Hola"
  }
}
```

## Checklist truoc khi deploy

- `id` la duy nhat
- `enabled` dung la `true` hoac `false`
- `when.type` la `daily` hoac `once`
- neu `daily`, `when.time` co the la 1 gio hoac nhieu gio cach nhau boi dau phay
- neu `once`, `when.datetime` la local datetime hop le
- `title` co du 13 ngon ngu bat buoc
- `des` co du 13 ngon ngu bat buoc
- moi `title.<language>` va `des.<language>` neu la array thi khong qua 10 cau
- neu chi ban 1 timezone, them `timezone`
- neu ban cho toan bo device, bo trong `timezone`

## Deploy gate

Firebase deploy da co `predeploy` hook chay:

```bash
python3 scripts/validate_schedules.py
```

Neu `schedules.json` thieu bat ky ngon ngu nao trong 13 ngon ngu bat buoc, deploy se bi dung lai truoc khi upload functions.

## Ghi chu

Backend hien reject schedule neu thieu 1 trong 13 ngon ngu bat buoc. `default_language` chi la co che phong thu cho client.

Quy uoc viet schedule cua team la:

- luon dien du 13 ngon ngu
- khong dua vao fallback de bu language thieu
