import json
import os
import urllib.request
import urllib.parse
from typing import Dict, Any, Optional
import boto3
from bs4 import BeautifulSoup
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event: Dict[str, Any], context) -> Dict[str, Any]:
    """
    AWS Lambda handler fallback che usa requests + BeautifulSoup (senza browser)
    NOTA: Probabilmente non funzionerà con salutelazio.it perché richiede JavaScript
    """
    try:
        # Variabili d'ambiente
        doctor_surname = os.environ.get('DOCTOR_SURNAME')
        doctor_type = os.environ.get('DOCTOR_TYPE', 'PLS')
        telegram_bot_token = os.environ.get('TELEGRAM_BOT_TOKEN')
        telegram_chat_id = os.environ.get('TELEGRAM_CHAT_ID')
        
        if not all([doctor_surname, telegram_bot_token, telegram_chat_id]):
            raise ValueError("Variabili d'ambiente mancanti")
        
        logger.info(f"Controllo disponibilità (versione leggera) per: {doctor_surname}")
        
        # Ottieni lo stato precedente
        previous_status = get_previous_status()
        logger.info(f"Stato precedente: {previous_status}")
        
        # Prova a controllare il sito (probabilmente fallirà)
        current_status = check_doctor_availability_simple(doctor_surname, doctor_type)
        logger.info(f"Stato attuale: {current_status}")
        
        if current_status is None:
            logger.warning("Impossibile ottenere stato con metodo semplice - usa lambda_playwright.py")
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'Metodo semplice non supportato - il sito richiede JavaScript'
                })
            }
        
        # Salva e notifica se necessario
        save_current_status(current_status)
        
        if current_status != previous_status and previous_status is not None:
            send_telegram_notification(
                doctor_surname=doctor_surname,
                previous_status=previous_status,
                current_status=current_status,
                telegram_bot_token=telegram_bot_token,
                telegram_chat_id=telegram_chat_id
            )
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Check completato',
                'doctor': doctor_surname,
                'status': current_status
            })
        }
        
    except Exception as e:
        logger.error(f"Errore: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }

def check_doctor_availability_simple(surname: str, doctor_type: str) -> Optional[str]:
    """
    Versione semplificata senza JavaScript - probabilmente non funzionerà
    """
    try:
        # Prova a fare una GET alla pagina di ricerca
        url = 'https://www.salutelazio.it/ricerca-medici'
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        req = urllib.request.Request(url, headers=headers)
        
        with urllib.request.urlopen(req, timeout=15) as response:
            html = response.read().decode('utf-8')
            soup = BeautifulSoup(html, 'html.parser')
            
            # Prova a cercare elementi che potrebbero indicare se la pagina
            # supporta ricerche dirette via GET parameters
            form = soup.find('form')
            if not form:
                logger.warning("Form di ricerca non trovato - sito richiede JavaScript")
                return None
            
            # Poiché il sito usa Liferay con AJAX, questo metodo
            # probabilmente non può ottenere i risultati di ricerca
            logger.warning("Sito richiede JavaScript per funzionare correttamente")
            return None
            
    except Exception as e:
        logger.error(f"Errore nel check semplice: {e}")
        return None

def get_previous_status() -> Optional[str]:
    """
    Ottiene lo stato precedente da AWS SSM Parameter Store
    """
    try:
        ssm = boto3.client('ssm')
        response = ssm.get_parameter(Name='/marolla-monitor/last-status')
        return response['Parameter']['Value']
    except ssm.exceptions.ParameterNotFound:
        return None
    except Exception as e:
        logger.error(f"Errore recupero stato: {e}")
        return None

def save_current_status(status: str) -> None:
    """
    Salva lo stato attuale in AWS SSM Parameter Store
    """
    try:
        ssm = boto3.client('ssm')
        ssm.put_parameter(
            Name='/marolla-monitor/last-status',
            Value=status,
            Type='String',
            Overwrite=True
        )
    except Exception as e:
        logger.error(f"Errore salvataggio stato: {e}")

def send_telegram_notification(doctor_surname: str, previous_status: str, 
                             current_status: str, telegram_bot_token: str, 
                             telegram_chat_id: str) -> None:
    """
    Invia notifica Telegram
    """
    try:
        logger.info("Invio Telegram -> chat_id=%s", telegram_chat_id)
        emoji = '🟢' if 'libera' in current_status.lower() else '🔴'
        
        message = f"""
{emoji} <b>Marolla Monitor</b>

👨‍⚕️ <b>Medico:</b> {doctor_surname}
📊 <b>Da:</b> {previous_status}
📊 <b>A:</b> {current_status}

🔗 <a href="https://www.salutelazio.it/ricerca-medici">Portale Salute Lazio</a>
        """.strip()
        
        url = f'https://api.telegram.org/bot{telegram_bot_token}/sendMessage'
        data = urllib.parse.urlencode({
            'chat_id': telegram_chat_id,
            'text': message,
            'parse_mode': 'HTML'
        }).encode('utf-8')
        
        req = urllib.request.Request(url, data=data, method='POST')
        with urllib.request.urlopen(req, timeout=10):
            logger.info("Notifica Telegram inviata (chat_id=%s)", telegram_chat_id)
            
    except Exception as e:
        logger.error("Errore Telegram (chat_id=%s): %s", telegram_chat_id, e)