from io import BytesIO

import pytest
from fastapi import UploadFile

from app.message_avatar_storage import (
    InvalidMessageAvatar,
    delete_message_avatar_file,
    public_message_avatar_url,
    save_message_avatar_upload,
)


def upload(filename: str, content_type: str, content: bytes) -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content), headers={"content-type": content_type})


@pytest.mark.anyio
async def test_avatar_upload_saves_images_under_generated_safe_paths(tmp_path):
    stored = await save_message_avatar_upload(upload("头像.jpg", "image/jpeg", b"jpeg"), tmp_path)

    assert stored.relative_path.endswith(".jpg")
    assert (tmp_path / stored.relative_path).read_bytes() == b"jpeg"
    assert public_message_avatar_url(stored.relative_path).startswith("/admin/message-avatar-media/")


@pytest.mark.anyio
async def test_avatar_upload_rejects_invalid_empty_and_oversized_files_without_writing(tmp_path):
    invalid = [
        upload("fake.jpg", "text/plain", b"not-an-image"),
        upload("empty.png", "image/png", b""),
        upload("large.webp", "image/webp", b"x" * (10 * 1024 * 1024 + 1)),
    ]

    for item in invalid:
        with pytest.raises(InvalidMessageAvatar):
            await save_message_avatar_upload(item, tmp_path)

    assert list(tmp_path.rglob("*")) == []


def test_avatar_storage_rejects_path_traversal_and_deletes_only_requested_file(tmp_path):
    with pytest.raises(InvalidMessageAvatar):
        public_message_avatar_url("../outside.jpg")

    path = tmp_path / "saved.jpg"
    path.write_bytes(b"image")
    delete_message_avatar_file("saved.jpg", tmp_path)

    assert not path.exists()
