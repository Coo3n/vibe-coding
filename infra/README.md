# Упаковка и deployment recipe

Реальный VPS недоступен: деплой не выполнялся. Docker на текущем Mac не установлен;
локальная проверка Docker-сборки не заявляется. CI конфигурация поставляется, но
успешный GitHub Actions run не заявляется до фактического запуска.

Node 22 Alpine, непривилегированный пользователь, healthcheck, `restart: unless-stopped`.
API обязан слушать `HOST=0.0.0.0` внутри контейнера; снаружи порт доступен только на
loopback сервера. Для TLS используется отдельный необязательный профиль Caddy.
Данные бронирований в памяти: после рестарта сбрасываются. Это demo, не production storage.
Публичная demo-инсталляция не имеет аутентификации: ограничьте доступ firewall/VPN;
для реальной эксплуатации нужны auth и постоянное хранилище.

## На сервере

Нужны Docker Engine + Compose v2, checkout в `/opt/mayak`. Создайте `/etc/mayak.env`
из `infra/mayak.env.example`, права `600`, владелец — deploy-пользователь.
Настоящие ключи только в этом серверном файле, вне git. Для live-провайдера:
`PROVIDER=openai`, `OPENAI_API_KEY`, опционально `OPENAI_BASE_URL`, `OPENAI_MODEL`.
Для default demo ключи не нужны.

Из корня checkout одна команда:

```bash
docker compose --env-file /etc/mayak.env -f infra/compose.yml up -d --build --wait
```

Проверка: `curl --fail http://127.0.0.1:8131/api/health`.
Для HTTPS задайте `MAYAK_DOMAIN`, A/AAAA DNS на VPS, откройте 80/443:

```bash
docker compose --env-file /etc/mayak.env -f infra/compose.yml --profile tls up -d --build --wait
```

Caddy хранит сертификаты в named volumes. Не используйте example.com как реальный домен.
Логи: `docker compose --env-file /etc/mayak.env -f infra/compose.yml logs --tail 100`.

## GitHub Actions

`.github/workflows/mayak.yml`: push main или manual → Node tests → arm64 simulator ZIP
на macOS. Деплой — manual с `deploy=true`; необязательный auto-deploy main включается
только repository variable `ENABLE_AUTO_DEPLOY=true` после настройки secrets.
Оба варианта ждут checks и используют environment `production`
(рекомендуется required approval). Secrets:

- `DEPLOY_HOST`, `DEPLOY_USER`
- `DEPLOY_SSH_KEY` — ключ deploy-пользователя с доступом к `/opt/mayak` и Docker
- `DEPLOY_KNOWN_HOSTS` — заранее проверенная строка known_hosts для VPS (не результат
  непроверенного ssh-keyscan во время CI). Включён StrictHostKeyChecking=yes.

CI передаёт checkout, исключает `.env` и `*.env`, не перезаписывает `/etc/mayak.env`,
пересобирает контейнер и проверяет health. Для rollback повторите workflow с нужного
проверенного commit. Отсутствие VPS / secrets не мешает test/package jobs.

## Необязательный hourly observer

`mayak-observe.service` + `mayak-observe.timer` — пример systemd, не установлен.
Нужны Node 22 на VPS (`/usr/bin/node`), пользователь `mayak` с чтением checkout
`/opt/mayak` и доступный локальный API. Скрипт `scripts/observe.mjs --once`
выводит summary в journal. Для необязательного threshold webhook используйте
серверный `/etc/mayak-observe.env` с `WEBHOOK_URL` и пороги, поддерживаемые скриптом;
без webhook ничего наружу отправлять не нужно. Файл с правами 600, вне git.

После проверки скрипта и настройки пользователя, вручную:

```bash
sudo cp infra/mayak-observe.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now mayak-observe.timer
journalctl -u mayak-observe.service --since today
```

Этот timer и webhook не запускались; VPS остаётся непроверенным.
