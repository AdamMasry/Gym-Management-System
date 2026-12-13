import json
import shutil
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from training.models import Exercise, ExerciseImage

APP_DIR = Path(__file__).resolve().parents[2]
DATA_FILE = APP_DIR / "data" / "exercises.json"
IMAGE_DIR = APP_DIR / "static" / "exercises"


class Command(BaseCommand):
    help = "Loads the exercise library. It is safe to run more than once."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            help="Folder of a free-exercise-db clone. Copies its data and images into the project first.",
        )

    def handle(self, *args, **options):
        if options["source"]:
            self.copy_dataset(Path(options["source"]))
        if not DATA_FILE.exists():
            raise CommandError("training/data/exercises.json is missing. Run the command with --source first.")
        self.load(json.loads(DATA_FILE.read_text(encoding="utf-8")))

    def copy_dataset(self, source):
        source_file = source / "dist" / "exercises.json"
        if not source_file.exists():
            raise CommandError(f"{source_file} was not found.")
        items = []
        copied = 0
        for item in json.loads(source_file.read_text(encoding="utf-8")):
            if item["equipment"] not in Exercise.Equipment.values:
                continue
            images = []
            for image in item["images"]:
                image_file = source / "exercises" / image
                if not image_file.exists():
                    continue
                target = IMAGE_DIR / image
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(image_file, target)
                images.append(image)
                copied += 1
            items.append(
                {
                    "id": item["id"],
                    "name": item["name"].strip(),
                    "level": item["level"],
                    "equipment": item["equipment"],
                    "primaryMuscles": item["primaryMuscles"],
                    "secondaryMuscles": item["secondaryMuscles"],
                    "instructions": item["instructions"],
                    "images": images,
                }
            )
        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        DATA_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        self.stdout.write(f"Copied {len(items)} exercises and {copied} images into the project.")

    @transaction.atomic
    def load(self, items):
        # Exercises already in the library are skipped, so admin edits and hidden ones stay as they are.
        known_ids = set(Exercise.objects.exclude(source_id=None).values_list("source_id", flat=True))
        known_names = {name.lower() for name in Exercise.objects.values_list("name", flat=True)}
        exercises = []
        images = []
        for item in items:
            if item["id"] in known_ids or item["name"].lower() in known_names:
                continue
            known_names.add(item["name"].lower())
            exercise = Exercise(
                source_id=item["id"],
                name=item["name"],
                muscle_group=item["primaryMuscles"][0],
                secondary_muscles=item["secondaryMuscles"],
                equipment=item["equipment"],
                level=item["level"],
                steps="\n".join(" ".join(step.split()) for step in item["instructions"] if step.strip()),
            )
            exercises.append(exercise)
            for order, image in enumerate(item["images"]):
                images.append(ExerciseImage(exercise=exercise, static_path=f"exercises/{image}", order=order))
        Exercise.objects.bulk_create(exercises)
        ExerciseImage.objects.bulk_create(images)
        self.stdout.write(f"Added {len(exercises)} exercises, skipped {len(items) - len(exercises)}.")
