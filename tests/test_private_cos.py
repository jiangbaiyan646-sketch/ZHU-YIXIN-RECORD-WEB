from app import private_cos


def test_cos_credentials_ignore_pasted_whitespace(monkeypatch):
    import qcloud_cos

    monkeypatch.setenv("COS_SECRET_ID", "  example-id\r\n")
    monkeypatch.setenv("COS_SECRET_KEY", "\texample-key ")
    monkeypatch.setattr(qcloud_cos, "CosConfig", lambda **kwargs: kwargs)
    monkeypatch.setattr(qcloud_cos, "CosS3Client", lambda config: config)
    config = private_cos.client.__wrapped__()
    assert config["SecretId"] == "example-id"
    assert config["SecretKey"] == "example-key"
