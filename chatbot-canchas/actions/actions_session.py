import logging
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Text

from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.events import (
    ActiveLoop,
    ReminderScheduled,
    SessionStarted,
    ActionExecuted,
    SlotSet,
)
from rasa_sdk.types import DomainDict

logger = logging.getLogger(__name__)


INSULTOS_PALABRAS = frozenset({
    "puto", "putos", "puta", "putas", "putito", "putita",
    "trolo", "trolos", "trola", "trolas",
    "boludo", "boludos", "boluda", "boludas", "boludazo",
    "pelotudo", "pelotudos", "pelotuda", "pelotudas", "pelotudazo",
    "tarado", "tarados", "tarada", "taradas",
    "imbecil", "imbeciles", "estupido", "estupida", "estupidos", "estupidas",
    "idiota", "idiotas", "forro", "forros", "forra", "forras",
    "pajero", "pajeros", "pajera",
    "garca", "garcas", "garcha", "garchas",
    "sorete", "soretes", "careta", "caretas",
    "ortiba", "orto",
    "cagon", "cagones", "cagona",
    "mogolico", "mogolica", "retrasado", "retrasada",
    "tonto", "tonta", "tontos", "tontas",
    "cornudo", "cornuda",
    "rata", "ratas", "basura", "mierda", "mierdas",
    "inutil", "inutiles", "inservible",
    "hdp", "lpm", "lpmqtp", "lcdtm", "ctm",
    "callate", "callense", "tomatela", "andate", "raja",
    "chupala", "chupame", "chupenmela",
    "down", "subnormal",
    "puchete", "pelotudaso",
})

INSULTOS_FRASES = (
    "hijo de puta", "hijos de puta", "hija de puta",
    "concha de tu madre", "concha de tu hermana", "concha de la lora",
    "puta madre", "puta que te pario", "puta que te parió",
    "andate a la mierda", "andate al carajo", "andate a cagar",
    "andate a freir churros", "andate a freír churros",
    "me cago en", "te cago a", "te re cago",
    "chupame la pija", "chupame el pico", "chupame las bolas",
    "no servis para nada", "no servís para nada", "no servis",
    "de mierda", "la concha", "la puta",
    "raja de aca", "rajá de acá",
    "cerra el orto", "cerrá el orto",
    "cagaste fuego", "sos un",
    "bot de mierda", "chatbot de mierda",
    "pelotudo de mierda", "boludo de mierda", "tarado de mierda",
)


def _normalizar(texto: str) -> str:
    if not texto:
        return ""
    nfkd = unicodedata.normalize("NFKD", texto)
    sin_acentos = "".join(c for c in nfkd if not unicodedata.combining(c))
    return sin_acentos.lower().strip()


def detectar_insulto(texto: str) -> bool:
    if not texto:
        return False
    norm = _normalizar(texto)
    if not norm:
        return False
    for frase in INSULTOS_FRASES:
        if frase in norm:
            return True
    palabras = set(re.findall(r"[\wñ]+", norm))
    return bool(palabras & INSULTOS_PALABRAS)


def _texto_usuario(tracker: Tracker) -> str:
    msg = tracker.latest_message or {}
    return str(msg.get("text") or "")


def _slots_limpieza_reserva() -> List[Dict[Text, Any]]:
    return [
        SlotSet("tipo_cancha", None),
        SlotSet("fecha", None),
        SlotSet("hora", None),
        SlotSet("nombre_reserva", None),
        SlotSet("telefono", None),
        SlotSet("cancha_asignada", None),
    ]


def _reminder_inactividad() -> ReminderScheduled:
    """Crea un reminder de inactividad de 120s que se cancela si el usuario escribe."""
    trigger_time = datetime.now(tz=timezone.utc) + timedelta(seconds=120)
    return ReminderScheduled(
        intent_name="EXTERNAL_reminder",
        trigger_date_time=trigger_time,
        name="inactivity_reminder",
        kill_on_user_message=True,
    )


def eventos_bloqueo_insulto(dispatcher: CollectingDispatcher) -> List[Dict[Text, Any]]:
    dispatcher.utter_message(response="utter_bloqueo_insulto")
    return [
        SlotSet("chat_blocked", True),
        ActiveLoop(None),
        *_slots_limpieza_reserva(),
    ]


class ActionSessionStart(Action):
    """Envía mensaje de bienvenida e inicia el timer de inactividad."""

    def name(self) -> Text:
        return "action_session_start"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        dispatcher.utter_message(response="utter_bienvenida")
        return [SessionStarted(), ActionExecuted("action_listen"), _reminder_inactividad()]


class ActionHandleChitchat(Action):
    """Maneja chitchat: bloquea si hay insulto, sino responde con chitchat."""

    def name(self) -> Text:
        return "action_handle_chitchat"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        texto = _texto_usuario(tracker)
        if not texto.strip():
            return []

        if detectar_insulto(texto):
            return eventos_bloqueo_insulto(dispatcher)

        dispatcher.utter_message(response="utter_chitchat_reconducir")
        return [_reminder_inactividad()]


class ActionHandleOutOfScope(Action):
    """Maneja out_of_scope / nlu_fallback / afirmar / negar fuera de contexto."""

    def name(self) -> Text:
        return "action_handle_out_of_scope"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        texto = _texto_usuario(tracker)
        if not texto.strip():
            return []

        if detectar_insulto(texto):
            return eventos_bloqueo_insulto(dispatcher)

        dispatcher.utter_message(response="utter_chitchat_reconducir")
        return [_reminder_inactividad()]


class ActionBloquearChatInsulto(Action):
    """Bloquea inmediatamente la conversación al detectar un insulto."""

    def name(self) -> Text:
        return "action_bloquear_chat_insulto"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        return eventos_bloqueo_insulto(dispatcher)


class ActionChatFinalizado(Action):
    """Responde con el mensaje de conversación finalizada cuando el chat está bloqueado."""

    def name(self) -> Text:
        return "action_chat_finalizado"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        dispatcher.utter_message(response="utter_chat_finalizado")
        return [
            SlotSet("chat_blocked", True),
            ActiveLoop(None),
        ]


class ActionSetReminder(Action):
    """Programa manualmente un recordatorio de inactividad de 120 segundos."""

    def name(self) -> Text:
        return "action_set_reminder"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        trigger_time = datetime.now(tz=timezone.utc) + timedelta(seconds=120)
        logger.info("Recordatorio de inactividad programado para %s.", trigger_time)
        reminder = ReminderScheduled(
            intent_name="EXTERNAL_reminder",
            trigger_date_time=trigger_time,
            name="inactivity_reminder",
            kill_on_user_message=True,
        )
        return [reminder, SlotSet("reminder_set", True)]

#El warning de inactividad esta implementado, pero hay conflicto con rasa.
#rasa shell no muestra mensajes enviados por el servidor de forma asíncrona.
class ActionTimeoutWarning(Action):
    """Avisa al usuario por inactividad y programa cierre de sesión en 60 segundos."""

    def name(self) -> Text:
        return "action_timeout_warning"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        dispatcher.utter_message(
            text="¿Seguís ahí? Si no me respondés en un momento, voy a cerrar la conversación."
        )
        trigger_time = datetime.now(tz=timezone.utc) + timedelta(seconds=60)
        reminder = ReminderScheduled(
            intent_name="timeout_close",
            trigger_date_time=trigger_time,
            name="timeout_close_reminder",
            kill_on_user_message=True,
        )
        logger.info("Recordatorio de cierre de sesión programado para %s.", trigger_time)
        return [reminder]


class ActionSessionClose(Action):
    """Cierra la sesión por inactividad y limpia todos los slots relevantes."""

    def name(self) -> Text:
        return "action_session_close"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: DomainDict,
    ) -> List[Dict[Text, Any]]:
        dispatcher.utter_message(
            text="Cierro la conversación por inactividad. ¡Cuando quieras, escribime de nuevo!"
        )
        return [
            *_slots_limpieza_reserva(),
            SlotSet("chat_blocked", False),
            SlotSet("reminder_set", False),
        ]
