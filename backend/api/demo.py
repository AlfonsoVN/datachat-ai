"""Bases de datos de demostración (SQLite) para probar sin registrarse: tienda, colegio y clínica."""

import random
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from django.conf import settings

from .external_db import DbTarget

TIENDA_INFO = (
    "Base de datos de una tienda online. 'pedidos.estado' puede ser: pendiente, enviado, entregado o cancelado. "
    "El importe de un pedido es la suma de cantidad * precio_unitario de sus lineas_pedido. "
    "Los pedidos cancelados no cuentan como ventas. Los importes están en euros (€)."
)

TIENDA_SCHEMA = """
CREATE TABLE categorias (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE
);
CREATE TABLE productos (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    categoria_id INTEGER NOT NULL REFERENCES categorias(id),
    precio NUMERIC NOT NULL,
    stock INTEGER NOT NULL
);
CREATE TABLE clientes (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    ciudad TEXT NOT NULL,
    fecha_alta DATE NOT NULL
);
CREATE TABLE empleados (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    puesto TEXT NOT NULL,
    salario NUMERIC NOT NULL,
    fecha_contratacion DATE NOT NULL
);
CREATE TABLE pedidos (
    id INTEGER PRIMARY KEY,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id),
    empleado_id INTEGER REFERENCES empleados(id),
    fecha DATE NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('pendiente','enviado','entregado','cancelado'))
);
CREATE TABLE lineas_pedido (
    id INTEGER PRIMARY KEY,
    pedido_id INTEGER NOT NULL REFERENCES pedidos(id),
    producto_id INTEGER NOT NULL REFERENCES productos(id),
    cantidad INTEGER NOT NULL,
    precio_unitario NUMERIC NOT NULL
);
"""

CATEGORIAS = {
    "Electrónica": [("Auriculares inalámbricos", 59.9), ("Altavoz Bluetooth", 39.5), ("Smartwatch", 129.0), ("Tablet 10\"", 219.0), ("Cargador rápido USB-C", 19.9)],
    "Hogar": [("Cafetera espresso", 89.0), ("Lámpara de pie", 45.0), ("Juego de sartenes", 64.9), ("Aspiradora robot", 249.0), ("Set de toallas", 24.5)],
    "Deportes": [("Esterilla de yoga", 22.0), ("Mancuernas 10 kg", 35.0), ("Zapatillas running", 79.9), ("Botella térmica", 15.5), ("Bicicleta estática", 299.0)],
    "Libros": [("Novela negra", 18.9), ("Libro de cocina", 24.9), ("Guía de viajes", 21.0), ("Cómic", 14.5), ("Ensayo de historia", 22.5)],
    "Moda": [("Chaqueta impermeable", 69.0), ("Mochila urbana", 39.9), ("Gafas de sol", 29.0), ("Camiseta algodón", 12.9), ("Cinturón de piel", 25.0)],
    "Juguetes": [("Puzzle 1000 piezas", 16.9), ("Juego de mesa", 34.9), ("Bloques de construcción", 49.0), ("Peluche", 14.0)],
    "Alimentación": [("Aceite de oliva 1L", 9.5), ("Café en grano 1kg", 17.9), ("Chocolate negro", 3.5), ("Té verde", 6.9)],
}
NOMBRES = ["Lucía", "Hugo", "Martina", "Mateo", "Sofía", "Leo", "Julia", "Daniel", "Paula", "Pablo", "Valeria", "Álvaro",
           "Carmen", "Javier", "Elena", "Diego", "Sara", "Adrián", "Noa", "Marcos", "Irene", "Sergio", "Laura", "Iván"]
APELLIDOS = ["García", "Martínez", "López", "Sánchez", "Pérez", "Gómez", "Fernández", "Ruiz", "Díaz", "Moreno",
             "Álvarez", "Romero", "Navarro", "Torres", "Domínguez", "Vázquez", "Ramos", "Gil", "Serrano", "Molina"]
CIUDADES = ["Madrid", "Barcelona", "Valencia", "Sevilla", "Bilbao", "Málaga", "Zaragoza", "Valladolid", "Granada", "Vigo"]
PUESTOS = [("Atención al cliente", 24000), ("Logística", 26000), ("Comercial", 30000), ("Responsable de tienda", 38000)]


def _build_tienda(db: sqlite3.Connection, rnd: random.Random) -> None:
    db.executescript(TIENDA_SCHEMA)

    productos = []
    for cat_id, (cat, items) in enumerate(CATEGORIAS.items(), start=1):
        db.execute("INSERT INTO categorias VALUES (?, ?)", (cat_id, cat))
        for nombre, precio in items:
            productos.append((len(productos) + 1, nombre, cat_id, precio, rnd.randint(0, 150)))
    db.executemany("INSERT INTO productos VALUES (?, ?, ?, ?, ?)", productos)

    today = date(2026, 12, 1)
    clientes = []
    for i in range(1, 81):
        nombre = f"{rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)}"
        email = f"{nombre.lower().replace(' ', '.')}{i}@example.com".translate(str.maketrans("áéíóú", "aeiou"))
        alta = today - timedelta(days=rnd.randint(30, 900))
        clientes.append((i, nombre, email, rnd.choice(CIUDADES), alta.isoformat()))
    db.executemany("INSERT INTO clientes VALUES (?, ?, ?, ?, ?)", clientes)

    empleados = []
    for i in range(1, 13):
        puesto, base = rnd.choice(PUESTOS)
        alta = today - timedelta(days=rnd.randint(90, 2500))
        empleados.append((i, f"{rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)}", puesto, base + rnd.randint(0, 6) * 500, alta.isoformat()))
    db.executemany("INSERT INTO empleados VALUES (?, ?, ?, ?, ?)", empleados)

    linea_id = 0
    for pedido_id in range(1, 451):
        cliente = rnd.choice(clientes)
        alta = date.fromisoformat(cliente[4])
        fecha = alta + timedelta(days=rnd.randint(0, max(1, (today - alta).days)))
        dias = (today - fecha).days
        estado = rnd.choices(
            ["entregado", "enviado", "pendiente", "cancelado"],
            weights=[85, 5, 2, 8] if dias > 20 else [20, 40, 35, 5],
        )[0]
        db.execute("INSERT INTO pedidos VALUES (?, ?, ?, ?, ?)",
                   (pedido_id, cliente[0], rnd.randint(1, len(empleados)), fecha.isoformat(), estado))
        for producto in rnd.sample(productos, rnd.randint(1, 4)):
            linea_id += 1
            db.execute("INSERT INTO lineas_pedido VALUES (?, ?, ?, ?, ?)",
                       (linea_id, pedido_id, producto[0], rnd.choices([1, 2, 3], weights=[70, 22, 8])[0], producto[3]))


# --- Colegio -------------------------------------------------------------------

COLEGIO_INFO = (
    "Base de datos de un instituto de secundaria (ESO) del curso 2025-2026. 'alumnos.curso' va de 1 a 4 (1º a 4º de ESO) "
    "y 'grupo' es A o B. 'notas.evaluacion' es 1, 2 o 3 (trimestres) y 'nota' va de 0 a 10: se aprueba con 5 o más. "
    "'faltas.justificada' es 1 (sí) o 0 (no)."
)

COLEGIO_SCHEMA = """
CREATE TABLE profesores (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    departamento TEXT NOT NULL,
    fecha_alta DATE NOT NULL
);
CREATE TABLE asignaturas (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    curso INTEGER NOT NULL,
    profesor_id INTEGER NOT NULL REFERENCES profesores(id),
    horas_semana INTEGER NOT NULL
);
CREATE TABLE alumnos (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    curso INTEGER NOT NULL,
    grupo TEXT NOT NULL,
    fecha_nacimiento DATE NOT NULL,
    ciudad TEXT NOT NULL
);
CREATE TABLE notas (
    id INTEGER PRIMARY KEY,
    alumno_id INTEGER NOT NULL REFERENCES alumnos(id),
    asignatura_id INTEGER NOT NULL REFERENCES asignaturas(id),
    evaluacion INTEGER NOT NULL CHECK (evaluacion IN (1, 2, 3)),
    nota NUMERIC NOT NULL
);
CREATE TABLE faltas (
    id INTEGER PRIMARY KEY,
    alumno_id INTEGER NOT NULL REFERENCES alumnos(id),
    asignatura_id INTEGER NOT NULL REFERENCES asignaturas(id),
    fecha DATE NOT NULL,
    justificada INTEGER NOT NULL
);
"""

MATERIAS = [("Matemáticas", "Ciencias", 4), ("Lengua Castellana", "Lengua", 4), ("Inglés", "Idiomas", 3),
            ("Geografía e Historia", "Sociales", 3), ("Biología", "Ciencias", 3), ("Educación Física", "Educación Física", 2),
            ("Tecnología", "Tecnología", 2), ("Música", "Artes", 2)]
PUEBLOS = ["Sevilla", "Dos Hermanas", "Alcalá de Guadaíra", "Mairena del Aljarafe", "Tomares", "Camas"]


def _build_colegio(db: sqlite3.Connection, rnd: random.Random) -> None:
    db.executescript(COLEGIO_SCHEMA)
    departamentos = sorted({d for _, d, _ in MATERIAS})
    profesores = []
    for dep in departamentos:
        for _ in range(2):
            alta = date(2026, 9, 1) - timedelta(days=rnd.randint(200, 7000))
            profesores.append((len(profesores) + 1, f"{rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)}", dep, alta.isoformat()))
    db.executemany("INSERT INTO profesores VALUES (?, ?, ?, ?)", profesores)

    asignaturas = []
    for curso in range(1, 5):
        for materia, dep, horas in MATERIAS:
            prof = rnd.choice([p for p in profesores if p[2] == dep])
            asignaturas.append((len(asignaturas) + 1, materia, curso, prof[0], horas))
    db.executemany("INSERT INTO asignaturas VALUES (?, ?, ?, ?, ?)", asignaturas)

    alumnos = []
    for curso in range(1, 5):
        for grupo in "AB":
            for _ in range(rnd.randint(22, 27)):
                nacimiento = date(2026 - 12 - curso, 1, 1) + timedelta(days=rnd.randint(0, 364))
                alumnos.append((len(alumnos) + 1, f"{rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)} {rnd.choice(APELLIDOS)}",
                                curso, grupo, nacimiento.isoformat(), rnd.choice(PUEBLOS)))
    db.executemany("INSERT INTO alumnos VALUES (?, ?, ?, ?, ?, ?)", alumnos)

    notas, faltas = [], []
    inicio = date(2025, 9, 15)
    for alumno in alumnos:
        nivel = rnd.gauss(6.3, 1.5)  # cada alumno tiene su nivel; cada asignatura, su dificultad
        for asig in (a for a in asignaturas if a[2] == alumno[2]):
            dificultad = {"Matemáticas": -0.8, "Inglés": -0.4, "Educación Física": 1.0, "Música": 0.6}.get(asig[1], 0)
            for ev in (1, 2, 3):
                nota = min(10, max(0, round(rnd.gauss(nivel + dificultad + 0.2 * (ev - 1), 1.2), 1)))
                notas.append((len(notas) + 1, alumno[0], asig[0], ev, nota))
            for _ in range(rnd.choices([0, 1, 2, 3, 5], weights=[50, 25, 12, 8, 5])[0]):
                fecha = inicio + timedelta(days=rnd.randint(0, 250))
                while fecha.weekday() >= 5:
                    fecha += timedelta(days=1)
                faltas.append((len(faltas) + 1, alumno[0], asig[0], fecha.isoformat(), int(rnd.random() < 0.6)))
    db.executemany("INSERT INTO notas VALUES (?, ?, ?, ?, ?)", notas)
    db.executemany("INSERT INTO faltas VALUES (?, ?, ?, ?, ?)", faltas)


# --- Clínica -------------------------------------------------------------------

CLINICA_INFO = (
    "Base de datos de una clínica privada con varias especialidades. 'citas.estado' puede ser: programada, realizada, "
    "cancelada o no_presentado. Solo las citas realizadas tienen tratamientos. 'tratamientos.coste' está en euros (€) "
    "y lo paga la aseguradora del paciente o el propio paciente si 'aseguradora' es 'Privado'. Datos ficticios."
)

CLINICA_SCHEMA = """
CREATE TABLE medicos (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    especialidad TEXT NOT NULL,
    consulta INTEGER NOT NULL
);
CREATE TABLE pacientes (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    fecha_nacimiento DATE NOT NULL,
    sexo TEXT NOT NULL CHECK (sexo IN ('H', 'M')),
    ciudad TEXT NOT NULL,
    aseguradora TEXT NOT NULL
);
CREATE TABLE citas (
    id INTEGER PRIMARY KEY,
    paciente_id INTEGER NOT NULL REFERENCES pacientes(id),
    medico_id INTEGER NOT NULL REFERENCES medicos(id),
    fecha DATE NOT NULL,
    hora TEXT NOT NULL,
    motivo TEXT NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('programada', 'realizada', 'cancelada', 'no_presentado'))
);
CREATE TABLE tratamientos (
    id INTEGER PRIMARY KEY,
    cita_id INTEGER NOT NULL REFERENCES citas(id),
    descripcion TEXT NOT NULL,
    coste NUMERIC NOT NULL
);
"""

ESPECIALIDADES = {
    "Medicina general": (["Revisión anual", "Fiebre", "Dolor de garganta", "Análisis de sangre"], [("Consulta", 45), ("Analítica completa", 60)]),
    "Traumatología": (["Dolor de rodilla", "Esguince de tobillo", "Dolor lumbar"], [("Radiografía", 55), ("Infiltración", 120), ("Consulta", 70)]),
    "Dermatología": (["Revisión de lunares", "Acné", "Eccema"], [("Dermatoscopia", 80), ("Crioterapia", 95), ("Consulta", 65)]),
    "Cardiología": (["Revisión cardiológica", "Palpitaciones", "Hipertensión"], [("Electrocardiograma", 75), ("Ecocardiograma", 180)]),
    "Pediatría": (["Revisión del niño sano", "Vacunación", "Otitis"], [("Consulta", 50), ("Vacuna", 35)]),
    "Fisioterapia": (["Rehabilitación de rodilla", "Contractura cervical", "Dolor de espalda"], [("Sesión de fisioterapia", 40), ("Punción seca", 50)]),
}
ASEGURADORAS = ["Sanitas", "Adeslas", "Asisa", "DKV", "Mapfre", "Privado"]


def _build_clinica(db: sqlite3.Connection, rnd: random.Random) -> None:
    db.executescript(CLINICA_SCHEMA)
    medicos = []
    for esp in ESPECIALIDADES:
        for _ in range(2 if esp in ("Medicina general", "Fisioterapia") else 1):
            medicos.append((len(medicos) + 1, f"Dr/a. {rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)}", esp, 100 + len(medicos) + 1))
    db.executemany("INSERT INTO medicos VALUES (?, ?, ?, ?)", medicos)

    hoy = date(2026, 12, 1)
    pacientes = []
    for i in range(1, 151):
        nacimiento = hoy - timedelta(days=rnd.randint(365, 365 * 88))
        pacientes.append((i, f"{rnd.choice(NOMBRES)} {rnd.choice(APELLIDOS)}", nacimiento.isoformat(), rnd.choice("HM"),
                          rnd.choice(CIUDADES), rnd.choices(ASEGURADORAS, weights=[22, 22, 14, 12, 10, 20])[0]))
    db.executemany("INSERT INTO pacientes VALUES (?, ?, ?, ?, ?, ?)", pacientes)

    citas, tratamientos = [], []
    for _ in range(900):
        paciente = rnd.choice(pacientes)
        edad = (hoy - date.fromisoformat(paciente[2])).days // 365
        opciones = [m for m in medicos if (m[2] == "Pediatría") == (edad < 14)] or medicos
        medico = rnd.choice(opciones)
        fecha = hoy + timedelta(days=rnd.randint(-365, 30))
        while fecha.weekday() >= 5:
            fecha += timedelta(days=1)
        hora = f"{rnd.randint(9, 19):02d}:{rnd.choice(['00', '20', '40'])}"
        if fecha > hoy:
            estado = "programada"
        else:
            estado = rnd.choices(["realizada", "cancelada", "no_presentado"], weights=[84, 10, 6])[0]
        motivos, servicios = ESPECIALIDADES[medico[2]]
        cita_id = len(citas) + 1
        citas.append((cita_id, paciente[0], medico[0], fecha.isoformat(), hora, rnd.choice(motivos), estado))
        if estado == "realizada":
            for desc, coste in rnd.sample(servicios, rnd.randint(1, min(2, len(servicios)))):
                tratamientos.append((len(tratamientos) + 1, cita_id, desc, coste))
    citas.sort(key=lambda c: (c[3], c[4]))
    remap = {c[0]: i for i, c in enumerate(citas, start=1)}
    db.executemany("INSERT INTO citas VALUES (?, ?, ?, ?, ?, ?, ?)", [(remap[c[0]], *c[1:]) for c in citas])
    db.executemany("INSERT INTO tratamientos VALUES (?, ?, ?, ?)", [(t[0], remap[t[1]], t[2], t[3]) for t in tratamientos])


# --- Registro de bases de demostración ------------------------------------------


@dataclass(frozen=True)
class Dataset:
    key: str
    name: str
    icon: str
    description: str
    info: str
    suggestions: tuple[str, ...]
    builder: Callable[[sqlite3.Connection, random.Random], None]


DATASETS: dict[str, Dataset] = {
    d.key: d
    for d in (
        Dataset("tienda", "Tienda demo", "🛒", "Tienda online: productos, clientes, pedidos y ventas.", TIENDA_INFO, (
            "¿Cuáles son las 5 categorías que más facturan?",
            "¿Cuántos clientes hay por ciudad?",
            "Evolución de las ventas por mes en 2026",
            "¿Qué productos tienen menos de 10 unidades en stock?",
        ), _build_tienda),
        Dataset("colegio", "Instituto", "🎓", "Instituto de ESO: alumnos, asignaturas, notas y faltas.", COLEGIO_INFO, (
            "¿Cuál es la nota media de cada asignatura en 4º?",
            "¿Qué porcentaje de alumnos aprueba Matemáticas por curso?",
            "Los 10 alumnos con mejor media de la 3ª evaluación",
            "¿Cuántas faltas sin justificar hay por mes?",
        ), _build_colegio),
        Dataset("clinica", "Clínica", "🩺", "Clínica privada: pacientes, médicos, citas y tratamientos.", CLINICA_INFO, (
            "¿Cuántas citas ha tenido cada especialidad este año?",
            "Facturación por aseguradora",
            "¿Qué médico tiene más pacientes que no se presentan?",
            "Evolución mensual de las citas realizadas",
        ), _build_clinica),
    )
}
DEFAULT_DATASET = "tienda"


def build(path: Path, key: str = DEFAULT_DATASET, seed: int = 42) -> None:
    rnd = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    DATASETS[key].builder(db, rnd)
    db.commit()
    db.close()
    tmp.replace(path)


def dataset_path(key: str) -> Path:
    # La tienda conserva su ruta de siempre (settings.DEMO_DB_PATH).
    base = Path(settings.DEMO_DB_PATH)
    return base if key == DEFAULT_DATASET else base.with_name(f"demo_{key}.sqlite3")


def ensure_demo_db(key: str = DEFAULT_DATASET) -> Path:
    path = dataset_path(key)
    if not path.is_file():
        build(path, key)
    return path


def demo_target(key: str = DEFAULT_DATASET) -> DbTarget:
    d = DATASETS[key]
    return DbTarget(db_type="sqlite", database=str(ensure_demo_db(key)), name=d.name,
                    cache_key=f"schema:demo:{key}", trusted_path=True)
