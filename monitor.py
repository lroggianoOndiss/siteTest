import requests
import time
import json
from datetime import datetime, timedelta
import os

# ====================== CONFIGURACIÓN ======================
CONFIG_FILE = 'config.json'
LOG_FILE = 'monitor_log.json'
TIMEOUT = 10                    # segundos
SLOWNESS_THRESHOLD = 1.5        # veces el promedio para considerar lento
DAYS_FOR_AVERAGE = 7
LOG_RETENTION_DAYS = 30
BUSINESS_HOURS_START = 9
BUSINESS_HOURS_END = 18

# Slack Webhook (configúralo como secret en GitHub: SLACK_WEBHOOK_URL)
SLACK_WEBHOOK_URL = os.getenv('SLACK_WEBHOOK_URL')

# ====================== FUNCIONES ======================
def load_json(file_path, default=None):
    if default is None:
        default = []
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default

def save_json(file_path, data):
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def clean_old_logs(log_data):
    cutoff = datetime.now() - timedelta(days=LOG_RETENTION_DAYS)
    cleaned = [
        e for e in log_data
        if datetime.fromisoformat(e['timestamp'][:19]) >= cutoff
    ]
    removed = len(log_data) - len(cleaned)
    if removed:
        print(f"Limpieza: eliminadas {removed} entradas (> {LOG_RETENTION_DAYS} días)")
    return cleaned

def is_business_hours():
    now = datetime.now()
    return now.weekday() < 5 and BUSINESS_HOURS_START <= now.hour < BUSINESS_HOURS_END

def calculate_average_response_time(log_data, url):
    cutoff = datetime.now() - timedelta(days=DAYS_FOR_AVERAGE)
    times = []
    for entry in log_data:
        if (entry['url'] == url and
            entry['status'] in ['up', 'slow'] and
            entry.get('response_time') is not None):
            ts = datetime.fromisoformat(entry['timestamp'][:19])
            if ts >= cutoff:
                times.append(entry['response_time'])
    return round(sum(times) / len(times), 3) if times else None

def check_site(url):
    start = time.time()
    try:
        r = requests.get(url, timeout=TIMEOUT, allow_redirects=True)
        elapsed = time.time() - start
        return ('up', elapsed) if r.status_code == 200 else ('down', elapsed)
    except requests.exceptions.Timeout:
        return ('timeout', None)
    except requests.exceptions.RequestException as e:
        return ('error', None)

def send_slack(message, color="#FF0000"):
    if not SLACK_WEBHOOK_URL:
        print("SLACK_WEBHOOK_URL no configurado → no se envía mensaje")
        return

    if not is_business_hours():
        print("Fuera de horario hábil → no se envía a Slack")
        return

    payload = {
        "attachments": [{
            "color": color,
            "title": "Website Monitor",
            "text": message,
            "footer": "monitor.py • GitHub Actions",
            "ts": int(time.time())
        }]
    }

    try:
        requests.post(SLACK_WEBHOOK_URL, json=payload, timeout=10)
        print("Mensaje enviado a Slack")
    except Exception as e:
        print(f"Error enviando a Slack: {e}")

# ====================== MAIN ======================
def main():
    config = load_json(CONFIG_FILE)
    if not config:
        print("config.json vacío o no encontrado")
        return

    log_data = load_json(LOG_FILE)
    log_data = clean_old_logs(log_data)

    for site in config:
        url = site['url']
        name = site.get('name', url)  # opcional: nombre bonito

        status, resp_time = check_site(url)
        avg = calculate_average_response_time(log_data, url)

        entry = {
            "timestamp": datetime.now().isoformat(timespec='seconds'),
            "url": url,
            "status": status,
            "response_time": round(resp_time, 3) if resp_time else None
        }

        message = None
        color = "#439FE0"

        if status in ['down', 'timeout', 'error']:
            message = f"*{name}* está *CAÍDO*\n• URL: {url}\n• Estado: `{status.upper()}`"
            color = "#FF0000"
            entry['status'] = 'down'

        elif status == 'up' and resp_time and avg and resp_time > avg * SLOWNESS_THRESHOLD:
            message = (f"*{name}* está *LENTO*\n"
                       f"• URL: {url}\n"
                       f"• Tiempo actual: `{resp_time:.2f}s`\n"
                       f"• Promedio 7 días: `{avg:.2f}s` (>{SLOWNESS_THRESHOLD}x)")
            color = "#FFAA00"
            entry['status'] = 'slow'

        log_data.append(entry)

        if message:
            send_slack(message, color)

    save_json(LOG_FILE, log_data)

if __name__ == '__main__':
    main()