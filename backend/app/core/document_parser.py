
from io import BytesIO
from zipfile import ZipFile, BadZipFile

from pypdf import PdfReader
from docx import Document
from docx.oxml.text.paragraph import CT_P
from docx.oxml.table import CT_Tbl
from docx.text.paragraph import Paragraph
from docx.table import Table


MAX_DOCX_UNPACKED_SIZE = 100 * 1024 * 1024


def extract_pdf(content: bytes) -> tuple[str, int, bool]:
    """
    Извлекает текст из PDF.
    Каждая страница получает собственный маркер.
    """

    try:
        reader = PdfReader(BytesIO(content), strict=False)

        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except Exception:
                decrypted = 0

            if decrypted == 0:
                raise ValueError("PDF защищён паролем.")

        page_count = len(reader.pages)

        if page_count == 0:
            raise ValueError("PDF не содержит страниц.")

        page_texts = []
        has_text = False

        for page_number, page in enumerate(
            reader.pages,
            start=1
        ):
            page_text = (page.extract_text() or "").strip()

            if page_text:
                has_text = True

            page_texts.append(
                f"--- СТРАНИЦА {page_number} ---\n{page_text}"
            )

        full_text = "\n\n".join(page_texts)

        return full_text, page_count, has_text

    except ValueError:
        raise

    except Exception as error:
        raise ValueError(
            "Не удалось прочитать PDF-файл."
        ) from error


def iter_docx_blocks(document):
    """
    Возвращает абзацы и таблицы DOCX
    в порядке их расположения.
    """

    for child in document.element.body.iterchildren():

        if isinstance(child, CT_P):
            yield Paragraph(child, document)

        elif isinstance(child, CT_Tbl):
            yield Table(child, document)


def extract_docx(content: bytes) -> tuple[str, None, bool]:
    """
    Извлекает текст из DOCX.

    Для каждого абзаца и таблицы сохраняется номер блока.
    Это позволит ИИ указывать источник найденной информации.
    """

    try:
        with ZipFile(BytesIO(content)) as archive:

            file_names = archive.namelist()

            if "word/document.xml" not in file_names:
                raise ValueError(
                    "Файл не является корректным DOCX-документом."
                )

            unpacked_size = sum(
                item.file_size
                for item in archive.infolist()
            )

            if unpacked_size > MAX_DOCX_UNPACKED_SIZE:
                raise ValueError(
                    "Слишком большой DOCX-документ после распаковки."
                )

        document = Document(BytesIO(content))

        parts = []

        for block_number, block in enumerate(
            iter_docx_blocks(document),
            start=1
        ):

            if isinstance(block, Paragraph):
                text = block.text.strip()

                if text:
                    parts.append(
                        f"--- БЛОК {block_number}: АБЗАЦ ---\n{text}"
                    )

            elif isinstance(block, Table):

                rows = []

                for row in block.rows:
                    cells = [
                        cell.text.strip()
                        for cell in row.cells
                    ]

                    rows.append(" | ".join(cells))

                table_text = "\n".join(rows)

                if table_text.strip():
                    parts.append(
                        f"--- БЛОК {block_number}: ТАБЛИЦА ---\n"
                        f"{table_text}"
                    )

        full_text = "\n\n".join(parts)

        return full_text, None, bool(full_text)

    except ValueError:
        raise

    except BadZipFile as error:
        raise ValueError(
            "Повреждённый DOCX-файл."
        ) from error

    except Exception as error:
        raise ValueError(
            "Не удалось прочитать DOCX-файл."
        ) from error


def extract_document(
    content: bytes,
    file_type: str
) -> tuple[str, int | None, bool]:
    """
    Выбирает парсер по типу файла.
    """

    if file_type == "pdf":
        return extract_pdf(content)

    if file_type == "docx":
        return extract_docx(content)

    raise ValueError(
        "Неподдерживаемый формат файла."
    )

