<div align="center">

<img src="frontend/public/fav.png" alt="" width="72" />

# DataChat AI

**Habla con tus bases de datos en cualquier idioma.** Conecta MySQL, PostgreSQL o SQLite, pregunta con tus propias palabras y la IA escribe el SQL, lo ejecuta de forma segura y te responde con datos, tablas y gráficos.

[![CI](https://github.com/AlfonsoVN/datachat-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/AlfonsoVN/datachat-ai/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)
![Angular](https://img.shields.io/badge/Angular-19-DD0031?logo=angular&logoColor=white)
![Groq](https://img.shields.io/badge/IA-Groq%20(gratis)-F55036)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)

**[▶ Probar la demo en vivo](https://datachat-ai-demo.onrender.com)** · sin registro: elige una base de ejemplo (tienda, instituto o clínica) o sube tu CSV, Excel o SQLite

<img src="docs/screenshots/chat-grafico.png" alt="Chat de DataChat AI respondiendo qué categorías facturan más, con la explicación y un gráfico de barras" width="900" />

</div>

## Qué hace

- 💬 **Pregunta con tus propias palabras, en cualquier idioma:** "¿Qué 5 categorías facturan más?", "Which city has the most customers?". Entiende el contexto de la conversación ("¿y de esas, cuál vende más unidades?") y **responde en el idioma de la pregunta** (español, inglés, francés…), aunque los datos estén en otro.
- 🧠 **SQL a partir de tu esquema real:** tablas, columnas, claves foráneas e incluso los valores de las columnas tipo estado o categoría, para que los filtros acierten (`'entregado'` y no `'Entregado'`).
- 🔁 **Se corrige sola:** si una consulta falla, la IA recibe el error y la reescribe.
- 📊 **Respuestas útiles:** una explicación con las cifras concretas, la tabla de resultados (exportable a CSV), un gráfico cuando tiene sentido y el SQL utilizado.
- 🛡️ **Segura por diseño:** las lecturas se ejecutan en **modo solo lectura a nivel de base de datos**, y cualquier cambio (INSERT, UPDATE, DELETE…) requiere tu confirmación explícita.
- 🔐 **Multiusuario:** cada usuario tiene sus conexiones y chats. Las contraseñas de las BD se guardan cifradas.
- 🧾 **Auditoría:** panel de administración con todo el SQL ejecutado, usuarios y estadísticas.
- 🛒 **Demo sin registro:** tres bases de ejemplo (tienda online, instituto y clínica) para probarlo al momento.
- 📄 **Prueba con tus datos:** sube un CSV, un Excel o una base SQLite (máx. 5 MB) y hazle 3 preguntas al día, sin cuenta.

## Capturas

| Respuestas con tablas | Confirmación antes de modificar datos |
|---|---|
| ![Respuesta con una tabla que describe las tablas de la base de datos de una clínica](docs/screenshots/chat-tabla.png) | ![Confirmación de una sentencia UPDATE antes de ejecutarla](docs/screenshots/confirmar-escritura.png) |

| Prueba con tu propio CSV o Excel | Modo oscuro |
|---|---|
| ![Pregunta sobre un CSV de ventas de una cafetería subido en la demo](docs/screenshots/subir-archivo.png) | ![Chat en modo oscuro con un gráfico de clientes por ciudad](docs/screenshots/chat-oscuro.png) |

| Inicio | Mis conexiones | Panel de administración |
|---|---|---|
| ![Inicio](docs/screenshots/home.png) | ![Conexiones](docs/screenshots/conexiones.png) | ![Admin](docs/screenshots/admin.png) |

<p align="center"><b>Adaptada a móvil</b><br /><br /><img src="docs/screenshots/movil.png" alt="La aplicación en un móvil, en modo claro y en modo oscuro" width="560" /></p>

## Cómo funciona

```mermaid
sequenceDiagram
    actor U as Usuario
    participant F as Angular
    participant B as Django API
    participant L as IA (Groq)
    participant D as Tu base de datos

    U->>F: "¿Clientes por ciudad?"
    F->>B: POST /conversations/{id}/ask/
    B->>D: Lee el esquema (en caché 5 min)
    B->>L: Esquema + contexto + historial + pregunta
    L-->>B: JSON {answer, sql, chart}
    B->>B: Valida: una sola sentencia, ¿lectura o escritura?
    alt Lectura
        B->>D: Ejecuta en transacción de SOLO LECTURA (límite de filas y timeout)
        D-->>B: Filas
        B->>L: Resume el resultado con los datos reales
        B-->>F: Respuesta + tabla + gráfico
    else Escritura
        B-->>F: SQL pendiente de confirmación
        U->>F: Pulsa "Ejecutar"
        F->>B: POST /messages/{id}/execute/
        B->>D: Ejecuta y registra en la auditoría
    end
```

## Seguridad

Conectar una IA a una base de datos real exige tomarse en serio qué puede ejecutar. El proyecto aplica varias capas:

| Riesgo | Medida |
|---|---|
| La IA genera algo destructivo | Las lecturas se ejecutan con `SET TRANSACTION READ ONLY` (PostgreSQL), `SET SESSION TRANSACTION READ ONLY` (MySQL) o `mode=ro` + `PRAGMA query_only` (SQLite). Aunque el SQL se clasificara mal, la BD rechaza la escritura. |
| Varias sentencias encadenadas (`SELECT 1; DROP …`) | Se analiza con `sqlparse` y solo se admite una sentencia. |
| Modificaciones no deseadas | Las escrituras se guardan *pendientes* en el servidor y se ejecutan por id de mensaje tras confirmar. El navegador nunca envía SQL. |
| Acceso a datos de otros usuarios | Cada conexión, chat y mensaje se filtra por su propietario en todos los endpoints. |
| Robo de credenciales | Las contraseñas de las BD se cifran con Fernet (`FIELD_ENCRYPTION_KEY`) y nunca se devuelven al cliente. |
| Leer ficheros del servidor con SQLite | Las rutas SQLite se limitan a `SQLITE_ALLOWED_DIRS`. |
| Ficheros subidos a la demo | Nunca se abren tal cual: sus tablas y filas se copian a una BD SQLite nueva (sin vistas, triggers ni expresiones del esquema original), de solo lectura, que caduca en 1 hora. Límites de tamaño, filas y descompresión (zip bombs), 3 preguntas al día por persona (IP), suba los ficheros que suba, y 6 subidas por hora. Si se sube el mismo fichero, se reutiliza. |
| XSS con datos de la BD o de la IA | Los resultados se pintan con plantillas de Angular. El Markdown escapa todo el HTML antes de dar formato. |
| Abuso | Límite de peticiones para el chat, la demo y el login. JWT con rotación y lista negra al cerrar sesión. |
| Consultas pesadas | Límite de filas (`SQL_MAX_ROWS`) y timeout (`SQL_TIMEOUT_SECONDS`). |

> 💡 Recomendación: conecta con un usuario de base de datos que tenga **solo permisos de lectura** si no necesitas modificar datos desde el chat.

> ⚠️ Privacidad: para generar y explicar las consultas se envían a Groq el esquema, unos pocos valores de muestra y un extracto de los resultados. No lo uses con datos que no puedan salir de tu organización.

## Puesta en marcha

**Requisitos:** Python 3.11 o superior, Node.js 20 o superior y una clave **gratuita** de Groq ([console.groq.com/keys](https://console.groq.com/keys)).

### Opción rápida (Windows)

```powershell
git clone https://github.com/AlfonsoVN/datachat-ai.git
cd datachat-ai
.\iniciar.ps1
```

El script crea el entorno de Python, instala las dependencias y genera `backend/.env` (solo te pide la clave de Groq). Después prepara la BD y la demo, arranca el backend y el frontend y abre http://localhost:4200.

### Manual (Windows, macOS, Linux)

```bash
# Backend
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # rellena SECRET_KEY, FIELD_ENCRYPTION_KEY y GROQ_API_KEY
python manage.py migrate
python manage.py create_demo_db
python manage.py createsuperuser     # usa tu email como username
python manage.py runserver 8000

# Frontend (otra terminal)
cd frontend
npm install
npm start                            # http://localhost:4200, que redirige /api al backend
```

Para generar las claves del `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"                               # SECRET_KEY
python -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"    # FIELD_ENCRYPTION_KEY
```

### Probarlo

1. Abre **/chat/demo**: funciona sin cuenta, es de solo lectura y en el selector puedes elegir otra base de ejemplo o subir tu propio fichero.
2. Regístrate y añade una conexión. Para probar escrituras sin riesgo, usa *SQLite* con el fichero `tienda_ejemplo.sqlite3`, una copia editable de la demo.
3. Con un usuario admin tienes además la pestaña **Admin**, con auditoría y gestión de usuarios.

## Configuración

Todas las opciones están en `backend/.env` (ver [`.env.example`](backend/.env.example)).

| Variable | Por defecto | Descripción |
|---|---|---|
| `GROQ_API_KEY` | — | Clave de la API de Groq (obligatoria) |
| `GROQ_FALLBACK_API_KEY` | — | Clave de reserva (opcional): se usa sola si Groq rechaza la principal, por ejemplo porque se ha revocado |
| `GROQ_MODEL` / `GROQ_FALLBACK_MODEL` | `openai/gpt-oss-120b` / `qwen/qwen3.8-27b` | El de respaldo se usa si el principal falla o alcanza el límite |
| `SECRET_KEY` | — | Clave de Django |
| `FIELD_ENCRYPTION_KEY` | derivada de `SECRET_KEY` | Clave Fernet para las contraseñas de las conexiones |
| `SQL_MAX_ROWS` / `SQL_TIMEOUT_SECONDS` | `500` / `15` | Límites de cada consulta |
| `SQLITE_ALLOWED_DIRS` | `sqlite_databases` | Carpetas permitidas para ficheros SQLite |
| `AI_SUMMARIZE_RESULTS` | `True` | Segunda llamada para explicar los resultados con datos reales |
| `THROTTLE_CHAT` / `THROTTLE_DEMO` / `THROTTLE_AUTH` | `60/hour` / `20/hour` / `20/hour` | Límites de peticiones (por IP) |
| `THROTTLE_DEMO_GLOBAL` | `500/day` | Tope total de preguntas a la demo, para proteger la cuota de Groq |
| `DEMO_ONLY` | `False` | Modo demo pública: solo las bases de ejemplo y la subida de ficheros, sin registro ni conexiones |
| `DEMO_UPLOAD_MAX_MB` / `DEMO_UPLOAD_QUESTIONS` / `DEMO_UPLOAD_TTL_MINUTES` | `5` / `3` / `60` | Ficheros subidos a la demo: tamaño máximo, preguntas al día por persona y minutos hasta que se borran |
| `THROTTLE_DEMO_UPLOAD` | `6/hour` | Subidas de ficheros a la demo (por IP) |
| `FRONTEND_DIST` | — | Carpeta del build de Angular para servirlo desde Django (un solo contenedor) |
| `NUM_PROXIES` | — | Proxies delante de la app (en Render, `1`), para limitar por la IP real |

## Desplegar la demo pública

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/AlfonsoVN/datachat-ai)

El [`Dockerfile`](Dockerfile) compila Angular y lo sirve desde Django con gunicorn y WhiteNoise, en modo `DEMO_ONLY`. El blueprint [`render.yaml`](render.yaml) lo despliega en el plan gratuito de Render: genera `SECRET_KEY` y solo pide `GROQ_API_KEY` (mejor una clave aparte de la de desarrollo).

Para que la demo siga funcionando si se revoca la clave, añade en Render una segunda clave como `GROQ_FALLBACK_API_KEY`. Además, el workflow [`demo-check.yml`](.github/workflows/demo-check.yml) hace cada 5 días una pregunta real a la demo y, si la IA no responde, sale en rojo y GitHub avisa por correo.

```bash
docker build -t datachat-demo .
docker run -p 8000:8000 -e SECRET_KEY=cambia-esto -e GROQ_API_KEY=gsk_... datachat-demo
```

La demo oficial está en **https://datachat-ai-demo.onrender.com**. En el plan gratuito el servicio se duerme tras 15 minutos sin visitas, y la primera carga tarda unos 30-60 s en despertar.

## Stack y estructura

| Capa | Tecnología |
|---|---|
| Frontend | Angular 19 (standalone, signals, control flow), Chart.js |
| API | Django 5.2, Django REST Framework, SimpleJWT |
| BD externas | SQLAlchemy 2 con PyMySQL y psycopg 3; `sqlparse` para validar |
| IA | Groq (API compatible con OpenAI), salida JSON estructurada |
| BD interna | SQLite |

```
├── backend/
│   ├── api/
│   │   ├── assistant.py     # Flujo pregunta → SQL → resultado → respuesta (prompts, reintento, resumen)
│   │   ├── external_db.py   # Conexión, esquema, ejecución en solo lectura
│   │   ├── sql_guard.py     # Clasificación lectura/escritura y validación
│   │   ├── llm.py           # Cliente de Groq con modelo de respaldo
│   │   ├── crypto.py        # Cifrado de contraseñas
│   │   ├── demo.py          # Bases de demostración (tienda, instituto, clínica)
│   │   ├── uploads.py       # Ficheros subidos a la demo -> BD SQLite temporal
│   │   ├── views.py · serializers.py · models.py · urls.py
│   │   └── tests.py
│   └── backend/settings.py
├── frontend/src/app/
│   ├── core/                # Modelos, autenticación (JWT + renovación), interceptor, servicios, guards
│   ├── shared/              # Navbar, modal de acceso, tabla, gráfico, Markdown, iconos
│   └── pages/               # Inicio, chat, conexiones, admin
└── iniciar.ps1
```

<details>
<summary><b>Endpoints de la API</b></summary>

| Método | Ruta | Descripción |
|---|---|---|
| POST | `/api/auth/register/` · `/login/` · `/refresh/` · `/logout/` | Autenticación JWT |
| GET, PATCH | `/api/auth/me/` | Usuario actual |
| CRUD | `/api/connections/` | Conexiones del usuario |
| POST | `/api/connections/test/` | Probar parámetros sin guardar |
| GET | `/api/connections/{id}/schema/` | Esquema de la BD |
| CRUD | `/api/conversations/?connection={id}` | Chats |
| POST | `/api/conversations/{id}/ask/` | Hacer una pregunta |
| POST | `/api/messages/{id}/execute/` · `/cancel/` | Confirmar o cancelar una escritura pendiente |
| GET, POST | `/api/demo/?dataset=` · `/api/demo/ask/` | Demo pública (bases de ejemplo o fichero subido) |
| POST, GET | `/api/demo/upload/` · `/api/demo/upload/{token}/` | Subir un CSV, Excel o SQLite a la demo |
| CRUD | `/api/admin/users/` | Gestión de usuarios (admin) |
| GET | `/api/admin/query-logs/` · `/api/admin/stats/` | Auditoría y estadísticas (admin) |

</details>

## Tests

```bash
cd backend && python manage.py test api
```

Cubren la clasificación del SQL, el bloqueo real de escrituras en modo lectura, el aislamiento entre usuarios, los permisos de admin, el cifrado de contraseñas, el flujo de confirmación y el reintento tras un error, con la IA simulada. GitHub Actions ejecuta los tests, el build del frontend y una prueba de humo de la imagen Docker en cada push.

## Próximos pasos

- [x] Imagen Docker y blueprint de Render para la demo pública
- [ ] PostgreSQL como BD interna para un despliegue completo con cuentas
- [ ] Respuestas en streaming
- [ ] Subir ficheros SQLite o CSV desde la interfaz
- [ ] Soporte para SQL Server
- [ ] Tests end-to-end del frontend

## Licencia

[MIT](LICENSE)

## Autor

Hecho por [AlfonsoVN](https://github.com/AlfonsoVN).
