import shutil

from django.conf import settings
from django.core.management.base import BaseCommand

from api.demo import DATASETS, DEFAULT_DATASET, build, dataset_path


class Command(BaseCommand):
    help = "(Re)crea las BD SQLite de demostración y una copia editable de la tienda en sqlite_databases/."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Sobrescribe también la copia editable")

    def handle(self, *args, **options):
        for key, dataset in DATASETS.items():
            path = dataset_path(key)
            build(path, key)
            self.stdout.write(self.style.SUCCESS(f"BD demo «{dataset.name}» creada en {path}"))
        copy = settings.SQLITE_ALLOWED_DIRS[0] / "tienda_ejemplo.sqlite3"
        if options["force"] or not copy.exists():
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(dataset_path(DEFAULT_DATASET), copy)
            self.stdout.write(self.style.SUCCESS(f"Copia editable en {copy}"))
