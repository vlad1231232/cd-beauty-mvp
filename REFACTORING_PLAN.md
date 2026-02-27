# План разделения приложения: из bookings в отдельные приложения

Сейчас вся логика в одном приложении `bookings`. Цель — поэтапно перенести код в тематические приложения, не ломая работающий проект.

## Целевая структура

| Приложение   | Ответственность |
|-------------|------------------|
| **accounts** | Профили пользователей (UserProfile), аватар, вход через Telegram |
| **salons**   | Салоны (Salon, SalonPhoto, SalonSphere, SalonSpecialization), мастера (Master, MasterWork), чёрный список (SalonBlacklist), выходные/перерывы (MasterDayOff, MasterBreak) |
| **services** | Услуги (Service) |
| **appointments** | Записи (Appointment), слоты, журнал |
| **reviews**  | Отзывы (Review) |
| **analytics** | Финансы, статистика, отчёты (без своих моделей) |

## Зависимости между приложениями

```
accounts (User, UserProfile)
    ↑
salons (Salon, Master, ...)  ←  services (Service, FK → Salon)
    ↑                              ↑
appointments (Appointment, FK → Master, M2M → Service)
    ↑
reviews (Review, FK → Appointment)

analytics — только вьюхи, читает из appointments/salons/services
```

Рекомендуемый порядок миграции: **accounts → salons → services → appointments → reviews → analytics**.

---

## Этап 1: accounts — ✅ выполнено

**Перенесено:**
- Модель `UserProfile` в `accounts/models.py` с `db_table='bookings_userprofile'`.
- Миграция `accounts/migrations/0001_initial.py`: только state (таблица не создаётся).
- Миграция `bookings/migrations/0025_remove_userprofile_state_only.py`: удаление модели только из state.
- Импорты обновлены: `bookings/views.py`, `bookings/admin.py`, `bookings/signals.py`, `bookings/forms.py`, `bookings/notifications.py` → `from accounts.models import UserProfile`.
- В админке: `UserProfile` зарегистрирован в `accounts.admin`.

**Осталось (по желанию):** вынести вьюхи `auth_telegram_callback`, `upload_avatar` и формы профиля в `accounts`.

---

## Этап 2: salons

**Перенести:**
- Модели: `SalonSphere`, `SalonSpecialization`, `Salon`, `SalonPhoto`, `SalonBlacklist`, `Master`, `MasterWork`, `MasterDayOff`, `MasterBreak`.
- Вьюхи: `home`, `salon_list_page`, `salon_detail`, `create_salon_step_*`, `my_salon_entry`, части кабинета (редактирование салона, мастера, галерея, чёрный список).
- Утилиты: всё, что касается только салонов/мастеров.

**Действия:**
1. Создать модели в `salons/models.py` в том же порядке (связи через FK на `settings.AUTH_USER_MODEL` и между собой). Для `Master.services` — пока FK на `'services.Service'` (строка), позже заменить на реальный импорт после переноса services.
2. Миграции: аналогично accounts — либо `db_table` на старые имена таблиц (`bookings_salon` и т.д.), либо поэтапное переименование таблиц и state.
3. Перенести вьюхи в `salons/views.py`, подключать в `salons/urls.py` и включить в корневой `urls.py`: `path('', include('salons.urls'))` и т.д.
4. В `bookings` оставить только то, что ещё не перенесено (appointments, части кабинета).

---

## Этап 3: services

**Перенести:**
- Модель `Service` (FK на `salons.Salon`).
- Логика добавления/редактирования услуг в кабинете (формы, вьюхи).

**Действия:**
1. В `services/models.py` объявить `Service` с `ForeignKey('salons.Salon', ...)`.
2. Миграции с учётом текущей таблицы `bookings_service`.
3. Обновить импорты в salons (Master.services → M2M к `services.Service`).

---

## Этап 4: appointments

**Перенести:**
- Модель `Appointment` (FK на `salons.Master`, `auth.User`, M2M к `services.Service`).
- Модели `MasterBreak`, `MasterDayOff` можно оставить в salons (привязаны к Master) или перенести в appointments — по желанию.
- Вьюхи: `book`, `book_online_start`, `create_appointment`, `api_master_slots`, журнал записей, редактирование/отмена/завершение записи, добавление записи из кабинета.

**Действия:**
1. Модели в `appointments/models.py`, ссылки на `salons.Master`, `services.Service`.
2. Перенос вьюх и URL.
3. Обновить импорты в reviews (Review → appointment из appointments).

---

## Этап 5: reviews

**Перенести:**
- Модель `Review` (OneToOne к `appointments.Appointment`).
- Вьюха отправки отзыва, модалка отзыва (или оставить вызов в том же месте, импортируя вьюху из reviews).

**Действия:**
1. Модель в `reviews/models.py` с `ForeignKey('appointments.Appointment', ...)`.
2. Миграции, обновление админки и импортов.

---

## Этап 6: analytics

**Перенести:**
- Вьюхи кабинета: финансы (`cabinet_finances`), статистика (`cabinet_stats`).
- Можно добавить отдельные отчёты, дашборды.

Модели не нужны — только чтение из `appointments`, `salons`, `services`.

---

## Общее

- **bookings** после миграции можно оставить как «роутер» (главная, кабинет-роутер, общие утилиты) или постепенно разнести оставшиеся вьюхи по приложениям и оставить в bookings только общие хелперы и `context_processors`.
- **Шаблоны**: можно оставить в общей папке `templates/` с подпапками `salons/`, `appointments/` и т.д. или перенести в `salons/templates/`, `appointments/templates/` (добавить в `TEMPLATES[0]['DIRS']` или использовать `APP_DIRS=True` и положить шаблоны в `app_name/templates/`).
- **Формы**: держать в том приложении, чьи модели они редактируют (например, `salons.forms`, `appointments.forms`).
- **Сигналы** (сжатие фото и т.д.): перенести в соответствующие приложения в `apps.py` (ready) и отдельные файлы `signals.py`.
- **Утилиты** (`utils.py`, `image_utils.py`): общие оставить в `bookings` или вынести в отдельный пакет `core`; специфичные — по приложениям.

После каждого этапа: запускать тесты (если есть), проверять главную, запись, кабинет, админку.
