
import os
import django

# Initialize Django before importing models
os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE",
    "config.settings"
)

django.setup()

import json

from django.core import serializers
from django.db import connections, transaction
from django.core.management.color import no_style

from core.models import (
    Club,
    Player,
    Match,
    PlayerStatistics,
    Prediction,
)



FIXTURE_FILE = "kickiq_data.json"
BATCH_SIZE = 500

MODEL_ORDER = [
    Club,
    Player,
    Match,
    PlayerStatistics,
    Prediction,
]


def transfer_data():
    print("Reading fixture file...")

    with open(FIXTURE_FILE, "r", encoding="utf-8") as file:
        fixture_data = json.load(file)

    print(f"Total fixture records: {len(fixture_data)}")

    objects_by_model = {model: [] for model in MODEL_ORDER}

    print("Deserializing records...")

    for item in serializers.deserialize(
        "json",
        json.dumps(fixture_data),
        using="supabase",
    ):
        model = item.object.__class__

        if model in objects_by_model:
            objects_by_model[model].append(item.object)

    for model in MODEL_ORDER:
        print(f"{model.__name__}: {len(objects_by_model[model])}")

    # Preserve existing Prediction timestamps.
    predicted_at_field = Prediction._meta.get_field("predicted_at")
    original_auto_now_add = predicted_at_field.auto_now_add
    predicted_at_field.auto_now_add = False

    try:
        print("\nStarting Supabase transfer...")

        with transaction.atomic(using="supabase"):

            for model in MODEL_ORDER:
                objects = objects_by_model[model]

                if not objects:
                    continue

                print(f"\nInserting {model.__name__}...")

                manager = model.objects.using("supabase")

                for start in range(0, len(objects), BATCH_SIZE):
                    batch = objects[start:start + BATCH_SIZE]

                    manager.bulk_create(
                        batch,
                        batch_size=BATCH_SIZE,
                    )

                    completed = min(start + len(batch), len(objects))
                    print(f"  {completed}/{len(objects)} inserted")

            # Reset PostgreSQL sequences for explicit primary keys.
            connection = connections["supabase"]

            sequence_sql = connection.ops.sequence_reset_sql(
                no_style(),
                MODEL_ORDER,
            )

            with connection.cursor() as cursor:
                for sql in sequence_sql:
                    cursor.execute(sql)

        print("\nTransfer transaction committed successfully.")

    finally:
        predicted_at_field.auto_now_add = original_auto_now_add

    print("\nVerifying transferred records...")

    for model in MODEL_ORDER:
        count = model.objects.using("supabase").count()
        print(f"{model.__name__}: {count}")

    print("\nTransfer completed.")


if __name__ == "__main__":
    transfer_data()
