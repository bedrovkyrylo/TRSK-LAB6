# Expense Tracker: спостережуваність

Лабораторна робота №6: OpenTelemetry для двох мікросервісів. Трасування (Jaeger), метрики (Prometheus), дашборд Grafana та JSON-логи з `trace_id`.

## Запуск через Docker Compose

Потрібні Git, Docker і Docker Compose.

1. Клонувати репозиторій:

   ```bash
   git clone https://github.com/bedrovkyrylo/TRSK-LAB6.git
   cd TRSK-LAB6
   ```

2. Запустити весь стек (міграції застосовуються автоматично):

   ```bash
   docker compose up --build
   ```

3. Створити адміністратора (в іншому терміналі):

   ```bash
   docker compose exec user-service flask --app app.views create-admin --name admin --password AdminPass123
   ```

4. Згенерувати трафік:

   ```bash
   curl -X POST http://localhost:8081/register -H "Content-Type: application/json" -d '{"name": "ivan", "password": "StrongPass123"}'
   curl -X POST http://localhost:8081/login -H "Content-Type: application/json" -d '{"name": "ivan", "password": "StrongPass123"}'
   curl http://localhost:8080/category -H "Authorization: Bearer <access_token>"
   ```

5. Зупинити (`-v` видаляє дані баз):

   ```bash
   docker compose down
   ```

## Адреси

- Expense Service: http://localhost:8080
- User Service: http://localhost:8081 (gRPC на порту 50051)
- Jaeger: http://localhost:16686
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (логін `admin`, пароль `admin`)

## Як це працює

Обидва сервіси надсилають трасування й метрики в OpenTelemetry Collector (порт 4317). Колектор передає трасування в Jaeger, а метрики віддає Prometheus на порту 8889. Grafana бере дані з Prometheus.

## Трасування

Створюються spans для HTTP-запитів, SQL-запитів, gRPC-викликів і кожного методу JSON-RPC. Контекст передається за стандартом W3C Trace Context: у metadata gRPC-виклику Expense Service додає `traceparent`, а User Service продовжує той самий trace. Тому в Jaeger запит із двох сервісів це одне дерево.

Подивитися: у Jaeger вибрати сервіс `expense-service` і натиснути **Find Traces**.

## Метрики

- `app_http_requests_total` і `app_http_request_duration_seconds`: HTTP-запити та їхня тривалість
- `user_registrations_total`, `user_logins_total`, `user_token_validations_total`, `user_role_changes_total`: події User Service
- `expense_records_created_total`, `expense_records_deleted_total`, `expense_record_amount`: записи та їхні суми
- `expense_categories_created_total`, `expense_jsonrpc_requests_total`: категорії та виклики JSON-RPC
- `expense_user_service_call_duration_seconds`: тривалість gRPC-викликів до User Service

Лічильники це Counter, а тривалості й суми це Histogram. Сервіси розрізняє мітка `service_name`.

## Дашборд Grafana

Дашборд `Expense Tracker Observability` (17 панелей) лежить у `monitoring/grafana/dashboards/expense_dashboard.json` і завантажується автоматично (Grafana Provisioning): джерела даних описані в `monitoring/grafana/provisioning/datasources/`, шлях до дашбордів у `monitoring/grafana/provisioning/dashboards/dashboards.yaml`, а папки змонтовані в `docker-compose.yaml`.

Відкрити: http://localhost:3000/d/expense-observability

## JSON-логи

Кожен рядок логу це JSON, у якому автоматично підставляються `trace_id` і `span_id`:

```json
{"timestamp": "2026-12-04T10:15:42.123+00:00", "level": "INFO", "service": "expense-service", "logger": "app.services", "message": "record created", "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736", "span_id": "00f067aa0ba902b7", "record_id": 1, "actor_id": 2}
```

Логи обох сервісів одного запиту можна знайти за `trace_id` із Jaeger:

```bash
docker compose logs --no-log-prefix user-service expense-service | grep <trace_id>
```

## API

- User Service: `POST /register`, `POST /login`, `GET /users`, `GET /user/<id>`, `DELETE /user/<id>`, `PATCH /user/<id>/role`
- Expense Service: `/category`, `/category/global`, `/record`, `/record/<id>`, `POST /rpc` (JSON-RPC 2.0)
- gRPC: `ValidateToken` і `GetUser` (контракт у `proto/auth.proto`)

Ролі `user`, `auditor` і `admin` працюють так само, як у лабораторній №5.

## Автотести

```bash
docker compose up -d user-db expense-db
python3 -m venv .venv
source .venv/bin/activate
pip install -r user_service/requirements.txt -r requirements-dev.txt
(cd user_service && pytest -v)
(cd expense_service && pytest -v)
```

Колектор і Jaeger для тестів не потрібні. У GitHub Actions тести запускаються автоматично, а ще перевіряються конфігурації колектора, Prometheus і Grafana.

## Bruno

Колекція запитів лежить у `bruno_collection/`: відкрити в Bruno через **Open Collection** і вибрати середовище `local`.
