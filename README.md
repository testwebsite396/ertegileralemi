# Сөйлейтін ғалам

Цифровой сторителлинг для детей 4–6 лет на казахском языке. Помощник — Ақылды Үкі.

Озвучку делает **сам GitHub** во вкладке **Actions**: озвучивает все фразы из
`voice/phrases.json` голосами Microsoft (Айгүл, Дәулет и персонажи) и публикует сайт
на GitHub Pages. Большие звуковые файлы загружать через браузер не нужно.

---

## Как настроить (один раз)

### 1. Переключите GitHub Pages на Actions
**Settings → Pages → Build and deployment → Source: GitHub Actions.**
Старая версия сайта будет работать, пока не опубликуется новая.

### 2. Загрузите файлы (они маленькие, всего около 1 МБ)
1. На главной странице репозитория: **Add file → Upload files**.
2. Из распакованной папки перетащите: `index.html`, `README.md` и **папку** `voice` целиком.
   `index.html` заменит старый.
3. **Commit changes**.

### 3. Добавьте файл, который запускает озвучку
1. **Add file → Create new file**.
2. Имя файла ровно: `.github/workflows/build.yml`
3. Вставьте весь текст из блока ниже (кнопка копирования справа вверху блока).
4. **Commit changes…** → **Commit changes**.

```yaml
# Сөйлейтін ғалам: GitHub сам озвучивает сайт и публикует его на GitHub Pages.
# Запускается при каждом изменении файлов и вручную кнопкой «Run workflow».
name: Озвучка и публикация сайта

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  build:
    name: Озвучить и собрать сайт
    runs-on: ubuntu-latest
    timeout-minutes: 150
    steps:
      - name: Скачать файлы репозитория
        uses: actions/checkout@v6

      - name: Установить Python
        uses: actions/setup-python@v6
        with:
          python-version: '3.12'

      - name: Установить edge-tts
        run: python -m pip install --upgrade edge-tts

      - name: Достать записи с прошлых запусков
        uses: actions/cache/restore@v5
        with:
          path: voice/audio_cache
          key: voices-${{ github.run_id }}-${{ github.run_attempt }}
          restore-keys: |
            voices-

      - name: Озвучить новые фразы
        env:
          VOICE_MINUTES: '100'
          VOICE_PARALLEL: '6'
        run: python voice/make_voice.py

      - name: Сохранить записи для следующих запусков
        if: always()
        uses: actions/cache/save@v5
        with:
          path: voice/audio_cache
          key: voices-${{ github.run_id }}-${{ github.run_attempt }}

      - name: Подготовить сайт для GitHub Pages
        uses: actions/upload-pages-artifact@v5
        with:
          path: _site

      - name: Большой файл для работы без интернета (можно скачать)
        uses: actions/upload-artifact@v6
        with:
          name: soileitin-galam-offline
          path: _offline
          retention-days: 14

  deploy:
    name: Опубликовать
    needs: build
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - name: Опубликовать на GitHub Pages
        id: deployment
        uses: actions/deploy-pages@v5
```

### 4. Смотрите, как GitHub озвучивает сайт
Вкладка **Actions** → запуск **«Озвучка и публикация сайта»** (жёлтый кружок — идёт работа).
Первый запуск озвучивает около 2900 записей и длится примерно **20–40 минут**.
Следующие запуски берут готовые записи из кэша и занимают несколько минут.
Когда всё зелёное ✅, внизу запуска есть таблица «Озвучка» — сколько записей готово.

### 5. Сайт
Адрес прежний: **Settings → Pages** → *Your site is live at …*.
Внизу главной страницы — раздел «Байланыс» и QR-код с этим адресом.

---

## Если что-то пошло не так
- **🟡 в таблице — не все записи готовы.** Сервис Microsoft иногда просит подождать.
  Сайт уже работает (недостающие фразы читает голос браузера).
  **Actions** → слева «Озвучка и публикация сайта» → справа **Run workflow** → **Run workflow**.
  Докачаются только недостающие.
- **Красный крестик на шаге «Опубликовать».** Проверьте шаг 1 (Source = GitHub Actions),
  затем откройте запуск и нажмите **Re-run all jobs**.

## Уборка (по желанию)
Старые папки `website` и `audio` в репозитории больше не нужны — сайт собирается заново
при каждом запуске. Удалить папку: открыть её → **⋯** справа вверху → **Delete directory**.

## Большой файл для работы без интернета
Откройте запуск в **Actions** → внизу **Artifacts** → **soileitin-galam-offline** (zip, хранится 14 дней).
Внутри `soileitin-galam-kazakh.html` — открывается двойным щелчком, звук внутри.

## Что лежит в репозитории
| Файл | Зачем |
|---|---|
| `index.html` | сайт без звука (звук добавляет GitHub) |
| `voice/phrases.json` | все фразы сайта |
| `voice/make_voice.py` | озвучка (edge-tts) и сборка сайта в `_site` |
| `.github/workflows/build.yml` | инструкция для GitHub Actions |

*edge-tts — неофициальная бесплатная программа, обращается к облачным голосам Microsoft Edge.
Официальный способ получить те же голоса — сервис Azure Speech.*
