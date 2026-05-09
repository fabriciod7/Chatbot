# Chatbot Canchas — Rasa + Google Sheets

Chatbot para reservas, consultas y cancelaciones de canchas de fútbol 5 y 7.  
**Alumnos:** Carrere Lautaro / Demartin Fabricio

---

## Requisitos previos

- Python **3.10.x**
- Cuenta de Google con el Spreadsheet **"Canchas Reservas"** configurado
- Archivo `credentials/service_account.json` (no se sube al repo)

---

## Configuración inicial (solo la primera vez)

### 1. Crear el entorno virtual

```bash
py -3.10 -m venv venv
```

### 2. Activar el entorno

**Windows:**
```bash
venv\Scripts\activate
```

**Linux / Mac:**
```bash
source venv/bin/activate
```

### 3. Instalar dependencias

```bash
pip install -r requirements.txt
```

### 4. Verificar credenciales de Google Sheets

Asegurate de tener `credentials/service_account.json` en la carpeta del proyecto.  
El archivo debe estar compartido con el email del Service Account como editor.

### 5. Entrenar el modelo (primera vez ~5 min)

```bash
rasa train
```

---

## Levantar el chatbot

Necesitás **dos terminales** abiertas (con el entorno virtual activado en ambas).

### Terminal 1 — Action server

```bash
venv\Scripts\activate
rasa run actions --port 5055
```

### Terminal 2 — Servidor Rasa (con API y CORS)

```bash
venv\Scripts\activate
rasa run --enable-api --cors "*"
```

---

## Estructura del Google Sheets

Spreadsheet: **"Canchas Reservas"** — [Abrir en Google Sheets](https://docs.google.com/spreadsheets/d/13rmQLvhByhpncd83L2ZrFnX9E1_x0p3e5tOs4OA22x0/edit?gid=0#gid=0)

**Pestaña "Reservas"** (columnas A-F):

| Cancha | Fecha | Hora | Nombre | Telefono | Estado |
|--------|-------|------|--------|----------|--------|
| 1 | 2026-04-20 | 20:00 | Juan Pérez | 1134567890 | activa |

**Pestaña "Canchas"** (columnas A-B):

| Cancha | Tipo |
|--------|------|
| 1 | F5 |
| 2 | F5 |
| 3 | F7 |

---

## Frontend Web

En vez de usar `rasa shell`, podés interactuar con el chatbot desde el navegador.

### Terminal 3 — Servidor estático

Desde la carpeta `chatbot-canchas/`:

```bash
python -m http.server 8080
```

Luego abrí en el navegador: **http://localhost:8080/frontend/**

> **Requisito:** Las terminales 1 y 2 deben estar corriendo antes de abrir el chat.

---

## Flujos disponibles

Reservacion de canchas
Cancelaciones de reservas
Informacion general del predio