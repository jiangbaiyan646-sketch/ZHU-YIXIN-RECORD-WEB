"""Optional read-only COS redirects, restricted to original backup images."""
import os

PREFIXES = {'/uploads/':'quiz-media', '/weibo-media/':'weibo-media',
            '/chronicle-media/':'chronicle-media', '/admin/message-avatar-media/':'message-avatar-media'}


def signer(source):
    from qcloud_cos import CosConfig, CosS3Client
    client = CosS3Client(CosConfig(Region='ap-shanghai', Scheme='https',
        SecretId=os.environ['COS_SECRET_ID'], SecretKey=os.environ['COS_SECRET_KEY'],
        Token=os.getenv('COS_SESSION_TOKEN')))
    keys = {prefix + file.relative_to(source/group).as_posix(): file.relative_to(source).as_posix()
            for prefix, group in PREFIXES.items() for file in (source/group).rglob('*')
            if file.suffix.lower() in {'.jpg','.jpeg','.gif','.webp','.png'} and file.is_file()}

    def signed(path):
        key = keys.get(path)
        if key:
            return client.get_presigned_url(Bucket='zhuyixin-media-1379696668', Key=key,
                                            Method='GET', Expired=300)
    return signed
