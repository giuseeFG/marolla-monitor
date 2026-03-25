# 🏥 Marolla Monitor — Salute Lazio

Automazione AWS che controlla periodicamente la disponibilità di un pediatra sul portale [salutelazio.it](https://www.salutelazio.it/ricerca-medici) e invia notifiche Telegram quando lo stato cambia da "Non assegnabile" a "Assegnazione libera".

## 🎯 Come funziona

```
EventBridge (ogni N minuti) → Lambda (Docker + Playwright) → Telegram Bot API
```

La Lambda:
1. 🌐 Apre https://www.salutelazio.it/ricerca-medici
2. 🔍 Seleziona il tipo medico (Pediatra/Medicina Generale) 
3. 📝 Inserisce il cognome del medico
4. 🔎 Avvia la ricerca e attende il rendering JavaScript
5. 📊 Legge la colonna "Assegnabilità" dai risultati
6. 📱 Se lo stato è cambiato → invia notifica Telegram
7. 💾 Salva il nuovo stato per il prossimo controllo

## 📋 Prerequisiti

- **Account AWS** con accesso programmatico configurato
- **AWS CLI** installato e configurato (`aws configure`)
- **Docker** installato e in esecuzione
- **Bot Telegram** (vedi sezione dedicata qui sotto)

## 🤖 Creare il bot Telegram

### 1. Crea il bot con BotFather

1. Apri Telegram e cerca `@BotFather`
2. Invia `/start` e poi `/newbot`
3. Scegli un nome per il bot (es. "Marolla Monitor")
4. Scegli un username (es. "marolla_monitor_bot")
5. **Salva il token** che ti viene dato (formato: `123456789:ABCdefGHIjklMNOpqrSTUVwxyz`)

### 2. Ottieni il tuo Chat ID

1. Invia un messaggio qualsiasi al tuo bot
2. Apri questa URL nel browser sostituendo `YOUR_BOT_TOKEN`:
   ```
   https://api.telegram.org/botYOUR_BOT_TOKEN/getUpdates
   ```
3. Cerca il campo `"id"` dentro `"chat"` (es. `123456789`)
4. **Salva questo numero** come tuo Chat ID

Esempio di risposta:
```json
{
  "result": [
    {
      "message": {
        "chat": {
          "id": 123456789,
          "first_name": "Giuseppe"
        }
      }
    }
  ]
}
```

### Verifica se sei in lista: `/status`

Dopo il deploy dello stack, l’output CloudFormation **`TelegramWebhookUrl`** è l’endpoint HTTPS da registrare su Telegram con **`setWebhook`** (istruzioni in `GUIDA_ISCRIZIONE.md`). Poi, in chat col bot, **`/status`** risponde se il tuo `chat_id` è tra quelli in `TELEGRAM_CHAT_ID` (stessa lista degli alert). Comandi anche: `/start`, `/help`.

## 🚀 Quick Start

### 1. Configura il deployment

Modifica le prime righe di `deploy.sh`:

```bash
# Configurazione Telegram
TELEGRAM_BOT_TOKEN="1234567890:ABCdefGHIjklMNOpqrSTUVwxyz"  # Dal BotFather
TELEGRAM_CHAT_ID="123456789"                                 # Oppure "id1,id2" per più destinatari

# Configurazione medico
DOCTOR_SURNAME="MAROLLA"  # Cognome del medico
DOCTOR_TYPE="PLS"         # PLS=Pediatra, MMG=Medicina Generale

# Configurazione controlli
CHECK_INTERVAL=15         # Controllo ogni 15 minuti
```

### 2. Deploy su AWS

```bash
chmod +x deploy.sh
./deploy.sh
```

Il script:
- ✅ Crea il repository ECR
- 🐳 Fa build e push dell'immagine Docker
- ☁️ Deploya lo stack CloudFormation
- 🧪 Testa la connessione Telegram (opzionale)

### 3. Testa manualmente

```bash
# Testa la Lambda
aws lambda invoke --function-name marolla-monitor-monitor --region eu-south-1 response.json
cat response.json

# Guarda i log
aws logs tail /aws/lambda/marolla-monitor-monitor --region eu-south-1 --follow
```

## 🔧 Personalizzazione

### Cambiare medico monitorato

Modifica `deploy.sh` e rideploya:
```bash
DOCTOR_SURNAME="ROSSI"
DOCTOR_TYPE="MMG"  # Medicina Generale
./deploy.sh
```

### Modificare frequenza controlli

```bash
CHECK_INTERVAL=30  # Ogni 30 minuti invece di 15
./deploy.sh
```

### Monitorare più medici

Crea stack separati con nomi diversi:
```bash
# Nel deploy.sh
STACK_NAME="monitor-pediatra"
DOCTOR_SURNAME="MAROLLA"

# Poi
STACK_NAME="monitor-medico"  
DOCTOR_SURNAME="ROSSI"
```

## 📊 Monitoraggio e Debug

### Log CloudWatch
```bash
aws logs tail /aws/lambda/marolla-monitor-monitor --region eu-south-1 --follow
```

### Stato attuale salvato
```bash
aws ssm get-parameter --name /marolla-monitor/last-status --region eu-south-1
```

### Test connessione Telegram
```bash
curl -X POST "https://api.telegram.org/bot<YOUR_TOKEN>/sendMessage" \
  -d "chat_id=<YOUR_CHAT_ID>" \
  -d "text=Test messaggio"
```

### Trigger manuale
```bash
aws lambda invoke --function-name marolla-monitor-monitor --region eu-south-1 response.json
```

## 💰 Costi stimati

| Servizio | Utilizzo | Costo mensile |
|----------|----------|---------------|
| Lambda | 2880 esecuzioni/mese (ogni 15 min) | ~$0.50 |
| CloudWatch Logs | 30 giorni retention | ~$0.10 |
| ECR | Storage immagine Docker | ~$0.10 |
| SSM Parameter | 1 parametro | Gratuito |
| EventBridge | 2880 eventi/mese | Gratuito |
| **Totale** | | **~$0.70/mese** |

*Telegram è completamente gratuito.*

## 🔧 Troubleshooting

### ❌ "Variabili d'ambiente mancanti"
Controlla di aver configurato correttamente `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` in `deploy.sh`.

### ❌ "Timeout nel caricamento risultati"
Il sito salutelazio.it può essere lento. La Lambda ha timeout di 120 secondi, ma se persiste:
- Aumenta il timeout in `cloudformation.yaml` (proprietà `Timeout`)
- Controlla i log per errori di rete

### ❌ "Stato di assegnabilità non trovato"
Il sito potrebbe aver cambiato struttura HTML. Controlla lo screenshot in `/tmp/screenshot.png` nei log della Lambda.

### ❌ Notifiche Telegram non arrivano
1. Verifica che il bot token sia corretto
2. Assicurati di aver avviato una conversazione con il bot
3. Controlla che il chat_id sia quello giusto
4. Testa manualmente l'invio con curl

### ❌ "Stack deployment failed"
Controlla CloudFormation console per dettagli. Errori comuni:
- Regione sbagliata (deve essere `eu-south-1`)
- Permessi IAM insufficienti
- Nome stack già esistente

### ❌ Docker build fallisce
Assicurati di aver Docker in esecuzione:
```bash
docker ps
```

## 🧹 Cleanup

### Elimina tutto
```bash
# Elimina lo stack CloudFormation
aws cloudformation delete-stack --stack-name marolla-monitor --region eu-south-1

# Aspetta completamento
aws cloudformation wait stack-delete-complete --stack-name marolla-monitor --region eu-south-1

# Elimina repository ECR (opzionale)
aws ecr delete-repository --repository-name marolla-monitor --region eu-south-1 --force

# Elimina immagine Docker locale
docker rmi marolla-monitor:latest
```

### Disabilita solo i controlli
```bash
# Disabilita la regola EventBridge
aws events disable-rule --name marolla-monitor-schedule --region eu-south-1
```

## 📁 Struttura progetto

```
marolla-monitor/
├── lambda_playwright.py     # Lambda principale con Playwright
├── lambda_function.py       # Versione fallback (non usa browser)
├── Dockerfile              # Container image per Lambda
├── requirements.txt         # Dipendenze Python
├── cloudformation.yaml     # Infrastruttura AWS
├── deploy.sh               # Script di deployment
└── README.md               # Questo file
```

## 🔒 Sicurezza

- ✅ Bot token salvato come parametro NoEcho (non visibile in console)
- ✅ Permessi IAM minimi necessari
- ✅ Dead Letter Queue per errori
- ✅ Log retention limitata (30 giorni)
- ✅ Nessun segreto committato nel codice

## 🤝 Contributi

Idee per miglioramenti:
- [ ] Support per altri portali sanitari regionali
- [ ] Notifiche multiple (email, SMS, Discord)
- [ ] Dashboard web per monitoraggio
- [ ] Storico cambiamenti stato
- [ ] Alert per downtime del sito

## 📄 Licenza

Progetto libero per uso personale. Non affiliato con Regione Lazio.

---

**🏥 Disclaimer**: Questo tool è solo per uso informativo. Verificare sempre le informazioni direttamente sul portale ufficiale Salute Lazio.