#!/bin/bash

# deploy.sh - Script di deployment per Marolla Monitor
set -e

# ==== CONFIGURAZIONE ====
# Modifica questi valori secondo le tue necessità

# Configurazione Telegram — non committare token reali.
# Opzione A: esporta prima dello script: TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... ./deploy.sh
# Opzione B: assegna qui sotto (solo in locale, mai in git)
TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-YOUR_BOT_TOKEN_HERE}"
TELEGRAM_CHAT_ID="${TELEGRAM_CHAT_ID:-YOUR_CHAT_ID_HERE}"

# Configurazione medico
DOCTOR_SURNAME="${DOCTOR_SURNAME:-MAROLLA}"
DOCTOR_TYPE="PLS"  # PLS=Pediatra, MMG=Medicina Generale

# Configurazione controlli
CHECK_INTERVAL=15  # minuti

# Configurazione AWS
AWS_REGION="eu-south-1"  # Milano
STACK_NAME="marolla-monitor"
ECR_REPO_NAME="marolla-monitor"

# ==== FINE CONFIGURAZIONE ====

echo "🚀 Marolla Monitor - Script di Deployment"
echo "========================================="

# Verifica prerequisiti
command -v aws >/dev/null 2>&1 || { echo "❌ AWS CLI non trovato. Installalo prima di continuare."; exit 1; }
command -v docker >/dev/null 2>&1 || { echo "❌ Docker non trovato. Installalo prima di continuare."; exit 1; }

# Verifica configurazione
if [ "$TELEGRAM_BOT_TOKEN" = "YOUR_BOT_TOKEN_HERE" ] || [ "$TELEGRAM_CHAT_ID" = "YOUR_CHAT_ID_HERE" ]; then
    echo "❌ Errore: Configura TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID in questo script"
    echo "   Vedi il README.md per le istruzioni su come ottenere questi valori"
    exit 1
fi

# Ottieni account ID AWS
echo "🔍 Verifica credenziali AWS..."
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
if [ $? -ne 0 ]; then
    echo "❌ Errore: Impossibile ottenere l'account ID AWS. Verifica le credenziali."
    exit 1
fi
echo "✅ Account AWS: $AWS_ACCOUNT_ID"
echo "✅ Regione: $AWS_REGION"

# Costruisci URI ECR
ECR_URI="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$ECR_REPO_NAME"

echo ""
echo "📋 Riepilogo configurazione:"
echo "   Medico: $DOCTOR_SURNAME ($DOCTOR_TYPE)"
echo "   Intervallo: $CHECK_INTERVAL minuti"
echo "   Stack: $STACK_NAME"
echo "   ECR: $ECR_URI"

read -p "Continua con il deployment? (y/N) " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Deployment annullato."
    exit 1
fi

# 1. Crea repository ECR se non esiste
echo ""
echo "📦 Controllo repository ECR..."
if ! aws ecr describe-repositories --repository-names $ECR_REPO_NAME --region $AWS_REGION >/dev/null 2>&1; then
    echo "Creazione repository ECR: $ECR_REPO_NAME"
    aws ecr create-repository --repository-name $ECR_REPO_NAME --region $AWS_REGION
    echo "✅ Repository ECR creato"
else
    echo "✅ Repository ECR già esistente"
fi

# 2. Login Docker su ECR
echo ""
echo "🔐 Login Docker su ECR..."
aws ecr get-login-password --region $AWS_REGION | docker login --username AWS --password-stdin $AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com
echo "✅ Login Docker completato"

# 3. Build e push immagine Docker (provenance/sbom disabilitati per compatibilità Lambda)
echo ""
echo "🏗️  Build e push immagine Docker su ECR..."
docker buildx build \
  --platform linux/amd64 \
  --provenance=false \
  --sbom=false \
  -t "$ECR_URI:latest" \
  --push \
  .
echo "✅ Build e push completati"

# 5. Deploy CloudFormation stack
echo ""
echo "☁️  Deployment stack CloudFormation..."

# Verifica se stack esiste
if aws cloudformation describe-stacks --stack-name $STACK_NAME --region $AWS_REGION >/dev/null 2>&1; then
    ACTION="update-stack"
    echo "Aggiornamento stack esistente: $STACK_NAME"
else
    ACTION="create-stack"
    echo "Creazione nuovo stack: $STACK_NAME"
fi

aws cloudformation $ACTION \
    --stack-name $STACK_NAME \
    --template-body file://cloudformation.yaml \
    --parameters \
        ParameterKey=TelegramBotToken,ParameterValue="$TELEGRAM_BOT_TOKEN" \
        ParameterKey=TelegramChatId,ParameterValue="$TELEGRAM_CHAT_ID" \
        ParameterKey=DoctorSurname,ParameterValue="$DOCTOR_SURNAME" \
        ParameterKey=DoctorType,ParameterValue="$DOCTOR_TYPE" \
        ParameterKey=CheckIntervalMinutes,ParameterValue="$CHECK_INTERVAL" \
        ParameterKey=ImageUri,ParameterValue="$ECR_URI:latest" \
    --capabilities CAPABILITY_NAMED_IAM \
    --region $AWS_REGION

echo "✅ Comando CloudFormation inviato"

# 6. Attendi completamento deployment
echo ""
echo "⏳ Attesa completamento deployment..."
aws cloudformation wait stack-${ACTION%-stack}-complete --stack-name $STACK_NAME --region $AWS_REGION

if [ $? -eq 0 ]; then
    echo "✅ Deployment completato con successo!"
else
    echo "❌ Errore durante il deployment. Controlla la console AWS CloudFormation."
    exit 1
fi

# 7. Ottieni informazioni dal stack
echo ""
echo "📊 Informazioni stack deployato:"
LAMBDA_FUNCTION_NAME=$(aws cloudformation describe-stacks \
    --stack-name $STACK_NAME \
    --region $AWS_REGION \
    --query 'Stacks[0].Outputs[?OutputKey==`LambdaFunctionName`].OutputValue' \
    --output text)

echo "   Lambda Function: $LAMBDA_FUNCTION_NAME"
echo "   Regione: $AWS_REGION"

# 8. Istruzioni post-deployment
echo ""
echo "🎉 Deployment completato!"
echo ""
echo "📝 Comandi utili:"
echo ""
echo "Test manuale della Lambda:"
echo "aws lambda invoke --function-name $LAMBDA_FUNCTION_NAME --region $AWS_REGION response.json && cat response.json"
echo ""
echo "Visualizza log:"
echo "aws logs tail /aws/lambda/$LAMBDA_FUNCTION_NAME --region $AWS_REGION --follow"
echo ""
echo "Controlla stato SSM:"
echo "aws ssm get-parameter --name /marolla-monitor/last-status --region $AWS_REGION"
echo ""
echo "Elimina stack:"
echo "aws cloudformation delete-stack --stack-name $STACK_NAME --region $AWS_REGION"
echo ""
echo "🔍 Monitoraggio:"
echo "   - I log della Lambda sono visibili in CloudWatch"
echo "   - EventBridge eseguirà un controllo ogni $CHECK_INTERVAL minuti"
echo "   - Le notifiche arriveranno su Telegram quando lo stato cambia"
echo ""
echo "💡 Suggerimento: Esegui un test manuale per verificare che tutto funzioni!"

# Test di connessione Telegram (opzionale)
echo ""
read -p "Vuoi testare la connessione Telegram? (y/N) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "🧪 Test connessione Telegram..."
    curl -s -X POST "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/sendMessage" \
        -d "chat_id=$TELEGRAM_CHAT_ID" \
        -d "text=🧪 Test Marolla Monitor - Deployment completato con successo!" \
        -d "parse_mode=HTML" > /tmp/telegram_test.json
    
    if grep -q '"ok":true' /tmp/telegram_test.json; then
        echo "✅ Test Telegram riuscito!"
    else
        echo "❌ Test Telegram fallito. Controlla token e chat_id."
        cat /tmp/telegram_test.json
    fi
    rm -f /tmp/telegram_test.json
fi

echo ""
echo "🏁 Processo completato!"