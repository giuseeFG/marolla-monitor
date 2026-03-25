# Iscrizione al Marolla Monitor

Ciao Flavio,

per ricevere le notifiche quando il dottor Marolla diventa disponibile (o meno) sul portale Salute Lazio:

1. **Scrivi al bot** su Telegram "Marolla Monitor - @marolla_monitor_bot" – messaggio tipo “ciao” o `/start`.
2. **Cerca @userinfobot** su Telegram, scrivigli qualcosa e copia il numero che ti dà come **Id**.
3. **Mandami quel numero** – ti aggiungo e da lì in poi ricevi gli avvisi (solo quando cambia lo stato, non a ogni controllo).

## Verifica se sei in lista (`/status`)

Dopo il deploy dello stack con **webhook** attivo, puoi scrivere al bot **`/status`** (o anche solo `status`).

- Se il tuo account è tra i `TELEGRAM_CHAT_ID` configurati su AWS, risponde che **sei tra i destinatari**.
- Se non lo sei, ti mostra il tuo **chat id** così puoi mandarlo a chi gestisce il bot.

Serve anche **`/start`** almeno una volta (Telegram non consegna i messaggi ai bot se non hai aperto la chat).

### Una tantum: collegare Telegram all’URL del webhook

Dopo `cloudformation deploy`, leggi l’output **`TelegramWebhookUrl`** (o da console: API Gateway → HTTP API → URL + `/prod/webhook`), poi:

```bash
curl -sS "https://api.telegram.org/bot<TOKEN_BOT>/setWebhook?url=<TelegramWebhookUrl>"
```

Controlla con:

```bash
curl -sS "https://api.telegram.org/bot<TOKEN_BOT>/getWebhookInfo"
```

Fine.
