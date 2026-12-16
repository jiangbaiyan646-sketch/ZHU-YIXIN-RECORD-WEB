-- Additive migration. Does not change existing stage rows when installed.
CREATE TABLE IF NOT EXISTS public.stage_workbooks (
    slot text PRIMARY KEY CHECK (slot IN ('current','previous')),
    object_key text NOT NULL CHECK (object_key ~ '^backups/excel/[a-f0-9]{32}\.xlsx?$')
);
REVOKE ALL ON public.stage_workbooks FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.stage_workbooks TO service_role;

CREATE OR REPLACE FUNCTION public.app_excel_version(requested_slot text)
RETURNS jsonb LANGUAGE sql SECURITY INVOKER SET search_path = pg_catalog, public AS $$
    SELECT jsonb_build_object('key', (SELECT object_key FROM public.stage_workbooks WHERE slot=requested_slot));
$$;

CREATE OR REPLACE FUNCTION public.app_replace_stages(payload jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public AS $$
DECLARE
    expired text;
    n integer;
BEGIN
    IF jsonb_typeof(payload->'rows') IS DISTINCT FROM 'array' OR jsonb_array_length(payload->'rows') < 1 THEN
        RAISE EXCEPTION 'A full nonempty workbook is required';
    END IF;
    LOCK TABLE public.stage_records IN SHARE ROW EXCLUSIVE MODE;
    DELETE FROM public.stage_workbooks WHERE slot='previous' RETURNING object_key INTO expired;
    UPDATE public.stage_workbooks SET slot='previous' WHERE slot='current';
    INSERT INTO public.stage_workbooks(slot,object_key) VALUES ('current',payload->>'key');
    DELETE FROM public.stage_records;
    INSERT INTO public.stage_records(event_date,team,show_name,song_name,notes,primary_url,display_order)
        SELECT item->>0,item->>1,item->>2,item->>3,item->>4,item->>5,ord::integer
        FROM jsonb_array_elements(payload->'rows') WITH ORDINALITY AS src(item,ord);
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN jsonb_build_object('count', n, 'expired', expired);
END;
$$;
REVOKE ALL ON FUNCTION public.app_excel_version(text), public.app_replace_stages(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.app_excel_version(text), public.app_replace_stages(jsonb) TO service_role;
