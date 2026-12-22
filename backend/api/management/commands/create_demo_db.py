import shutil

from django.conf import settings
from django.core.management.base import BaseCommand

from api.demo import build


class Command(BaseCommand):
    help = "(Re)crea la BD SQLite de demostración y una copia editable en sqlite_databases/."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Sobrescribe también la copia editable")

    def handle(self, *args, **options):
        build(settings.DEMO_DB_PATH)
        self.stdout.write(self.style.SUCCESS(f"BD demo creada en {settings.DEMO_DB_PATH}"))
        copy = settings.SQLITE_ALLOWED_DIRS[0] / "tienda_ejemplo.sqlite3"
        if options["force"] or not copy.exists():
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(settings.DEMO_DB_PATH, copy)
            self.stdout.write(self.style.SUCCESS(f"Copia editable en {copy}"))
