import logging
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Text

from rasa_sdk import Action, FormValidationAction, Tracker
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.events import SlotSet
from rasa_sdk.types import DomainDict

from actions.actions_session import detectar_insulto, _reminder_inactividad
from actions.google_sheets import (
    agregar_reserva,
    consultar_reservas,
    cancelar_reserva,
    asignar_cancha,
    consultar_horarios_disponibles,
)

logger = logging.getLogger(__name__)


def _bloqueo_si_insulto(
    tracker: Tracker, dispatcher: CollectingDispatcher, slot_actual: Text
) -> Optional[Dict[Text, Any]]:
    """Devuelve dict de slots que bloquea el chat si el último mensaje contiene un insulto."""
    texto = (tracker.latest_message or {}).get("text") or ""
    if not detectar_insulto(texto):
        return None
    dispatcher.utter_message(response="utter_bloqueo_insulto")
    return {
        "chat_blocked": True,
        "tipo_cancha": None,
        "fecha": None,
        "hora": None,
        "nombre_reserva": None,
        "telefono": None,
        "cancha_asignada": None,
        slot_actual: None,
    }


class ValidateReservaForm(FormValidationAction):
    """Valida los slots del formulario de reserva."""

    def name(self) -> Text:
        return "validate_reserva_form"

    async def required_slots(
        self,
        domain_slots: List[Text],
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Text]:
        if tracker.get_slot("chat_blocked"):
            return []
        return domain_slots

    def validate_tipo_cancha(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        bloqueo = _bloqueo_si_insulto(tracker, dispatcher, "tipo_cancha")
        if bloqueo:
            return bloqueo
        value = str(slot_value).lower().strip()

        # Ignorar valores con 5+ dígitos consecutivos (teléfono, etc.)
        if re.search(r"\d{5,}", value):
            return {"tipo_cancha": tracker.get_slot("tipo_cancha")}

        patrones_5 = [r"\b5\b", r"futbol\s*5", r"f[uú]tbol\s*5", r"de\s*5", r"cinco"]
        patrones_7 = [r"\b7\b", r"futbol\s*7", r"f[uú]tbol\s*7", r"de\s*7", r"siete"]

        for patron in patrones_5:
            if re.search(patron, value):
                return {"tipo_cancha": "futbol5"}

        for patron in patrones_7:
            if re.search(patron, value):
                return {"tipo_cancha": "futbol7"}

        dispatcher.utter_message(
            text="Por favor indicá si es cancha de 5 o de 7."
        )
        return {"tipo_cancha": None}

    @staticmethod
    def _extraer_hora_de_texto(value: str) -> Optional[str]:
        """Extrae una hora válida (18-23) de texto libre. Retorna 'HH:00' o None."""
        # "8 de la tarde / noche", "8pm"
        m = re.search(r"(\d{1,2})\s*(de la noche|de la tarde|pm)", value)
        if m:
            h = int(m.group(1))
            if h < 12:
                h += 12
            if 18 <= h <= 23:
                return f"{h:02d}:00"

        # "a las 18", "las 18", "a las 18 hs"
        m = re.search(r"(?:a\s+)?las?\s+(\d{1,2})", value)
        if m:
            h = int(m.group(1))
            if 18 <= h <= 23:
                return f"{h:02d}:00"

        # "20:00", "20:30"
        m = re.search(r"(\d{1,2}):(\d{2})", value)
        if m:
            h = int(m.group(1))
            if 18 <= h <= 23:
                return f"{h:02d}:00"

        # "20hs", "20h", "20 horas"
        m = re.search(r"(?<!\d)(\d{1,2})\s*(?:hs?\.?|hrs?\.?|horas?)(?!\d)", value)
        if m:
            h = int(m.group(1))
            if 18 <= h <= 23:
                return f"{h:02d}:00"

        return None

    def validate_fecha(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        from datetime import datetime as dt

        bloqueo = _bloqueo_si_insulto(tracker, dispatcher, "fecha")
        if bloqueo:
            return bloqueo
        value = str(slot_value).strip().lower()
        hoy = date.today()

        def _check_no_pasada(parsed: date) -> Optional[Dict[Text, Any]]:
            if parsed < hoy:
                dispatcher.utter_message(
                    text=f"La fecha {parsed.strftime('%d/%m/%Y')} ya pasó. "
                         f"Por favor indicá una fecha de hoy en adelante."
                )
                return {"fecha": None}
            return {"fecha": parsed.strftime("%Y-%m-%d")}

        def _with_hora(result: Dict[Text, Any]) -> Dict[Text, Any]:
            """Si el mensaje también contiene una hora válida y hora no está seteada, la incluye."""
            if result.get("fecha") and tracker.get_slot("hora") is None:
                hora = self._extraer_hora_de_texto(value)
                if hora:
                    result["hora"] = hora
            return result

        # Palabras clave exactas
        if re.search(r"\bhoy\b", value):
            return _with_hora({"fecha": hoy.strftime("%Y-%m-%d")})
        if re.search(r"\bpasado\s+ma[ñn]ana\b", value):
            return _with_hora({"fecha": (hoy + timedelta(days=2)).strftime("%Y-%m-%d")})
        if re.search(r"\bma[ñn]ana\b", value):
            return _with_hora({"fecha": (hoy + timedelta(days=1)).strftime("%Y-%m-%d")})

        # YYYY-MM-DD
        try:
            parsed = date.fromisoformat(value)
            result = _check_no_pasada(parsed) or {"fecha": None}
            return _with_hora(result)
        except ValueError:
            pass

        # DD/MM/YYYY o DD-MM-YYYY (busca el patrón dentro del texto)
        m = re.search(r"(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})", value)
        if m:
            day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if year < 100:
                year += 2000
            try:
                parsed = date(year, month, day)
                result = _check_no_pasada(parsed) or {"fecha": None}
                return _with_hora(result)
            except ValueError:
                pass

        # DD/MM sin año
        m = re.search(r"(\d{1,2})[/\-](\d{1,2})(?![/\-\d])", value)
        if m:
            day, month = int(m.group(1)), int(m.group(2))
            year = hoy.year
            try:
                parsed = date(year, month, day)
                if parsed < hoy:
                    parsed = date(year + 1, month, day)
                result = _check_no_pasada(parsed) or {"fecha": None}
                return _with_hora(result)
            except ValueError:
                pass

        # Nombres de días: "el lunes", "el sábado", etc.
        dias_semana = {
            "lunes": 0, "martes": 1, "miercoles": 2, "miércoles": 2,
            "jueves": 3, "viernes": 4, "sabado": 5, "sábado": 5, "domingo": 6,
        }
        for nombre, weekday in dias_semana.items():
            if re.search(rf"\b{nombre}\b", value):
                dias_hasta = (weekday - hoy.weekday()) % 7
                if dias_hasta == 0:
                    dias_hasta = 7
                return _with_hora({"fecha": (hoy + timedelta(days=dias_hasta)).strftime("%Y-%m-%d")})

        dispatcher.utter_message(
            text="No entendí la fecha. Por favor indicá la fecha en formato DD/MM/AAAA "
                 "o escribí 'hoy', 'mañana' o el día de la semana (lunes, martes, etc.)."
        )
        return {"fecha": None}

    def validate_hora(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        bloqueo = _bloqueo_si_insulto(tracker, dispatcher, "hora")
        if bloqueo:
            return bloqueo
        value = str(slot_value).strip().lower()

        # Solo mostrar mensajes de error cuando el form está pidiendo hora activamente.
        # Si hora fue extraída por accidente (ej: "5" de "cancha de 5"), rechazar silenciosamente.
        is_asking_hora = tracker.get_slot("requested_slot") == "hora"

        # Si el form no está pidiendo hora activamente, preservar siempre el valor existente
        # (evita que el teléfono u otro input extraído por NLU la sobreescriba o resetee).
        if not is_asking_hora:
            return {"hora": tracker.get_slot("hora")}

        _MSG_INVALIDA = (
            "Por favor indicá una hora válida entre las 18 y las 23 hs "
            "(podés escribir: 20, 20hs o 20:00)."
        )

        def _reject(msg: str = "") -> Dict[Text, Any]:
            if is_asking_hora and msg:
                dispatcher.utter_message(text=msg)
            return {"hora": None}

        # Valores con 5+ dígitos (teléfono, etc.): preservar hora existente si es válida
        if re.search(r"\d{5,}", value):
            existing = tracker.get_slot("hora")
            if existing and re.fullmatch(r"\d{2}:00", str(existing)):
                return {"hora": existing}
            return _reject()

        hora_str: Optional[str] = None

        # Coloquialismos
        for palabra, h in (("mediodia", 12), ("mediodía", 12), ("medianoche", 0)):
            if palabra in value and 18 <= h <= 23:
                hora_str = f"{h:02d}:00"
                break

        # "8 de la tarde / noche", "8pm"
        if hora_str is None:
            m = re.search(r"(\d{1,2})\s*(de la noche|de la tarde|pm)", value)
            if m:
                h = int(m.group(1))
                if h < 12:
                    h += 12
                if 18 <= h <= 23:
                    hora_str = f"{h:02d}:00"

        # "8 de la mañana", "8am"
        if hora_str is None:
            m = re.search(r"(\d{1,2})\s*(de la ma[ñn]ana|am)", value)
            if m:
                h = int(m.group(1))
                if h == 12:
                    h = 0
                if 18 <= h <= 23:
                    hora_str = f"{h:02d}:00"

        # "a las 18", "las 18", "a las 18 hs"
        if hora_str is None:
            m = re.search(r"(?:a\s+)?las?\s+(\d{1,2})", value)
            if m:
                h = int(m.group(1))
                if 18 <= h <= 23:
                    hora_str = f"{h:02d}:00"

        # "20:00", "20:30"
        if hora_str is None:
            m = re.search(r"(\d{1,2}):(\d{2})", value)
            if m:
                h = int(m.group(1))
                if 18 <= h <= 23:
                    hora_str = f"{h:02d}:00"

        # "20hs", "20h", "20 horas"
        if hora_str is None:
            m = re.search(r"(?<!\d)(\d{1,2})\s*(?:hs?\.?|hrs?\.?|horas?)(?!\d)", value)
            if m:
                h = int(m.group(1))
                if 18 <= h <= 23:
                    hora_str = f"{h:02d}:00"

        # Número solo: "20"
        if hora_str is None:
            m = re.fullmatch(r"\s*(\d{1,2})\s*", value)
            if m:
                h = int(m.group(1))
                if 18 <= h <= 23:
                    hora_str = f"{h:02d}:00"

        if hora_str is None:
            return _reject(_MSG_INVALIDA)

        # Verificar disponibilidad siempre que reserva_form esté activo y tengamos fecha y tipo.
        in_reserva_form = tracker.active_loop.get("name") == "reserva_form" if tracker.active_loop else False
        if in_reserva_form:
            tipo_cancha = tracker.get_slot("tipo_cancha")
            fecha = tracker.get_slot("fecha")
            if tipo_cancha and fecha:
                if asignar_cancha(tipo_cancha, fecha, hora_str) is None:
                    horarios = consultar_horarios_disponibles(tipo_cancha, fecha)
                    libres = [
                        h for h in horarios
                        if h.split(":")[0].isdigit() and 18 <= int(h.split(":")[0]) <= 23
                    ]
                    tipo_display = "fútbol 5" if tipo_cancha == "futbol5" else "fútbol 7"
                    if libres:
                        dispatcher.utter_message(
                            text=(
                                f"Ese horario no está disponible. "
                                f"Los turnos libres de {tipo_display} para {fecha} son: "
                                f"{', '.join(libres)}. ¿Cuál preferís?"
                            )
                        )
                    else:
                        dispatcher.utter_message(
                            text=(
                                f"No hay canchas de {tipo_display} disponibles para {fecha}. "
                                f"¿Querés elegir otro día?"
                            )
                        )
                    return {"hora": None}

        return {"hora": hora_str}

    def validate_nombre_reserva(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        bloqueo = _bloqueo_si_insulto(tracker, dispatcher, "nombre_reserva")
        if bloqueo:
            return bloqueo
        value = str(slot_value).strip()
        prefijos = (
            "mi nombre es ", "el nombre es ", "a nombre de ", "a nombre del ",
            "soy el ", "soy la ", "me llamo ", "soy ",
            "para el ", "para la ", "para ", "del ", "de la ", "del la ", "de ",
            "es el ", "es la ", "es ",
        )
        valor_norm = value.lower()
        for prefijo in sorted(prefijos, key=len, reverse=True):
            if valor_norm.startswith(prefijo):
                value = value[len(prefijo):].strip(" ,.;:")
                break
        if len(value) >= 3:
            return {"nombre_reserva": value}
        dispatcher.utter_message(
            text="Por favor ingresá tu nombre completo (al menos 3 caracteres)."
        )
        return {"nombre_reserva": None}

    def validate_telefono(
        self,
        slot_value: Any,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> Dict[Text, Any]:
        bloqueo = _bloqueo_si_insulto(tracker, dispatcher, "telefono")
        if bloqueo:
            return bloqueo
        value = str(slot_value).strip()
        digits = re.sub(r"\D", "", value)
        if 8 <= len(digits) <= 12:
            return {"telefono": digits}
        dispatcher.utter_message(
            text="Por favor ingresá un número de teléfono válido (entre 8 y 12 dígitos)."
        )
        return {"telefono": None}


class ActionAskHora(Action):
    """Pregunta la hora mostrando primero los horarios disponibles leídos del sheet."""

    def name(self) -> Text:
        return "action_ask_hora"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        tipo_cancha = tracker.get_slot("tipo_cancha")
        fecha = tracker.get_slot("fecha")

        if tipo_cancha and fecha:
            horarios = consultar_horarios_disponibles(tipo_cancha, fecha)
            horarios_negocio = [
                h for h in horarios
                if h.split(":")[0].isdigit() and 18 <= int(h.split(":")[0]) <= 23
            ]
            tipo_display = "fútbol 5" if tipo_cancha == "futbol5" else "fútbol 7"

            if horarios_negocio:
                horas_str = "  •  ".join(horarios_negocio)
                dispatcher.utter_message(
                    text=(
                        f"Para {tipo_display} el {fecha}, los horarios disponibles son:\n"
                        f"{horas_str}\n"
                        f"¿A qué hora querés reservar? (podés escribir: 20, 20hs o 20:00)"
                    )
                )
            else:
                dispatcher.utter_message(
                    text=(
                        f"No hay canchas de {tipo_display} disponibles para el {fecha}. "
                        f"¿Querés elegir otro día o tipo de cancha?"
                    )
                )
        else:
            dispatcher.utter_message(
                text="¿A qué hora? Los turnos son cada hora, de 18:00 a 23:00 hs. (podés escribir: 20, 20hs o 20:00)"
            )

        return []


class ActionConfirmarReserva(Action):
    """Verifica disponibilidad y muestra resumen de la reserva para confirmación."""

    def name(self) -> Text:
        return "action_confirmar_reserva"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        if tracker.get_slot("chat_blocked"):
            return []
        tipo_cancha = tracker.get_slot("tipo_cancha")
        fecha = tracker.get_slot("fecha")
        hora = tracker.get_slot("hora")
        nombre = tracker.get_slot("nombre_reserva")

        cancha = asignar_cancha(tipo_cancha, fecha, hora)

        if cancha is not None:
            tipo_display = "fútbol 5" if tipo_cancha == "futbol5" else "fútbol 7"
            dispatcher.utter_message(
                text=(
                    f"¿Confirmás la reserva? Cancha {cancha} ({tipo_display}), "
                    f"el {fecha} a las {hora}hs a nombre de {nombre}."
                )
            )
            return [SlotSet("cancha_asignada", str(cancha)), _reminder_inactividad()]
        else:
            dispatcher.utter_message(
                text="Lo siento, no hay canchas disponibles para ese horario. ¿Querés elegir otro?"
            )
            return [_reminder_inactividad()]


class ActionGuardarReserva(Action):
    """Guarda la reserva en Google Sheets tras confirmación."""

    def name(self) -> Text:
        return "action_guardar_reserva"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        cancha_asignada = tracker.get_slot("cancha_asignada")
        fecha = tracker.get_slot("fecha")
        hora = tracker.get_slot("hora")
        nombre = tracker.get_slot("nombre_reserva")
        telefono = tracker.get_slot("telefono")

        if not cancha_asignada or not all([fecha, hora, nombre, telefono]):
            return []

        try:
            cancha_numero = int(cancha_asignada)
        except (TypeError, ValueError):
            return []

        exito = agregar_reserva(cancha_numero, fecha, hora, nombre, telefono)

        if exito:
            dispatcher.utter_message(response="utter_reserva_exitosa")
        else:
            dispatcher.utter_message(response="utter_reserva_fallida")

        return [
            SlotSet("tipo_cancha", None),
            SlotSet("fecha", None),
            SlotSet("hora", None),
            SlotSet("nombre_reserva", None),
            SlotSet("telefono", None),
            SlotSet("cancha_asignada", None),
            _reminder_inactividad(),
        ]


class ActionConsultarReserva(Action):
    """Consulta las reservas activas de un cliente por nombre."""

    def name(self) -> Text:
        return "action_consultar_reserva"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        nombre = tracker.get_slot("nombre_reserva")

        if not nombre:
            dispatcher.utter_message(
                text="¿A nombre de quién querés consultar las reservas?"
            )
            return []

        reservas = consultar_reservas(nombre)

        if reservas:
            lineas = [f"Reservas activas para {nombre}:"]
            for r in reservas:
                lineas.append(f"- Cancha {r['cancha']} el {r['fecha']} a las {r['hora']}hs")
            dispatcher.utter_message(text="\n".join(lineas))
        else:
            dispatcher.utter_message(response="utter_sin_reservas")

        return [_reminder_inactividad()]


class ValidateCancelarReservaForm(ValidateReservaForm):
    """Valida los slots del formulario de cancelación (nombre, fecha, hora, teléfono)."""

    def name(self) -> Text:
        return "validate_cancelar_reserva_form"


class ActionCancelarReserva(Action):
    """Cancela una reserva activa verificando nombre, fecha, hora y teléfono."""

    def name(self) -> Text:
        return "action_cancelar_reserva"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        nombre = tracker.get_slot("nombre_reserva")
        fecha = tracker.get_slot("fecha")
        hora = tracker.get_slot("hora")
        telefono = tracker.get_slot("telefono")

        exito = cancelar_reserva(nombre, fecha, hora, telefono)

        limpiar = [
            SlotSet("nombre_reserva", None),
            SlotSet("fecha", None),
            SlotSet("hora", None),
            SlotSet("telefono", None),
        ]

        if exito:
            dispatcher.utter_message(response="utter_cancelacion_exitosa")
        else:
            dispatcher.utter_message(response="utter_cancelacion_no_encontrada")

        return [*limpiar, _reminder_inactividad()]


class ValidateDisponibilidadForm(ValidateReservaForm):
    """Valida los slots del formulario de consulta de disponibilidad (tipo_cancha y fecha)."""

    def name(self) -> Text:
        return "validate_disponibilidad_form"


class ActionConsultarDisponibilidad(Action):
    """Muestra los horarios disponibles para el tipo de cancha y fecha dados."""

    def name(self) -> Text:
        return "action_consultar_disponibilidad"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        tipo_cancha = tracker.get_slot("tipo_cancha")
        fecha = tracker.get_slot("fecha")

        if not tipo_cancha or not fecha:
            dispatcher.utter_message(
                text="Decime el tipo de cancha (fútbol 5 o 7) y la fecha para consultar disponibilidad."
            )
            return []

        horarios = consultar_horarios_disponibles(tipo_cancha, fecha)
        tipo_display = "fútbol 5" if tipo_cancha == "futbol5" else "fútbol 7"

        if horarios:
            horas_str = ", ".join(horarios)
            dispatcher.utter_message(
                text=(
                    f"Para {tipo_display} el {fecha} hay disponibilidad en: {horas_str}. "
                    f"¿Querés reservar alguno de esos turnos?"
                )
            )
        else:
            dispatcher.utter_message(
                text=(
                    f"No hay canchas de {tipo_display} disponibles para el {fecha}. "
                    f"¿Querés consultar otra fecha?"
                )
            )

        return [
            SlotSet("tipo_cancha", None),
            SlotSet("fecha", None),
            _reminder_inactividad(),
        ]
