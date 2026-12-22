"""Base de datos de demostración (tienda online en SQLite) para probar sin registrarse."""

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings

from .external_db import DbTarget

DEMO_NAME = "Tienda demo"
DEMO_INFO = (
    "Base de datos de una tienda online. 'pedidos.estado' puede ser: pendiente, enviado, entregado o cancelado. "
    "El importe de un pedido es la suma de cantidad * precio_unitario de sus lineas_pedido. "
    "Los pedidos cancelados no cuentan como ventas. Los importes están en euros (€)."
)

SCHEMA = """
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


def build(path: Path, seed: int = 42) -> None:
    rnd = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)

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
    db.commit()
    db.close()
    tmp.replace(path)


def ensure_demo_db() -> Path:
    path = Path(settings.DEMO_DB_PATH)
    if not path.is_file():
        build(path)
    return path


def demo_target() -> DbTarget:
    return DbTarget(db_type="sqlite", database=str(ensure_demo_db()), name=DEMO_NAME, cache_key="schema:demo", trusted_path=True)
