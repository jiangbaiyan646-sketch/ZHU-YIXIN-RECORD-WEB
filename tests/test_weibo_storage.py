import asyncio
from io import BytesIO

import pytest
from fastapi import UploadFile

from app.weibo_storage import InvalidWeiboMedia, delete_weibo_media, save_weibo_upload


def upload(filename: str, content_type: str, content: bytes = b"file") -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content), headers={"content-type": content_type})


def test_media_uploads_use_unique_account_post_paths_and_can_be_deleted(tmp_path):
    first = asyncio.run(save_weibo_upload(upload("photo.jpg", "image/jpeg"), "large", 7, tmp_path))
    second = asyncio.run(save_weibo_upload(upload("photo.jpg", "image/jpeg"), "large", 8, tmp_path))
    video = asyncio.run(save_weibo_upload(upload("clip.mp4", "video/mp4"), "small", 1, tmp_path))

    assert first.relative_path.startswith("large/7/")
    assert second.relative_path.startswith("large/8/")
    assert first.relative_path != second.relative_path
    assert video.kind == "video"
    assert (tmp_path / first.relative_path).is_file()

    delete_weibo_media(first.relative_path, tmp_path)

    assert not (tmp_path / first.relative_path).exists()
    assert (tmp_path / second.relative_path).is_file()


def test_invalid_file_type_is_rejected_without_writing_a_file(tmp_path):
    with pytest.raises(InvalidWeiboMedia):
        asyncio.run(save_weibo_upload(upload("danger.exe", "application/octet-stream"), "large", 7, tmp_path))
    with pytest.raises(InvalidWeiboMedia):
        asyncio.run(save_weibo_upload(upload("vector.svg", "image/svg+xml"), "large", 7, tmp_path))

    assert list(tmp_path.rglob("*")) == []


def test_media_upload_accepts_hyphenated_account_slug(tmp_path):
    item = asyncio.run(save_weibo_upload(upload("photo.jpg", "image/jpeg"), "account-1234abcd", 7, tmp_path))

    assert item.relative_path.startswith("account-1234abcd/7/")
