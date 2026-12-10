import asyncio
from io import BytesIO

import pytest
from fastapi import UploadFile

from app.chronicle_storage import InvalidChronicleImage, delete_chronicle_image, save_chronicle_upload


def upload(filename: str, content_type: str, content: bytes = b"image") -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content), headers={"content-type": content_type})


def test_image_upload_is_saved_under_album_and_can_be_deleted(tmp_path):
    stored = asyncio.run(save_chronicle_upload(upload("photo.jpg", "image/jpeg"), 7, tmp_path))
    assert stored.relative_path.startswith("7/")
    assert (tmp_path / stored.relative_path).is_file()
    delete_chronicle_image(stored.relative_path, tmp_path)
    assert not (tmp_path / stored.relative_path).exists()


def test_invalid_or_empty_image_is_rejected_without_writing(tmp_path):
    with pytest.raises(InvalidChronicleImage):
        asyncio.run(save_chronicle_upload(upload("notes.txt", "text/plain"), 7, tmp_path))
    with pytest.raises(InvalidChronicleImage):
        asyncio.run(save_chronicle_upload(upload("blank.png", "image/png", b""), 7, tmp_path))
    assert list(tmp_path.rglob("*")) == []
