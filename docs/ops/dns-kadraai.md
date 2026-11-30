# DNS для kadraai.com (0.4)

Регистратор: Majordomo. Домен покупает владелец.

Пока нет IP машины из инвентаризации 0.1 — ниже шаблон. После 0.1 агент подставит фактический IPv4/IPv6.

## Записи (шаблон)

| Тип | Имя | Значение | TTL |
|---|---|---|---|
| A | `@` | `<IPv4 ВМ Yandex Cloud>` | 300 |
| A | `www` | `<IPv4>` или CNAME → `@` | 300 |
| A | `stage` | `<тот же IPv4>` | 300 |
| AAAA | `@` / `www` / `stage` | `<IPv6, если есть>` | 300 |

## Почта (после выбора Postbox / Unisender)

| Тип | Имя | Значение |
|---|---|---|
| TXT | `@` | `v=spf1 <include провайдера> -all` |
| TXT | `<selector>._domainkey` | DKIM из кабинета почты |
| TXT | `_dmarc` | `v=DMARC1; p=none; rua=mailto:<почта владельца>` |

## Проверка после публикации

```bash
dig +short A kadraai.com
dig +short A stage.kadraai.com
dig +short TXT kadraai.com
```

HTTPS: Let's Encrypt на общем reverse proxy («Резюмейк» не переписывать — только новый vhost).
