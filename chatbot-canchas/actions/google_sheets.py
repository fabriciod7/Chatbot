import os
import logging
from typing import Optional

import gspread
from google.oauth2.service_account import Credentials

logger = logging.getLogger(__name__)

SPREADSHEET_NAME = "Canchas Reservas"
RESERVAS_WORKSHEET = "Reservas"
CANCHAS_WORKSHEET = "Canchas"
CREDENTIALS_PATH = os.path.join(os.path.dirname(__file__), "..", "credentials", "service_account.json")
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# Mapeo interno de valores del slot a los valores en la pestaña Canchas
TIPO_MAP = {"futbol5": "F5", "futbol7": "F7"}


def _get_worksheet(worksheet_name: str) -> Optional[gspread.Worksheet]:
    if not os.path.exists(CREDENTIALS_PATH):
        logger.warning("Credenciales no encontradas en: %s", CREDENTIALS_PATH)
        return None
    try:
        creds = Credentials.from_service_account_file(CREDENTIALS_PATH, scopes=SCOPES)
        client = gspread.authorize(creds)
        return client.open(SPREADSHEET_NAME).worksheet(worksheet_name)
    except gspread.SpreadsheetNotFound:
        logger.error("Spreadsheet '%s' no encontrado.", SPREADSHEET_NAME)
    except gspread.WorksheetNotFound:
        logger.error("Worksheet '%s' no encontrada.", worksheet_name)
    except Exception as e:
        logger.error("Error al conectar con Google Sheets: %s", e)
    return None


def _canchas_por_tipo(tipo_slot: str) -> list:
    """
    Retorna lista de números de cancha (int) del tipo dado que estén disponibles.
    Una cancha está disponible si la última columna dice 'libre' (insensible a mayúsculas).
    Si la hoja solo tiene 2 columnas (Cancha | Tipo), se asume que todas están libres.
    """
    tipo_sheets = TIPO_MAP.get(tipo_slot, tipo_slot).upper()
    sheet = _get_worksheet(CANCHAS_WORKSHEET)
    if sheet is None:
        return []
    canchas = []
    for row in sheet.get_all_values()[1:]:  # skip header
        if len(row) < 2:
            continue
        if row[1].strip().upper() != tipo_sheets:
            continue
        # Si hay columna de estado, verificar que diga "libre"
        if len(row) >= 3 and row[-1].strip().lower() != "libre":
            continue
        try:
            canchas.append(int(row[0]))
        except ValueError:
            pass
    return canchas


def asignar_cancha(tipo_cancha: str, fecha: str, hora: str) -> Optional[int]:
    """
    Busca una cancha disponible del tipo dado para la fecha y hora.
    Retorna el número de cancha o None si todas están ocupadas.
    """
    canchas = _canchas_por_tipo(tipo_cancha)
    if not canchas:
        logger.warning("No se encontraron canchas del tipo '%s'.", tipo_cancha)
        return None

    sheet = _get_worksheet(RESERVAS_WORKSHEET)
    if sheet is None:
        return canchas[0]  # asumir disponible si no se puede verificar

    fecha_strip = fecha.strip()
    hora_strip = hora.strip()
    ocupadas = set()
    for row in sheet.get_all_values()[1:]:
        if len(row) < 6:
            continue
        cancha_fila, fecha_fila, hora_fila, _, _, estado = row[:6]
        if (
            fecha_fila.strip() == fecha_strip
            and hora_fila.strip() == hora_strip
            and estado.strip().lower() == "activa"
        ):
            try:
                ocupadas.add(int(cancha_fila))
            except ValueError:
                pass

    for num in canchas:
        if num not in ocupadas:
            logger.info("Cancha %d disponible para %s %s.", num, fecha, hora)
            return num

    logger.info("No hay canchas de tipo '%s' disponibles para %s %s.", tipo_cancha, fecha, hora)
    return None


def agregar_reserva(cancha_numero: int, fecha: str, hora: str, nombre: str, telefono: str) -> bool:
    """Agrega una reserva a la pestaña Reservas. Retorna True si fue exitoso."""
    sheet = _get_worksheet(RESERVAS_WORKSHEET)
    if sheet is None:
        return False
    try:
        col_a = sheet.col_values(1)
        next_row = len(col_a) + 1
        sheet.update(
            f"A{next_row}:F{next_row}",
            [[cancha_numero, fecha, hora, nombre, telefono, "Activa"]]
        )
        logger.info("Reserva agregada: cancha %d, %s %s, %s.", cancha_numero, fecha, hora, nombre)
        return True
    except Exception as e:
        logger.error("Error al agregar reserva: %s", e)
        return False


def consultar_reservas(nombre: str) -> list:
    """
    Busca reservas activas por nombre (case insensitive).
    Retorna lista de dicts con keys: cancha, fecha, hora.
    """
    sheet = _get_worksheet(RESERVAS_WORKSHEET)
    if sheet is None:
        return []
    try:
        reservas = []
        nombre_lower = nombre.strip().lower()
        for row in sheet.get_all_values()[1:]:
            if len(row) < 6:
                continue
            cancha, fecha, hora, nombre_fila, _, estado = row[:6]
            if nombre_fila.strip().lower() == nombre_lower and estado.strip().lower() == "activa":
                reservas.append({"cancha": cancha, "fecha": fecha, "hora": hora})
        logger.info("Consulta para '%s': %d reserva(s).", nombre, len(reservas))
        return reservas
    except Exception as e:
        logger.error("Error al consultar reservas: %s", e)
        return []


def consultar_horarios_disponibles(tipo_cancha: str, fecha: str) -> list:
    """
    Retorna lista de horarios disponibles (str 'HH:00') para el tipo y fecha dados.
    Un horario es disponible si queda al menos una cancha de ese tipo sin reserva activa.
    """
    canchas = _canchas_por_tipo(tipo_cancha)
    if not canchas:
        logger.warning("No hay canchas del tipo '%s'.", tipo_cancha)
        return []

    sheet = _get_worksheet(RESERVAS_WORKSHEET)
    if sheet is None:
        return [f"{h:02d}:00" for h in range(18, 24)]

    fecha_strip = fecha.strip()
    canchas_set = set(canchas)
    ocupadas_por_hora: dict = {}

    for row in sheet.get_all_values()[1:]:
        if len(row) < 6:
            continue
        cancha_fila, fecha_fila, hora_fila, _, _, estado = row[:6]
        if fecha_fila.strip() == fecha_strip and estado.strip().lower() == "activa":
            try:
                c = int(cancha_fila)
                if c in canchas_set:
                    ocupadas_por_hora.setdefault(hora_fila.strip(), set()).add(c)
            except ValueError:
                pass

    disponibles = []
    for h in range(18, 24):
        hora_str = f"{h:02d}:00"
        if len(ocupadas_por_hora.get(hora_str, set())) < len(canchas):
            disponibles.append(hora_str)

    logger.info(
        "Disponibilidad %s %s: %d horario(s).", tipo_cancha, fecha, len(disponibles)
    )
    return disponibles


def cancelar_reserva(nombre: str, fecha: str, hora: str, telefono: str) -> bool:
    """
    Marca como 'cancelada' la reserva activa que coincida con nombre, fecha, hora y teléfono.
    Retorna True si encontró y canceló, False si no encontró o hubo error.
    """
    sheet = _get_worksheet(RESERVAS_WORKSHEET)
    if sheet is None:
        return False
    try:
        nombre_lower = nombre.strip().lower()
        fecha_strip = fecha.strip()
        hora_strip = hora.strip()
        telefono_digits = "".join(c for c in telefono if c.isdigit())
        for idx, row in enumerate(sheet.get_all_values()[1:], start=2):
            if len(row) < 6:
                continue
            _, fecha_fila, hora_fila, nombre_fila, telefono_fila, estado = row[:6]
            telefono_fila_digits = "".join(c for c in telefono_fila if c.isdigit())
            if (
                nombre_fila.strip().lower() == nombre_lower
                and fecha_fila.strip() == fecha_strip
                and hora_fila.strip() == hora_strip
                and telefono_fila_digits == telefono_digits
                and estado.strip().lower() == "activa"
            ):
                sheet.update_cell(idx, 6, "cancelada")
                logger.info("Reserva cancelada: %s el %s %s (fila %d).", nombre, fecha, hora, idx)
                return True
        logger.info("No se encontró reserva activa para '%s' el %s %s.", nombre, fecha, hora)
        return False
    except Exception as e:
        logger.error("Error al cancelar reserva: %s", e)
        return False
