from pymongo import AsyncMongoClient, ASCENDING


COLLECTIONS = [
    "students",
    "semesters",
    "subjects",
    "materials",
    "labs",
    "lab_relations",
]


def create_mongo_client(uri: str) -> AsyncMongoClient:
    return AsyncMongoClient(
        uri,
        serverSelectionTimeoutMS=5000
    )


async def initialize_database(database):
    # Создаём коллекции, которых ещё нет.
    existing = set(await database.list_collection_names())

    for collection_name in COLLECTIONS:
        if collection_name not in existing:
            await database.create_collection(collection_name)

    # Индекс для поиска обезличенного студента.
    await database.students.create_index(
        "telegram_key",
        unique=True,
        sparse=True
    )

    # Индексы для основных связей.
    await database.semesters.create_index("student_id")

    await database.subjects.create_index(
        [("student_id", ASCENDING), ("semester_id", ASCENDING)]
    )

    await database.materials.create_index("subject_id")

    await database.labs.create_index(
        [("subject_id", ASCENDING), ("sequence_index", ASCENDING)]
    )

    await database.lab_relations.create_index(
        [("first_lab_id", ASCENDING), ("second_lab_id", ASCENDING)],
        unique=True
    )
