import requests
import json
import csv
import logging
from datetime import datetime

# ============================================================
#  CONFIGURATION
# ============================================================
CTRL_IP      = "192.168.1.100"      # IP du contrôleur ONOS dans GNS3
USER         = "admin"               # Identifiant ONOS
PASS         = "karaf"               # Mot de passe par défaut ONOS (pas "password")
BASE_URL     = f"http://{CTRL_IP}:8181/onos/v1"
TIMEOUT      = 10                    # Timeout global pour toutes les requêtes (secondes)

OUTPUT_JSON  = "rapport_sdn.json"
OUTPUT_CSV   = "rapport_sdn.csv"

# ============================================================
#  LOGGING
# ============================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("sdn_monitor.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# ============================================================
#  TÂCHE 1 : Récupérer l'état de santé des équipements
# ============================================================
def get_network_health() -> list[dict]:
    """
    Interroge l'API ONOS pour récupérer la liste des périphériques
    et construit un rapport d'état pour chacun d'eux.

    Retourne :
        list[dict] — entrées de rapport (vide en cas d'erreur réseau)
    """
    headers = {"Accept": "application/json"}
    url     = f"{BASE_URL}/devices"

    try:
        logger.info(f"Connexion au contrôleur ONOS → {url}")
        response = requests.get(
            url,
            auth=(USER, PASS),
            headers=headers,
            timeout=TIMEOUT           # CORRECTION 1 : timeout explicite
        )
        response.raise_for_status()   # CORRECTION 2 : lever une exception sur 4xx/5xx

        devices = response.json().get("devices", [])
        logger.info(f"{len(devices)} équipement(s) détecté(s).")

        report_entries = []

        for dev in devices:
            dev_id       = dev.get("id", "inconnu")
            is_available = dev.get("available", False)

            # TÂCHE 2 : vérification des interfaces Trunk
            trunk_status = check_trunk_interfaces(dev_id)

            entry = {
                "Timestamp"   : datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "Equipement"  : dev.get("hw", "N/A"),   # CORRECTION 3 : .get() évite KeyError
                "Fabricant"   : dev.get("mfr", "N/A"),  # Info bonus
                "Version_SW"  : dev.get("sw", "N/A"),   # Info bonus
                "ID_Device"   : dev_id,
                "Etat_Global" : "OPÉRATIONNEL" if is_available else "CRITIQUE",
                "Alerte_Trunk": trunk_status,
            }
            report_entries.append(entry)
            logger.info(
                f"  [{entry['Etat_Global']}] {entry['Equipement']} "
                f"({dev_id}) — Trunk : {trunk_status}"
            )

        return report_entries

    # CORRECTION 4 : exceptions réseau granulaires (pas un except générique)
    except requests.exceptions.ConnectTimeout:
        logger.error(
            f"Timeout : impossible de joindre {CTRL_IP}:8181 en {TIMEOUT} s. "
            "Vérifiez que GNS3 et ONOS sont bien démarrés."
        )
    except requests.exceptions.ConnectionError:
        logger.error(
            f"Connexion refusée vers {CTRL_IP}:8181. "
            "Vérifiez l'IP, le port et la connectivité réseau avec GNS3."
        )
    except requests.exceptions.HTTPError as e:
        logger.error(f"Erreur HTTP {e.response.status_code} : {e}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Erreur réseau inattendue : {e}")

    return []   # liste vide = aucune donnée à exporter


# ============================================================
#  TÂCHE 2 : Détecter si une interface Trunk tombe
# ============================================================
def check_trunk_interfaces(device_id: str) -> str:
    """
    Vérifie l'état de tous les ports Trunk d'un périphérique.

    Un port est considéré Trunk si son annotation 'portName' vaut 'trunk'
    (insensible à la casse).

    Retourne :
        str — "RAS" ou une chaîne d'alertes pour tous les ports DOWN
    """
    url = f"{BASE_URL}/devices/{device_id}/ports"

    try:
        res = requests.get(
            url,
            auth=(USER, PASS),
            timeout=TIMEOUT           # CORRECTION 1 : timeout sur chaque requête
        )
        res.raise_for_status()        # CORRECTION 5 : vérifier le statut HTTP ici aussi
        ports = res.json().get("ports", [])

        alertes = []
        for port in ports:
            annotations = port.get("annotations", {})
            port_name   = annotations.get("portName", "").lower()

            if port_name == "trunk" and not port.get("isEnabled", True):
                alertes.append(f"Port {port.get('port', '?')} DOWN")

        # CORRECTION 6 : remonter TOUTES les alertes, pas seulement la première
        if alertes:
            return "ALERTE : Trunk(s) DOWN → " + ", ".join(alertes)
        return "RAS"

    except requests.exceptions.RequestException as e:
        logger.warning(f"    Impossible de lire les ports de {device_id} : {e}")
        return f"Erreur lecture ports : {e}"


# ============================================================
#  TÂCHE 3 : Générer les rapports JSON et CSV
# ============================================================
def export_reports(data: list[dict]) -> None:
    """
    Exporte les données de santé réseau en fichiers JSON et CSV.

    Args:
        data : liste de dictionnaires produite par get_network_health()
    """
    # CORRECTION 7 : ne pas exporter si la liste est vide
    if not data:
        logger.warning("Aucune donnée à exporter (liste vide). Vérifiez la connexion au contrôleur.")
        return

    # CORRECTION 8 : ne pas exporter si les entrées ne sont pas des dicts
    valid_data = [d for d in data if isinstance(d, dict)]
    if not valid_data:
        logger.warning("Les données récupérées ne sont pas au bon format (dict attendu).")
        return

    # --- Export JSON ---
    try:
        with open(OUTPUT_JSON, "w", encoding="utf-8") as j_file:
            json.dump(valid_data, j_file, indent=4, ensure_ascii=False)
        logger.info(f"Rapport JSON exporté → {OUTPUT_JSON}")
    except OSError as e:
        logger.error(f"Impossible d'écrire {OUTPUT_JSON} : {e}")

    # --- Export CSV ---
    try:
        keys = valid_data[0].keys()
        with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as c_file:
            writer = csv.DictWriter(c_file, fieldnames=keys)
            writer.writeheader()
            writer.writerows(valid_data)
        logger.info(f"Rapport CSV  exporté → {OUTPUT_CSV}")
    except OSError as e:
        logger.error(f"Impossible d'écrire {OUTPUT_CSV} : {e}")

    print(f"\n✔  Rapports générés avec succès — {len(valid_data)} équipement(s) enregistré(s).")


# ============================================================
#  POINT D'ENTRÉE
# ============================================================
if __name__ == "__main__":
    logger.info("=== Démarrage de la supervision SDN ===")
    health_data = get_network_health()
    export_reports(health_data)
    logger.info("=== Supervision terminée ===")