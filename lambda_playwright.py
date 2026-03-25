import json
import os
import re
import urllib.request
import urllib.parse
from typing import Dict, Any, Optional
import boto3
from playwright.sync_api import sync_playwright
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

def lambda_handler(event: Dict[str, Any], context) -> Dict[str, Any]:
    """
    AWS Lambda handler per controllare la disponibilità di un medico su salutelazio.it
    """
    try:
        # Variabili d'ambiente (override da event per test: event.doctor_surname, event.doctor_type)
        payload = event if isinstance(event, dict) else {}
        doctor_surname = payload.get('doctor_surname') or os.environ.get('DOCTOR_SURNAME')
        doctor_type = payload.get('doctor_type') or os.environ.get('DOCTOR_TYPE', 'PLS')  # PLS=Pediatra, MMG=Medicina Generale
        is_test_run = 'doctor_surname' in payload or 'doctor_type' in payload  # override da event = test, no SSM/Telegram
        telegram_bot_token = os.environ.get('TELEGRAM_BOT_TOKEN')
        # Supporta più chat: "id1" oppure "id1,id2,id3" (uno per riga o virgola)
        _raw = (os.environ.get('TELEGRAM_CHAT_ID') or '').replace('\n', ',').strip()
        telegram_chat_ids = [c.strip() for c in _raw.split(',') if c.strip()]
        if not all([doctor_surname, telegram_bot_token, telegram_chat_ids]):
            raise ValueError("Variabili d'ambiente mancanti (TELEGRAM_CHAT_ID può essere id singolo o lista separata da virgola)")
        
        logger.info(f"Controllo disponibilità per: {doctor_surname} (tipo: {doctor_type})" + (" [TEST]" if is_test_run else ""))
        
        # Ottieni lo stato precedente da SSM (solo se non test)
        previous_status = get_previous_status() if not is_test_run else None
        if not is_test_run:
            logger.info(f"Stato precedente: {previous_status}")
        
        # Controlla il sito con Playwright
        current_status = check_doctor_availability(doctor_surname, doctor_type)
        logger.info(f"Stato attuale: {current_status}")
        
        # Salva il nuovo stato (solo se non test)
        if not is_test_run:
            save_current_status(current_status)
            if current_status is not None and current_status != previous_status and previous_status is not None:
                for cid in telegram_chat_ids:
                    send_telegram_notification(
                        doctor_surname=doctor_surname,
                        previous_status=previous_status,
                        current_status=current_status,
                        telegram_bot_token=telegram_bot_token,
                        telegram_chat_id=cid
                    )
                logger.info("Notifica Telegram inviata a %d destinatari", len(telegram_chat_ids))
            else:
                logger.info("Nessun cambio di stato rilevato")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': 'Check completato con successo',
                'doctor': doctor_surname,
                'previous_status': previous_status,
                'current_status': current_status,
                'status_changed': current_status != previous_status
            })
        }
        
    except Exception as e:
        logger.error(f"Errore durante l'esecuzione: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': str(e)
            })
        }

def check_doctor_availability(surname: str, doctor_type: str) -> Optional[str]:
    """
    Controlla la disponibilità del medico usando Playwright
    """
    with sync_playwright() as p:
        try:
            # Avvia browser headless con argomenti compatibili Lambda
            import os as _os
            _os.environ.setdefault("FONTCONFIG_PATH", "/tmp")
            _os.environ.setdefault("XDG_CACHE_HOME", "/tmp")
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--single-process",
                    "--no-zygote",
                    "--disable-features=site-per-process",
                    "--disable-software-rasterizer",
                    "--disable-background-networking",
                    "--disable-default-apps",
                    "--disable-sync",
                    "--metrics-recording-only",
                    "--mute-audio",
                ],
            )
            page = browser.new_page()
            
            # Vai alla pagina di ricerca
            logger.info("Navigazione verso salutelazio.it")
            page.goto('https://www.salutelazio.it/ricerca-medici', timeout=30000)
            
            # Attendi che il form sia caricato
            page.wait_for_selector('#_it_smc_laziocrea_sysmed_web_internal_portlet_SearchFormPortlet_surname', timeout=20000)
            
            # Seleziona il tipo di medico
            logger.info(f"Selezione tipo medico: {doctor_type}")
            page.select_option('#_it_smc_laziocrea_sysmed_web_internal_portlet_SearchFormPortlet_type', doctor_type)
            
            # Inserisci il cognome
            logger.info(f"Inserimento cognome: {surname}")
            page.fill('#_it_smc_laziocrea_sysmed_web_internal_portlet_SearchFormPortlet_surname', surname)
            
            # Clicca il pulsante di ricerca
            logger.info("Avvio ricerca")
            page.click('#_it_smc_laziocrea_sysmed_web_internal_portlet_SearchFormPortlet_submit')
            
            # Polling: il portale carica risultati via AJAX, nessun selettore affidabile
            logger.info("Attesa caricamento risultati (polling HTML)...")
            max_wait_s = 70
            poll_interval_s = 4
            for elapsed in range(0, max_wait_s, poll_interval_s):
                page.wait_for_timeout(poll_interval_s * 1000)
                try:
                    html = page.content()
                    low = html.lower()
                    if "non assegnabile" in low:
                        logger.info("Trovato: Non assegnabile")
                        return "Non assegnabile"
                    if "assegnazione libera" in low or ("assegnazione" in low and "libera" in low):
                        logger.info("Trovato: Assegnazione libera")
                        return "Assegnazione libera"
                except Exception as poll_err:
                    logger.warning(f"Poll {elapsed}s: {poll_err}")
            # Ultimo tentativo
            try:
                html = page.content()
                low = html.lower()
                if "non assegnabile" in low:
                    return "Non assegnabile"
                if "assegnazione libera" in low or ("assegnazione" in low and "libera" in low):
                    return "Assegnazione libera"
                # Log snippet per debug (primi 600 char del body)
                body = re.search(r"<body[^>]*>(.*?)</body>", html, re.DOTALL | re.IGNORECASE)
                snippet = (body.group(1) if body else html)[:600]
                snippet_clean = re.sub(r"<[^>]+>", " ", snippet)
                logger.warning("Testo non trovato. Snippet pagina: %s", snippet_clean.strip()[:400])
            except Exception as e:
                logger.error(f"Lettura finale fallita: {e}")
            return None
                
        except Exception as e:
            logger.error(f"Errore durante lo scraping: {e}")
            return None
        finally:
            try:
                browser.close()
            except:
                pass

def get_previous_status() -> Optional[str]:
    """
    Ottiene lo stato precedente da AWS SSM Parameter Store
    """
    try:
        ssm = boto3.client('ssm')
        response = ssm.get_parameter(Name='/marolla-monitor/last-status')
        return response['Parameter']['Value']
    except ssm.exceptions.ParameterNotFound:
        logger.info("Parametro SSM non trovato, primo run")
        return None
    except Exception as e:
        logger.error(f"Errore nel recupero stato precedente: {e}")
        return None

def save_current_status(status: Optional[str]) -> None:
    """
    Salva lo stato attuale in AWS SSM Parameter Store
    """
    if status is None:
        logger.warning("Stato nullo, non salvato")
        return
        
    try:
        ssm = boto3.client('ssm')
        ssm.put_parameter(
            Name='/marolla-monitor/last-status',
            Value=status,
            Type='String',
            Overwrite=True
        )
        logger.info(f"Stato salvato: {status}")
    except Exception as e:
        logger.error(f"Errore nel salvataggio stato: {e}")

def send_telegram_notification(doctor_surname: str, previous_status: Optional[str], 
                             current_status: str, telegram_bot_token: str, 
                             telegram_chat_id: str) -> None:
    """
    Invia notifica Telegram
    """
    try:
        logger.info("Invio Telegram -> chat_id=%s", telegram_chat_id)
        # Determina emoji in base al nuovo stato
        status_str = (current_status or "Sconosciuto").lower()
        if 'libera' in status_str:
            emoji = '🟢'
            status_emoji = '✅'
        else:
            emoji = '🔴'
            status_emoji = '❌'
        
        # Crea messaggio HTML formattato
        message = f"""
{emoji} <b>Marolla Monitor - Cambio Stato</b>

👨‍⚕️ <b>Medico:</b> {doctor_surname}
📊 <b>Stato precedente:</b> {previous_status or 'Sconosciuto'}
📊 <b>Nuovo stato:</b> {status_emoji} {current_status or 'Sconosciuto'}
🕐 <b>Controllo:</b> {get_current_timestamp()}

🔗 <a href="https://www.salutelazio.it/ricerca-medici">Vai al portale Salute Lazio</a>
        """.strip()
        
        # Prepara la richiesta POST
        url = f'https://api.telegram.org/bot{telegram_bot_token}/sendMessage'
        data = {
            'chat_id': telegram_chat_id,
            'text': message,
            'parse_mode': 'HTML',
            'disable_web_page_preview': 'false'
        }
        
        # Invia richiesta
        data_encoded = urllib.parse.urlencode(data).encode('utf-8')
        req = urllib.request.Request(url, data=data_encoded, method='POST')
        req.add_header('Content-Type', 'application/x-www-form-urlencoded')
        
        with urllib.request.urlopen(req, timeout=10) as response:
            response_data = response.read().decode('utf-8')
            response_json = json.loads(response_data)
            
            if not response_json.get('ok', False):
                logger.error("Errore Telegram API (chat_id=%s): %s", telegram_chat_id, response_json)
            else:
                logger.info("Messaggio Telegram inviato con successo (chat_id=%s)", telegram_chat_id)
                
    except Exception as e:
        logger.error("Errore nell'invio notifica Telegram (chat_id=%s): %s", telegram_chat_id, e)

def get_current_timestamp() -> str:
    """
    Restituisce timestamp formattato per l'Italia
    """
    from datetime import datetime, timezone, timedelta
    
    # Fuso orario italiano (UTC+1/+2)
    italy_tz = timezone(timedelta(hours=1))  # Semplificato, non gestisce DST
    now = datetime.now(italy_tz)
    return now.strftime("%d/%m/%Y alle %H:%M")