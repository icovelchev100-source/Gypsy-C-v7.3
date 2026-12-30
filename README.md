# Cloudflare Worker клиент

Python клиент и тестов скрипт за интеграция със Cloudflare Worker на `https://github-webhook-receiver.icovelchev100.workers.dev`.

## Изисквания

- Python 3.10 или по-нова версия.
- Не са нужни външни Python пакети.
- Клиентът е предназначен за доверен сървърен код. Не го вграждай директно в браузърно или мобилно приложение.

## Настройка

Задай следните променливи в server-side secret manager-а на приложението:

- `GEMINI_PROXY_SECRET` — задължителен за `POST /gemini`.
- `WEBHOOK_SECRET` — нужен само ако приложението умишлено изпраща подписано събитие към `POST /github`.
- `CLOUDFLARE_WORKER_BASE_URL` — незадължителен; по подразбиране се използва адресът на Worker-а по-горе.

Не записвай истински ключове в кода, `.env` файл в git или клиентското приложение.

## Използване

```python
from cloudflare_worker_client import CloudflareWorkerClient

client = CloudflareWorkerClient()
result = client.ask_gemini("Reply exactly: integration works")
print(result["text"])
```

`ask_gemini()` изпраща заявка към `/gemini` с Bearer авторизация и връща JSON отговор от Worker-а. Приема prompt с дължина от 1 до 10 000 знака.

`send_github_event()` създава HMAC-SHA256 подпис и изпраща събитие към `/github`. Успешната заявка записва ред в production D1 (`webhook_deliveries`), затова използвай този метод само когато действително искаш събитието да бъде записано. За обикновени GitHub webhooks конфигурирай GitHub да изпраща директно към Worker-а.

## Стартиране на терминалната агентура

`gemini_worker_agent.py` е малко server-side CLI приложение върху клиента. Задай `GEMINI_PROXY_SECRET` в environment или secret manager-а на средата, след което стартирай интерактивен разговор:

```bash
python3 gemini_worker_agent.py
```

За еднократна заявка:

```bash
python3 gemini_worker_agent.py "Обясни накратко какво прави Cloudflare Worker."
```

В интерактивен режим `/reset` изчиства разговора, а `/exit` приключва. Историята се пази само в RAM за текущото изпълнение и не се записва във файл. Всяко изпратено съобщение прави реална заявка към Gemini и може да използва API квота.

Пусни unit тестовете без мрежа с:

```bash
python3 -m unittest -v test_gemini_worker_agent
```

## Безопасна проверка на endpoint-ите

```bash
python3 test_cloudflare_worker_endpoints.py --secret-file /път/до/защитен/gemini_proxy_secret.txt
```

Или задайте `GEMINI_PROXY_SECRET` през средата/secret manager-а и изпълнете:

```bash
python3 test_cloudflare_worker_endpoints.py
```

Тестовият скрипт прави **една реална заявка към Gemini** (може да използва API квота/да е таксируема) и проверява отрицателните сценарии за `/github`. Той умишлено не изпраща валиден webhook, защото това би добавило запис в D1. Не включвай ключовете в аргументите на командния ред и не ги commit-вай.
