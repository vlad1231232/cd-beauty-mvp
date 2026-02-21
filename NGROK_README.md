# Полная инструкция: локальный запуск проекта с ngrok

Пошаговое руководство для запуска «cd beauty mvp» на своём компьютере и доступа к нему из интернета через ngrok (например, для теста на телефоне или для демо).

---

## 1. Требования

- **Python 3.10+** (проверка: `python --version`)
- **Проект** в папке, например: `c:\Users\vlad1\Desktop\cd beauty mvp`
- (Опционально) **Аккаунт ngrok** — для бесплатного тарифа достаточно зарегистрироваться на [ngrok.com](https://ngrok.com), чтобы не упираться в лимиты

---

## 2. Установка ngrok

### Вариант A: через winget (Windows)

```powershell
winget install ngrok
```

### Вариант B: вручную

1. Открой [https://ngrok.com/download](https://ngrok.com/download).
2. Скачай архив для Windows.
3. Распакуй `ngrok.exe` в любую папку (например, в папку проекта или в `C:\ngrok`).
4. При желании добавь эту папку в `PATH`, чтобы вызывать `ngrok` из любого места.

### Проверка

```powershell
ngrok version
```

Должна отобразиться версия (например, `ngrok version 3.x.x`).

### (Рекомендуется) Авторизация ngrok

Бесплатный аккаунт даёт стабильный доступ и больше лимитов:

1. Зарегистрируйся на [dashboard.ngrok.com](https://dashboard.ngrok.com/signup).
2. В личном кабинете скопируй **Authtoken**.
3. В терминале выполни (подставь свой токен):

```powershell
ngrok config add-authtoken ВАШ_ТОКЕН
```

---

## 3. Подготовка проекта (один раз)

### 3.1. Перейти в папку проекта

```powershell
cd "c:\Users\vlad1\Desktop\cd beauty mvp"
```

### 3.2. Создать виртуальное окружение (если ещё нет)

```powershell
python -m venv venv
```

### 3.3. Активировать виртуальное окружение

**PowerShell:**

```powershell
.\venv\Scripts\Activate.ps1
```

**CMD:**

```cmd
venv\Scripts\activate.bat
```

В начале строки должно появиться `(venv)`.

### 3.4. Установить зависимости

```powershell
pip install -r requirements.txt
```

### 3.5. Применить миграции (если ещё не делал)

```powershell
python manage.py migrate
```

### 3.6. (По желанию) Создать суперпользователя

```powershell
python manage.py createsuperuser
```

---

## 4. Запуск: два терминала

Нужны **два окна терминала** (PowerShell или CMD).

---

### Терминал 1: Django

1. Открой первый терминал.
2. Перейди в папку проекта и активируй venv:

```powershell
cd "c:\Users\vlad1\Desktop\cd beauty mvp"
.\venv\Scripts\Activate.ps1
```

3. Запусти сервер так, чтобы он слушал все интерфейсы (для ngrok это обязательно):

```powershell
python manage.py runserver 0.0.0.0:8000
```

Оставь это окно открытым. Должно появиться что-то вроде:

```
Starting development server at http://0.0.0.0:8000/
```

---

### Терминал 2: ngrok

1. Открой **второй** терминал (первый с Django не закрывай).
2. Запусти туннель на порт 8000:

```powershell
ngrok http 8000
```

3. В окне ngrok появится что-то вроде:

```
Forwarding    https://xxxx-xx-xx-xx-xx.ngrok-free.app -> http://localhost:8000
```

Скопируй адрес **https://…ngrok-free.app** (или **https://…ngrok-free.dev** — домен может отличаться).

---

## 5. Настройка CSRF для ngrok (если формы не работают)

В проекте уже включён **NgrokCSRFMiddleware**: в режиме `DEBUG` он автоматически добавляет текущий ngrok-хост в `CSRF_TRUSTED_ORIGINS`. Часто этого достаточно, и ничего вручную задавать не нужно.

Если при отправке форм через ngrok-ссылку появляется ошибка **403 (CSRF)**:

1. Узнай свой ngrok-URL из окна ngrok (например, `https://abc123.ngrok-free.app`).
2. В **том же терминале**, где будешь запускать `runserver`, задай переменную окружения (подставь свой URL):

**PowerShell:**

```powershell
$env:CSRF_TRUSTED_ORIGINS = "https://abc123.ngrok-free.app"
python manage.py runserver 0.0.0.0:8000
```

**CMD:**

```cmd
set CSRF_TRUSTED_ORIGINS=https://abc123.ngrok-free.app
python manage.py runserver 0.0.0.0:8000
```

Важно: URL должен совпадать с тем, что показывает ngrok (с `https://`, без слэша в конце). Если домен `ngrok-free.dev`, подставь его.

---

## 6. Открытие сайта

- **Локально:** в браузере открой [http://127.0.0.1:8000/](http://127.0.0.1:8000/).
- **Через интернет:** открой скопированный адрес ngrok, например `https://xxxx.ngrok-free.app`.

При первом заходе через ngrok на бесплатном тарифе может появиться страница **«Visit Site»** — нажми кнопку, чтобы продолжить.

---

## 7. Поделиться ссылкой

Ссылку вида `https://xxxx.ngrok-free.app` можно отправлять другим людям. Они смогут открыть сайт, пока запущены и Django, и ngrok.

На бесплатном тарифе **ссылка меняется** при каждом новом запуске `ngrok http 8000`.

---

## 8. Остановка

- В терминале с **ngrok**: `Ctrl+C`.
- В терминале с **Django**: `Ctrl+C`.

После этого туннель и сервер остановятся.

---

## 9. Частые проблемы

| Проблема | Что проверить |
|----------|----------------|
| «Connection refused» по ngrok-ссылке | Запущен ли `runserver 0.0.0.0:8000` в первом терминале? |
| 403 при отправке форм (логин, регистрация и т.д.) | Добавь ngrok-URL в `CSRF_TRUSTED_ORIGINS` (см. раздел 5) или убедись, что `DEBUG=True` и middleware не отключён. |
| Страница «Visit Site» у ngrok | Нормально для бесплатного плана — нажать кнопку и продолжить. |
| Ссылка перестала открываться | На бесплатном плане URL меняется при перезапуске ngrok; используй новый адрес из окна ngrok. |
| Cursor/IDE не запускает runserver | Запускай команды в обычном PowerShell/CMD **не от администратора** (см. сообщение про sandbox). |

---

## 10. Краткая шпаргалка (после первой настройки)

**Терминал 1:**

```powershell
cd "c:\Users\vlad1\Desktop\cd beauty mvp"
.\venv\Scripts\Activate.ps1
python manage.py runserver 0.0.0.0:8000
```

**Терминал 2:**

```powershell
ngrok http 8000
```

Скопировать `https://….ngrok-free.app` из окна ngrok и открыть в браузере или отправить друзьям.

Готово.
