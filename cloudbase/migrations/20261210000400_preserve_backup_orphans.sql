-- The verified SQLite backup contains 29 weibo_media rows whose posts are
-- absent and one chronicle_images row whose album is absent. Keep all rows
-- for lossless migration; public queries already join through parent rows.
ALTER TABLE public.weibo_media DROP CONSTRAINT weibo_media_post_id_fkey;
ALTER TABLE public.chronicle_images DROP CONSTRAINT chronicle_images_album_id_fkey;

