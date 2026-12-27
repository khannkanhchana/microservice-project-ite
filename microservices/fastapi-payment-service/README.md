# ISTAD Payment Service

One FastAPI service that accepts Bakong KHQR and Stripe payments for the ISTAD platform, plus the shop website in [`../shop-web`](../shop-web).

```
Browser ── shop-web :3000 ─┬─ login ───────── iam-service :9000
                           ├─ products ────── product-service :8085
                           └─ orders, pay ─── payment-service :8000 ─┬─ order-service :9094 (X-Internal-Key)
                                                                     ├─ customer-service :9091 (X-Internal-Key)
                                                                     ├─ iam-service :9000 (keys, user info)
                                                                     ├─ PostgreSQL :5544
                                                                     ├─ Bakong Open API
Stripe ── signed webhook ──────────────────── payment-service        └─ Stripe API
```

| Folder | Purpose |
|---|---|
| `app/routers/` | HTTP endpoints |
| `app/schemas/` | Pydantic requests and responses |
| `app/services/` | KHQR encoder (`khqr_service.py`), hand-written CRC-16 and MD5 (`checksums.py`), payment checks, checkout |
| `app/clients/` | `bakong_client.py`, `stripe_client.py`, `order_client.py`, `customer_client.py` |
| `app/repositories/`, `app/models/` | PostgreSQL |

The Java `payment-service` handles customer credit and is not used here.

## Setup

You need Docker Desktop, Java 25 (Gradle downloads it) and the Stripe CLI. Run commands from the repository root in PowerShell.

1. Start the platform's own infrastructure. Gradle resolves dependencies through Nexus.

   ```powershell
   docker network create ite-net   # first time only
   docker compose -f deployment/postgres/docker-compose.yaml up -d
   docker compose -f deployment/nexus/docker-compose.yaml up -d
   ```

2. Create the settings. Put the same `ORDER_INTERNAL_KEY` in the root `.env` and in this folder's `.env`.

   ```powershell
   Copy-Item microservices/fastapi-payment-service/.env.example microservices/fastapi-payment-service/.env
   python -c "import secrets; print(secrets.token_urlsafe(32))"   # one value per key
   ```

   The root `.env` also needs the database of customer-service. Copy the password from the order-service settings.

   ```
   ORDER_INTERNAL_KEY=<same value in both files>
   CUSTOMER_DB_URL=r2dbc:postgresql://localhost:9543/db_customer
   CUSTOMER_DB_USERNAME=iteuser
   CUSTOMER_DB_PASSWORD=
   ```

3. Build and start the four Java services. Each opens its own minimized window. Close a window to stop that service. The script waits until all are ready. If one fails, it shows the cause and the log file.

   ```powershell
   ./gradlew -p microservices :product-service:product-service-main:bootJar :order-service:order-service-main:bootJar :customer-service:customer-service-main:bootJar :iam-service:iam-main:classes
   powershell -ExecutionPolicy Bypass -File microservices/fastapi-payment-service/start-services.ps1
   ```

   They need about 1.5 GB of free memory. Nexus can be stopped after the build. Kafka is optional: without it, customer-service saves the profile and logs that the event was not sent.

   If iam-service stops with a Liquibase checksum error, `db_oauth2` was migrated by a newer branch. Use a separate database instead of clearing the checksums:

   ```powershell
   docker exec ite-postgres psql -U iteuser -d postgres -c "CREATE DATABASE db_oauth2_a08"
   powershell -ExecutionPolicy Bypass -File microservices/fastapi-payment-service/start-services.ps1 -IamDatabase db_oauth2_a08
   ```

4. Start the payment service, its database and the website.

   ```powershell
   docker compose -f microservices/fastapi-payment-service/docker-compose.yml up -d --build
   ```

5. Forward Stripe events, copy the printed `whsec_...` into `STRIPE_WEBHOOK_SECRET`, and repeat step 4.

   ```powershell
   stripe listen --events checkout.session.completed,checkout.session.expired,checkout.session.async_payment_succeeded,checkout.session.async_payment_failed --forward-to localhost:8000/api/v1/webhooks/stripe
   ```

Open <http://localhost:3000>. API docs are at <http://localhost:8000/docs>.

Tests: `uv run pytest` in this folder (SQLite). To run them on PostgreSQL, set `TEST_DATABASE_URL` to a database whose name ends in `_test`. The tests erase it. Website development: `npm install` and `npm run dev` in `../shop-web`, after stopping the `shop-web` container because both use port 3000.

## Example requests

`$TOKEN` is the customer's access token from iam-service.

```bash
# My profile. Name and email come from iam-service; the phone number is asked once and saved in customer-service.
curl localhost:8000/api/v1/shop/profile -H "Authorization: Bearer $TOKEN"
curl -X POST localhost:8000/api/v1/shop/profile -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"phone_number":"012345678"}'

# Place an order. The price comes from product-service, not from the request.
curl -X POST localhost:8000/api/v1/shop/orders -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"street":"1 St","postal_code":"12000","city":"Phnom Penh","items":[{"product_id":"<uuid>","name":"MacBook","quantity":1}]}'

# Pay with Bakong: returns the QR, amount and remaining time
curl -X POST localhost:8000/api/v1/checkout/orders/<order_id>/bakong -H "Authorization: Bearer $TOKEN"

# Pay with Stripe: ui_mode is elements, form, embedded_page or hosted_page
curl -X POST localhost:8000/api/v1/checkout/orders/<order_id>/stripe -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"ui_mode":"elements"}'

# Watch the payment
curl localhost:8000/api/v1/checkout/payments/<payment_id> -H "Authorization: Bearer $TOKEN"

# Merchant tools: today's Bakong usage, and one MD5 list check for all due payments
curl localhost:8000/api/v1/bakong/usage -H "X-API-Key: $API_KEY"
curl -X POST localhost:8000/api/v1/payments/verify-pending -H "X-API-Key: $API_KEY"
```

| Status | Meaning |
|---|---|
| 400 | Webhook signature or payload is invalid |
| 401 | Login or key is missing or invalid |
| 404 | Unknown order or payment, or it belongs to another customer |
| 409 | Order already paid, or the transaction does not match |
| 422 | Invalid request |
| 429 | Today's Bakong limit is used up |
| 502, 503, 504 | Bakong, Stripe or order-service failed, is unavailable or timed out |

## How a payment is confirmed

**Bakong.** The service asks NBC for the QR's MD5 and marks the payment as paid only if receiver, currency and amount all match. The website may poll every 3 seconds, but NBC is asked only after 10, 20, 40, 80 seconds and so on. Every request is counted in PostgreSQL and stops at 100 per day. A background job checks due payments with one MD5 list request, so closing the page does not lose a payment. An HTTP 401 renews the token and resends the request once. See [API.md](API.md) for the Bakong operations.

**Stripe.** Only the signed webhook marks a payment as paid, after comparing session, amount and currency. The result page shows "Confirming your payment" until then, because anyone can open that address.

**One order, one payment.** Choosing another method or paying the QR closes the open Stripe page, and choosing a card first checks the QR. A QR cannot be withdrawn from a bank app, so a customer could still pay it after paying by card.

**Order.** The service then calls order-service, and retries in the background if it is down. If a customer pays twice, or pays a cancelled order, the row gets `needs_review = true` and must be refunded by a person.

Each row in `payments` stores order, customer, amount, currency, method, status (`state`) and transaction reference (`tx`).

## Stripe UI modes

| | `hosted_page` | `embedded_page` | `form` | `elements` |
|---|---|---|---|---|
| Who hosts the page | Stripe, on its own address | Your page, with Stripe's full checkout in a frame | Your page, with Stripe's form in a frame | Your page. Only the payment fields are Stripe frames |
| Customer leaves the site | Yes | No, except for some payment methods | No, except for some payment methods | No, except for some payment methods |
| Customization | Logo and colors in the Dashboard | Logo and colors in the Dashboard | Colors, fonts, borders and spacing. Fixed layout | Full layout, plus detailed styling of the fields |
| Work needed | Least | Little | Medium | Most |
| Use it when | You want the fastest and simplest start | You want Stripe's complete page without a redirect | You want a ready form that matches your colors | You need your own checkout, for example with Bakong next to cards |

The final checkout uses `elements`. Open the others from "Compare Stripe UI modes" on the checkout page, or add `?mode=form` to its address. Stripe's type definitions mark the `form` SDK as requiring beta access, but it worked in a normal sandbox account.

## Test cards

Use any future expiry date, any CVC and any postal code. `stripe listen` must be running, otherwise the page stays on "Confirming your payment".

| Card | Expected result |
|---|---|
| 4242 4242 4242 4242 | Paid. The order becomes PAID after the webhook |
| 4000 0000 0000 0002 | Declined. The error appears and the customer can try again |
| 4000 0025 0000 3155 | Asks for authentication. Complete it to pay, or fail it to see the error |

## Before real payments

- A real bank app can only be confirmed with `BAKONG_ENVIRONMENT=production`, a production token and your real account. Change `BAKONG_ENVIRONMENT` only together with the token.
- Bakong's reset time for the daily limit is not documented. This service assumes midnight in Cambodia.
- Keep one worker, because the renewed Bakong token lives in memory.
- Use HTTPS, database migrations and live Stripe keys (`STRIPE_ALLOW_LIVE_MODE=true`) deliberately.
