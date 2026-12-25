"""English and French texts, and numbers written the way each expects.

The English text is the key. ``tests/test_ui.py`` checks nothing is missing.
"""

from __future__ import annotations

import locale
import os

FRENCH = {
    # window
    "JK BMS monitor": "Moniteur JK BMS",
    "Port": "Port",
    "Refresh the list of ports": "Actualiser la liste des ports",
    "No adapter found": "Aucun adaptateur trouvé",
    "Network converter": "Convertisseur réseau",
    "Network converter…": "Convertisseur réseau…",
    "Network converter ({a})": "Convertisseur réseau ({a})",
    "Network converter ({n} channels)": "Convertisseur réseau ({n} canaux)",
    "Connected to": "Branché sur",
    "The bus between the BMS": "Le bus entre les BMS",
    "One BMS, on its own port": "Un seul BMS, sur son port",
    "I do not know": "Je ne sais pas",
    "Add a channel": "Ajouter un canal",
    "Remove": "Retirer",
    "Two channels have the same address and port.": "Deux canaux ont la même adresse et le même port.",
    "Only listens. Never sends anything.": "Écoute seulement. N'émet jamais rien.",
    "Asks for everything, including the identity and the settings.":
        "Demande tout, y compris l'identité et les réglages.",
    "Channels: {a} asked, {l} listened to": "Canaux : {a} interrogé(s), {l} en écoute",
    "Address": "Adresse",
    "Cancel": "Annuler",
    "TCP port": "Port TCP",
    "Each channel must be a TCP server that passes the data through unchanged, "
    "at 115200 baud, 8N1. Turn off its Modbus functions.":
        "Chaque canal doit être un serveur TCP qui transmet les données telles quelles, "
        "à 115200 bauds, 8N1. Désactive ses fonctions Modbus.",
    "Demonstration (invented data)": "Démonstration (données inventées)",
    "Demonstration: these batteries are invented": "Démonstration : ces batteries sont inventées",
    "Automatic": "Automatique",
    "Listen only": "Écoute seule",
    "Ask the BMS": "Interroger les BMS",
    "Listens first, and asks the BMS only if no master is using the bus.":
        "Écoute d'abord, et n'interroge les BMS que si aucun maître n'utilise le bus.",
    "Never sends anything. Shows what a master BMS exchanges with the others.":
        "N'émet jamais rien. Affiche ce qu'un BMS maître échange avec les autres.",
    "Asks straight away. For the UART1 port, or a bus with no master.":
        "Interroge tout de suite. Pour le port UART1, ou un bus sans maître.",
    "Connect": "Connecter",
    "Disconnect": "Déconnecter",
    "Read only: this version cannot change anything on a BMS.":
        "Lecture seule : cette version ne peut rien modifier sur un BMS.",
    "Overview": "Vue d'ensemble",
    "Battery {n}": "Batterie {n}",
    "Battery {n} (master)": "Batterie {n} (maître)",
    # states
    "Not connected": "Non connecté",
    "Listening before asking, up to {s} seconds…": "Écoute avant d'interroger, {s} secondes au plus…",
    "Listening: a master is using the bus, nothing is sent":
        "Écoute : un maître utilise le bus, rien n'est émis",
    "Listening: nothing is sent": "Écoute : rien n'est émis",
    "Something is talking on the bus, but not like a JK BMS. Nothing is sent.":
        "Quelque chose parle sur le bus, mais pas comme un BMS JK. Rien n'est émis.",
    "Looking for BMS…": "Recherche des BMS…",
    "Connected, asking the BMS": "Connecté, interrogation des BMS",
    "No BMS answers. Check the cable and the RS485 port.":
        "Aucun BMS ne répond. Vérifie le câble et le port RS485.",
    "Port unavailable, trying again: {e}": "Port indisponible, nouvel essai : {e}",
    "Permission denied on {p}. Add your user to the group that owns it, then log in again.":
        "Accès refusé à {p}. Ajoute ton utilisateur au groupe propriétaire du port, puis reconnecte-toi.",
    "Cannot reach {p}, trying again: {e}": "{p} injoignable, nouvel essai : {e}",
    "Plug in the RS485 adapter or choose a network converter, then connect.":
        "Branche l'adaptateur RS485 ou choisis un convertisseur réseau, puis connecte-toi.",
    "Waiting for the first readings…": "En attente des premières mesures…",
    # figures
    "Total, batteries in parallel": "Total, batteries en parallèle",
    "Total unavailable: a battery is no longer up to date.":
        "Total indisponible : une batterie n'est plus à jour.",
    "State of charge": "État de charge",
    "Remaining": "Restant",
    "Left to charge": "Reste à charger",
    "Voltage": "Tension",
    "Current": "Courant",
    "Power": "Puissance",
    "Charging": "En charge",
    "Discharging": "En décharge",
    "Idle": "Au repos",
    "Cell spread": "Écart cellules",
    "MOS temperature": "Température MOS",
    "Whole percentage published by the BMS: {v}": "Pourcentage entier publié par le BMS : {v}",
    "Updated {s} s ago": "Mis à jour il y a {s} s",
    "Out of date: nothing received for {s} s": "Plus à jour : rien reçu depuis {s} s",
    "No alarm": "Aucune alarme",
    "{n} alarm(s)": "{n} alarme(s)",
    "Fully charged": "Charge complète",
    "Details": "Détails",
    # details
    "Cells": "Cellules",
    "Difference from the average cell ({v})": "Écart à la cellule moyenne ({v})",
    "Cell {n}": "Cellule {n}",
    "highest": "la plus haute",
    "lowest": "la plus basse",
    "Wire resistance": "Résistance du fil",
    "Temperatures": "Températures",
    "MOS": "MOS",
    "Probe {n}": "Sonde {n}",
    "Status": "État",
    "Charge allowed": "Charge autorisée",
    "Discharge allowed": "Décharge autorisée",
    "Balancing": "Équilibrage",
    "Heating": "Chauffage",
    "Charge phase": "Phase de charge",
    "Precharge": "Précharge",
    "Cycled amp-hours": "Ah cumulés",
    "UART1 protocol": "Protocole UART1",
    "UART2 protocol": "Protocole UART2",
    "CAN protocol": "Protocole CAN",
    "{a} to {b}": "{a} à {b}",
    "Cycles": "Cycles",
    "State of health": "État de santé",
    "Running for": "Allumé depuis",
    "On": "Oui",
    "Off": "Non",
    "Alarms": "Alarmes",
    "Identity": "Identité",
    "Model": "Modèle",
    "Firmware": "Firmware",
    "Hardware": "Matériel",
    "Serial number": "Numéro de série",
    "RS485 address": "Adresse RS485",
    "Power-ons": "Mises sous tension",
    "Total running time": "Durée totale de marche",
    "A listened bus does not carry this information.":
        "Un bus en écoute ne transporte pas ces informations.",
    "Settings (read only)": "Réglages (lecture seule)",
    "Setting": "Réglage",
    "Value": "Valeur",
    "{d} d {h} h": "{d} j {h} h",
    "{h} h {m} min": "{h} h {m} min",
    # settings
    "Cell count": "Nombre de cellules",
    "Nominal capacity": "Capacité nominale",
    "Charge switch": "Interrupteur de charge",
    "Discharge switch": "Interrupteur de décharge",
    "Balancing switch": "Interrupteur d'équilibrage",
    "100 % voltage": "Tension de 100 %",
    "0 % voltage": "Tension de 0 %",
    "Requested charge voltage (RCV)": "Tension de charge demandée (RCV)",
    "Requested float voltage (RFV)": "Tension de floating demandée (RFV)",
    "Cell over-voltage": "Surtension cellule",
    "Cell over-voltage recovery": "Fin de surtension cellule",
    "Cell under-voltage": "Sous-tension cellule",
    "Cell under-voltage recovery": "Fin de sous-tension cellule",
    "Power-off voltage": "Tension d'extinction",
    "Smart sleep voltage": "Tension de veille",
    "Balancing start voltage": "Tension de début d'équilibrage",
    "Balancing trigger difference": "Écart déclenchant l'équilibrage",
    "Maximum balancing current": "Courant d'équilibrage maximal",
    "Charge over-current": "Surintensité de charge",
    "Charge over-current delay": "Délai de surintensité de charge",
    "Discharge over-current": "Surintensité de décharge",
    "Discharge over-current delay": "Délai de surintensité de décharge",
    "Charge over-temperature": "Température haute en charge",
    "Charge over-temperature recovery": "Reprise après température haute en charge",
    "Discharge over-temperature": "Température haute en décharge",
    "Discharge over-temperature recovery": "Reprise après température haute en décharge",
    "Charge under-temperature": "Température basse en charge",
    "Charge under-temperature recovery": "Reprise après température basse en charge",
    "MOS over-temperature": "Température haute des MOS",
    "MOS over-temperature recovery": "Reprise après température haute des MOS",
    "Charge over-current release": "Fin de surintensité de charge",
    "Discharge over-current release": "Fin de surintensité de décharge",
    "Short circuit delay": "Délai de court-circuit",
    "Short circuit release": "Fin de court-circuit",
    "Requested charge duration (RCV)": "Durée de charge demandée (RCV)",
    "Requested float duration (RFV)": "Durée de floating demandée (RFV)",
    "Cell connection resistance": "Résistance des connexions entre cellules",
    "Precharge duration": "Durée de précharge",
    "Smart sleep delay": "Délai avant la veille",
    "Device address": "Adresse de l'appareil",
    "Heating switch": "Interrupteur de chauffage",
    "Temperature probes ignored": "Sondes de température ignorées",
    "GPS heartbeat": "Surveillance du GPS",
    "Shared port used for RS485, not CAN": "Port partagé utilisé en RS485, pas en CAN",
    "Screen always on": "Écran toujours allumé",
    "Dedicated charger detection": "Détection du chargeur dédié",
    "Smart sleep": "Veille intelligente",
    "Parallel current limiter disabled": "Limiteur de courant parallèle désactivé",
    "Periodic data recording": "Enregistrement périodique des données",
    "Float charge mode": "Mode de charge avec floating",
    # alarms
    "Unknown alarm (bit {n})": "Alarme inconnue (bit {n})",
    "Balancing wire resistance too high": "Résistance d'un fil d'équilibrage trop élevée",
    "MOS too hot": "MOS trop chauds",
    "Cell count differs from the setting": "Nombre de cellules différent du réglage",
    "Current sensor fault": "Défaut du capteur de courant",
    "Battery voltage too high": "Tension de la batterie trop haute",
    "Charge current too high": "Courant de charge trop élevé",
    "Short circuit while charging": "Court-circuit en charge",
    "Too hot to charge": "Trop chaud pour charger",
    "Too cold to charge": "Trop froid pour charger",
    "Internal communication fault": "Défaut de communication interne",
    "Cell voltage too low": "Tension d'une cellule trop basse",
    "Battery voltage too low": "Tension de la batterie trop basse",
    "Discharge current too high": "Courant de décharge trop élevé",
    "Short circuit while discharging": "Court-circuit en décharge",
    "Too hot to discharge": "Trop chaud pour décharger",
    "Charge MOS fault": "Défaut du MOS de charge",
    "Discharge MOS fault": "Défaut du MOS de décharge",
    "GPS disconnected": "GPS déconnecté",
    "Default password still in use": "Mot de passe à changer",
    "Discharge could not start": "La décharge n'a pas pu démarrer",
    "Battery too hot": "Batterie trop chaude",
    "Temperature probe fault": "Défaut d'une sonde de température",
    "Parallel module fault": "Défaut du module parallèle",
    "Short circuit protection did not release": "La protection court-circuit ne se libère pas",
    "Discharge current too high (level 2)": "Courant de décharge trop élevé (niveau 2)",
    "Discharge current too high (level 3)": "Courant de décharge trop élevé (niveau 3)",
    "Too cold to discharge": "Trop froid pour décharger",
    "Locked remotely by GPS": "Verrouillé à distance par GPS",
    "Warning: temperature high": "Alerte : température haute",
    "Warning: temperature low": "Alerte : température basse",
    "Warning: temperatures too far apart": "Alerte : écart de température trop grand",
    "Warning: cell voltage high": "Alerte : tension de cellule haute",
    "Warning: cell voltage low": "Alerte : tension de cellule basse",
    "Warning: discharge current high": "Alerte : courant de décharge élevé",
    "Warning: charge current high": "Alerte : courant de charge élevé",
    "Warning: temperature probe fault": "Alerte : défaut d'une sonde de température",
    "Warning: charger communication lost": "Alerte : communication perdue avec le chargeur",
    "Warning: heating relay fault": "Alerte : défaut du relais de chauffage",
    "Warning: charger fault": "Alerte : défaut du chargeur",
    "Warning: heating at low temperature failed": "Alerte : échec du chauffage par temps froid",
    "Warning: heater fault": "Alerte : défaut du chauffage",
}

ALARMS = {
    0: "Balancing wire resistance too high", 1: "MOS too hot",
    2: "Cell count differs from the setting", 3: "Current sensor fault",
    5: "Battery voltage too high", 6: "Charge current too high",
    7: "Short circuit while charging", 8: "Too hot to charge", 9: "Too cold to charge",
    10: "Internal communication fault", 11: "Cell voltage too low",
    12: "Battery voltage too low", 13: "Discharge current too high",
    14: "Short circuit while discharging", 15: "Too hot to discharge", 16: "Charge MOS fault",
    17: "Discharge MOS fault", 18: "GPS disconnected", 19: "Default password still in use",
    20: "Discharge could not start", 21: "Battery too hot", 22: "Temperature probe fault",
    23: "Parallel module fault", 24: "Short circuit protection did not release",
    25: "Discharge current too high (level 2)", 26: "Discharge current too high (level 3)",
    27: "Too cold to discharge", 28: "Locked remotely by GPS",
}
WARNINGS = {
    0: "Warning: temperature high", 1: "Warning: temperature low",
    2: "Warning: temperatures too far apart", 3: "Warning: cell voltage high",
    4: "Warning: cell voltage low", 5: "Warning: discharge current high",
    6: "Warning: charge current high", 7: "Warning: temperature probe fault",
    8: "Warning: charger communication lost", 10: "Warning: heating relay fault",
    11: "Warning: charger fault", 12: "Warning: heating at low temperature failed",
    13: "Warning: heater fault",
}
# key in the settings table, name, unit, decimals ("" and None: a switch)
SETTINGS = [
    ("cell_count", "Cell count", "", 0),
    ("nominal_capacity", "Nominal capacity", "Ah", 0),
    ("charge_enabled", "Charge switch", "", None),
    ("discharge_enabled", "Discharge switch", "", None),
    ("balance_enabled", "Balancing switch", "", None),
    ("soc_100_v", "100 % voltage", "V", 3),
    ("soc_0_v", "0 % voltage", "V", 3),
    ("cell_rcv", "Requested charge voltage (RCV)", "V", 3),
    ("cell_rfv", "Requested float voltage (RFV)", "V", 3),
    ("rcv_time", "Requested charge duration (RCV)", "h", 1),
    ("rfv_time", "Requested float duration (RFV)", "h", 1),
    ("cell_ovp", "Cell over-voltage", "V", 3),
    ("cell_ovpr", "Cell over-voltage recovery", "V", 3),
    ("cell_uvp", "Cell under-voltage", "V", 3),
    ("cell_uvpr", "Cell under-voltage recovery", "V", 3),
    ("power_off_v", "Power-off voltage", "V", 3),
    ("smart_sleep_v", "Smart sleep voltage", "V", 3),
    ("balance_start", "Balancing start voltage", "V", 3),
    ("balance_trigger", "Balancing trigger difference", "V", 3),
    ("balance_max", "Maximum balancing current", "A", 1),
    ("charge_ocp", "Charge over-current", "A", 0),
    ("charge_ocp_delay", "Charge over-current delay", "s", 0),
    ("charge_ocp_release", "Charge over-current release", "s", 0),
    ("discharge_ocp", "Discharge over-current", "A", 0),
    ("discharge_ocp_delay", "Discharge over-current delay", "s", 0),
    ("discharge_ocp_release", "Discharge over-current release", "s", 0),
    ("short_circuit_delay", "Short circuit delay", "µs", 0),
    ("short_circuit_release", "Short circuit release", "s", 0),
    ("charge_otp", "Charge over-temperature", "°C", 0),
    ("charge_otpr", "Charge over-temperature recovery", "°C", 0),
    ("discharge_otp", "Discharge over-temperature", "°C", 0),
    ("discharge_otpr", "Discharge over-temperature recovery", "°C", 0),
    ("charge_utp", "Charge under-temperature", "°C", 0),
    ("charge_utpr", "Charge under-temperature recovery", "°C", 0),
    ("mos_otp", "MOS over-temperature", "°C", 0),
    ("mos_otpr", "MOS over-temperature recovery", "°C", 0),
    ("wire_offsets", "Cell connection resistance", "mΩ", 2),
    ("precharge_time", "Precharge duration", "s", 0),
    ("smart_sleep_hours", "Smart sleep delay", "h", 0),
    ("device_address", "Device address", "", 0),
    ("switch_0", "Heating switch", "", None),
    ("switch_1", "Temperature probes ignored", "", None),
    ("switch_2", "GPS heartbeat", "", None),
    ("switch_3", "Shared port used for RS485, not CAN", "", None),
    ("switch_4", "Screen always on", "", None),
    ("switch_5", "Dedicated charger detection", "", None),
    ("switch_6", "Smart sleep", "", None),
    ("switch_7", "Parallel current limiter disabled", "", None),
    ("switch_8", "Periodic data recording", "", None),
    ("switch_9", "Float charge mode", "", None),
]


def system_language() -> str:
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(name):
            return "fr" if os.environ[name].startswith("fr") else "en"
    return "fr" if (locale.getlocale()[0] or "").startswith("fr") else "en"


language = system_language()


def t(text: str, **values) -> str:
    chosen = FRENCH.get(text, text) if language == "fr" else text
    return chosen.format(**values) if values else chosen


def number(value: float | None, unit: str = "", decimals: int = 0, signed: bool = False) -> str:
    """A figure with its unit, or a dash when it is not known."""
    if value is None:
        return "–"
    value = round(value, decimals) + 0.0  # + 0.0 turns -0.0 into 0.0
    text = f"{value:{'+' if signed and value else ''},.{decimals}f}"
    if language == "fr":
        text = text.replace(",", "\u202f").replace(".", ",")
    text = text.replace("-", "\u2212")
    return f"{text}\u00a0{unit}" if unit else text


def duration(seconds: int | None) -> str:
    if seconds is None:
        return "–"
    minutes = seconds // 60
    if minutes >= 24 * 60:
        return t("{d} d {h} h", d=minutes // 1440, h=minutes % 1440 // 60)
    return t("{h} h {m} min", h=minutes // 60, m=minutes % 60)
