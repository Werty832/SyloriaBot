# Syloria: модель данных PostgreSQL

## Общие правила

Все принадлежащие клиенту строки содержат `user_id` и изолируются в запросах по нему. Внешние ключи для клиентских объектов составные (`user_id`, `id`), чтобы ограничение БД также запрещало межпользовательские связи. Для всех таблиц — `created_at timestamptz`; время хранить в UTC. Telegram ID хранить как `bigint` (не `integer`). Тела сообщений и метаданные разных типов нормализовать в общие колонки плюс `jsonb` с типизированным исходным фрагментом; не считать JSON схемой без валидации.

| Таблица | Назначение, поля и типы | Ключи, индексы и уникальность |
|---|---|---|
| `users` | Владелец данных: `id uuid`, `telegram_user_id bigint`, `created_at`, `blocked_at timestamptz null`, `deleted_at timestamptz null` | PK `id`; UNIQUE `telegram_user_id`; индекс по `created_at` |
| `business_connections` | `id uuid`, `user_id uuid`, `telegram_connection_id text`, `is_enabled bool`, `rights jsonb`, `connected_at timestamptz`, `updated_at timestamptz`, `trial_started_at timestamptz`, `trial_ends_at timestamptz` | PK `id`; FK `user_id→users`; UNIQUE (`user_id`,`id`), UNIQUE (`telegram_connection_id`); индекс (`user_id`,`is_enabled`) |
| `chats` | `id uuid`, `user_id uuid`, `business_connection_id uuid`, `telegram_chat_id bigint`, `type text`, `title text null`, `username text null`, `last_seen_at timestamptz` | PK `id`; составной FK к `business_connections`; UNIQUE (`user_id`,`business_connection_id`,`telegram_chat_id`); индекс (`user_id`,`telegram_chat_id`) |
| `messages` | Текущая проекция: `id uuid`, `user_id uuid`, `chat_id uuid`, `telegram_message_id bigint`, `date timestamptz`, `sender jsonb`, `content_type text`, `text text null`, `caption text null`, `entities jsonb`, `payload jsonb`, `is_deleted bool`, `updated_at timestamptz` | PK `id`; составной FK к `chats`; UNIQUE (`user_id`,`chat_id`,`telegram_message_id`); индексы (`user_id`,`chat_id`,`date` DESC), при необходимости полнотекстовый GIN по содержимому |
| `message_versions` | Неизменяемый снимок: `id uuid`, `user_id uuid`, `message_id uuid`, `version_no int`, `observed_at timestamptz`, `source_event_id uuid null`, `snapshot jsonb` | PK `id`; составной FK к `messages`; UNIQUE (`user_id`,`message_id`,`version_no`); индекс (`user_id`,`message_id`,`observed_at`) |
| `message_attachments` | `id uuid`, `user_id uuid`, `message_id uuid`, `kind text`, `telegram_file_id text null`, `telegram_file_unique_id text null`, `object_key text null`, `mime_type text null`, `file_size bigint null`, `metadata jsonb` | PK `id`; составной FK; индексы по (`user_id`,`message_id`), `telegram_file_unique_id`; не использовать file_unique_id как URL/ключ скачивания |
| `deleted_messages` | Полученное уведомление: `id uuid`, `user_id uuid`, `business_connection_id uuid`, `chat_id uuid`, `telegram_message_id bigint`, `event_id uuid`, `deleted_at timestamptz`, `matched_message_id uuid null` | PK `id`; составные FK к connection/chat/message; UNIQUE (`user_id`,`event_id`,`telegram_message_id`); индекс (`user_id`,`deleted_at`) |
| `subscriptions` | `id uuid`, `user_id uuid`, `plan text`, `status text`, `started_at timestamptz`, `ends_at timestamptz null`, `provider text null`, `provider_reference text null`, `created_at` | PK; FK к users; индекс (`user_id`,`status`,`ends_at`); UNIQUE (`provider`,`provider_reference`) при непустом reference. Trial может фиксироваться здесь либо в connection, но источник истины должен быть один |
| `access_grants` | Ручные/системные права: `id uuid`, `user_id uuid`, `scope text`, `starts_at timestamptz`, `ends_at timestamptz null`, `revoked_at timestamptz null`, `granted_by_admin_id uuid null`, `reason text` | PK; FK к users и admin_users; индексы (`user_id`,`scope`,`ends_at`), (`revoked_at`) |
| `admin_users` | `id uuid`, `login text`, `password_hash text`, `role text`, `is_active bool`, `created_at`, `last_login_at timestamptz null` | PK; UNIQUE по нормализованному `login`; пароль только в стойком адаптивном хеше (Argon2id/bcrypt) |
| `admin_audit_logs` | `id uuid`, `admin_user_id uuid null`, `action text`, `target_user_id uuid null`, `request_id text`, `created_at`, `details jsonb` | PK; FK на admin/users; индексы (`created_at`), (`target_user_id`,`created_at`); append-only для прикладной роли |
| `processing_events` | Inbox/дедупликация: `id uuid`, `telegram_update_id bigint`, `user_id uuid null`, `business_connection_id uuid null`, `event_type text`, `received_at timestamptz`, `status text`, `attempts int`, `processed_at timestamptz null`, `last_error text null` | PK; UNIQUE `telegram_update_id`; индекс (`status`,`received_at`); ошибка очищается/редактируется для исключения личных данных |

## Связи и согласованность

Пользователь владеет подключениями, те — чатами, а сообщения принадлежат чату. Версии и вложения относятся к сообщениям. Удалённое событие ссылается на прежнюю запись, если она найдена; если сообщения не было в архиве, сохраняется только факт/идентификатор из Telegram update. Уведомление удаления само по себе не содержит содержимое удалённого сообщения.

Сохранение сообщения, версии, вложений и отметки обработки update выполняется в одной транзакции. Версии добавляются только при фактически отличающемся снимке; уникальный номер версии выдаётся атомарно. Удаление должно быть идемпотентным. В webhook можно получить повторные Updates, поэтому Telegram update ID — ключ дедупликации.

## Изоляция, удаление и масштабирование

Каждый репозиторий принимает `user_id` из проверенного контекста, а не из произвольного параметра клиента. Для дополнительной защиты рассмотреть PostgreSQL Row Level Security и транзакционные `SET LOCAL` переменные, не подменяя ими проверки приложения. Все FK между клиентскими сущностями включают `user_id`; индексы начинаются с `user_id` для типичных запросов.

Удаление аккаунта должно каскадно удалять сообщения, версии, метаданные вложений, ключи/объекты медиа и идентификаторы подключения. Для объектов хранения нужен отдельный надежный процесс удаления и подтверждение завершения. Сроки хранения архивов и резервных копий должны быть согласованы с владельцем. Для больших объёмов рассмотреть партиционирование истории по времени после измерения нагрузки; преждевременно не усложнять схему.
