## 1. Diseño Conversacional (DC) y Experiencia de Usuario
El DC no es solo escribir respuestas; es gestionar la carga cognitiva y la fricción en la automatización.

* **Asistente Virtual (AV):** Diseñado para el *Personal Flow*, enfocado en la reducción de carga operativa mediante la automatización de consultas recurrentes.
* **Segmentación del Bot:** Un chatbot profesional se divide en áreas lógicas: **Administración, Venta, Soporte y Retención**.
* **Human Handoff (TH):** Si la resolución automática falla, se debe garantizar el traspaso a un operador humano sin pérdida de contexto.

---

## 2. Arquitectura, Escalabilidad y Despliegue
Para que un sistema sea robusto, debe contemplar:

* **V(I) = ∞ (Variedad de Intenciones):** El lenguaje humano es infinito. El sistema debe ser capaz de mapear infinitas formas de decir lo mismo a una intención concreta.
* **Logging:** Registro exhaustivo de cada turno de conversación para análisis de KPIs y reentrenamiento del modelo.
* **Deploy:** Integración en canales (WhatsApp, Web) asegurando tiempos de respuesta mínimos.

---

## 3. Gestión de Tiempos y Contexto (t1, t2, t3)
La eficiencia del bot depende de cuánto sabe del usuario al iniciar la charla:

* **t1 (Cold Start):** El bot no tiene información previa. Debe recolectar datos básicos (nombre, ID, motivo).
* **t2 (Warm Start):** El sistema ya cuenta con datos del usuario extraídos de una base de datos (nombre, mail, historial). La conversación es personalizada desde el inicio.
* **t3 (Persistencia / Asincronía):** Es el tiempo de **contexto extendido**. Se refiere a cuando el bot retoma una conversación después de un largo período o gestiona tareas de fondo que requieren una respuesta posterior al usuario. También se asocia a la capacidad del bot de "recordar" preferencias de sesiones pasadas.

---

## 4. Definiciones Técnicas Relevantes

### ¿Qué es el "Par" en Chatbot?
Se refiere a los **Pares Adyacentes** (Adjacent Pairs). Son secuencias de interacción donde el primer turno obliga a un segundo turno específico:
* *Saludo -> Saludo*
* *Pregunta -> Respuesta*
* *Queja -> Disculpa/Solución*
En IA generativa, también se conoce como el par **Prompt/Completion**.

### Conceptos del Diagrama
* **Chitchat:** Interacciones de cortesía o charla informal. Es vital para la "humanización", pero debe ser breve para no consumir recursos (tokens) innecesarios.
* **TH (Transfer to Human):** El nodo de salida hacia un operador físico.
* **Router Orquestador:** Un módulo lógico que decide, antes de procesar lenguaje complejo, si el mensaje es basura, un saludo, una emergencia o una consulta de negocio.

---

## 5. El Flujo de Resolución (Loop de Intención)
El sistema opera en un ciclo de n iteraciones:
1.  **Entrada:** Saludo + Consulta.
2.  **Bucle [Análisis -> Clasificación -> Acción -> Respuesta]:** Este proceso se repite si el usuario añade información o si el bot requiere aclaraciones.
3.  **Límite n:** Si después de n intentos no hay resolución exitosa, el sistema deriva automáticamente a un humano para evitar la frustración del usuario.

 **Optimización de Recursos (Timer):** Es crítico implementar un temporizador. Si el usuario deja de responder, el bot debe ejecutar un "Cierre" automático para liberar memoria y evitar que el contexto de la IA se ensucie con datos obsoletos.
 **Corte de conversacion:** Si el usuario responde cosas que no tienen que ver con la conversacion o intencion, el bot debe sacarlo de la conversacion.   

---

## 6. Diagrama de Arquitectura (Representación Textual)

```text
       [ BIENVENIDA ]
             |
             v
    [ ROUTER ORQUESTADOR ] ------------------> [ TH (Operador) ]
    /        |           \                             ^
   |         |            \                            |
   v         v             v                           |
[CIERRE] <- [CHITCHAT]   [ DETECTAR INTENCIÓN ] --------
                         (Uso de Prompt + LLM)
                           /           \\
                          v             v
                    [ VENTAS ]     [ SOPORTE ]