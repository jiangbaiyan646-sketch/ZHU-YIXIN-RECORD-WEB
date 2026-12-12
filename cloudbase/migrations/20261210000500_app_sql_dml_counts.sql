-- Return only a count for UPDATE/DELETE. Large archive replacements must not
-- serialize every removed message back through the HTTP gateway.
CREATE OR REPLACE FUNCTION public.app_sql(statement text, parameters jsonb DEFAULT '[]'::jsonb)
RETURNS json
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    rendered text := statement;
    argument_index integer;
    placeholder_position integer;
    kind text;
    result_rows json := '[]'::json;
    changed_count integer := 0;
BEGIN
    IF jsonb_typeof(parameters) <> 'array' THEN
        RAISE EXCEPTION 'parameters must be an array';
    END IF;
    IF rendered ~ '(;|--|/\*|\*/)' OR rendered ~* '\m(auth|storage|pg_catalog|information_schema)\s*\.' THEN
        RAISE EXCEPTION 'statement contains a forbidden token';
    END IF;
    FOR argument_index IN 0 .. jsonb_array_length(parameters) - 1 LOOP
        placeholder_position := strpos(rendered, '?');
        IF placeholder_position = 0 THEN
            RAISE EXCEPTION 'too many parameters';
        END IF;
        rendered := substr(rendered, 1, placeholder_position - 1)
            || quote_nullable(parameters ->> argument_index)
            || substr(rendered, placeholder_position + 1);
    END LOOP;
    IF strpos(rendered, '?') > 0 THEN
        RAISE EXCEPTION 'not enough parameters';
    END IF;
    kind := upper(substring(ltrim(rendered) from '^([A-Za-z]+)'));
    IF kind = 'SELECT' THEN
        EXECUTE 'SELECT COALESCE(json_agg(t), ''[]''::json) FROM (' || rendered || ') AS t'
        INTO result_rows;
        changed_count := json_array_length(result_rows);
    ELSIF kind = 'INSERT' THEN
        IF rendered !~* '\mRETURNING\M' THEN
            rendered := rendered || ' RETURNING *';
        END IF;
        EXECUTE 'WITH changed AS (' || rendered || ') SELECT COALESCE(json_agg(changed), ''[]''::json) FROM changed'
        INTO result_rows;
        changed_count := json_array_length(result_rows);
    ELSIF kind IN ('UPDATE', 'DELETE') THEN
        EXECUTE rendered;
        GET DIAGNOSTICS changed_count = ROW_COUNT;
    ELSE
        RAISE EXCEPTION 'unsupported statement type';
    END IF;
    RETURN json_build_object('rows', result_rows, 'rowcount', changed_count);
END;
$$;

REVOKE ALL ON FUNCTION public.app_sql(text, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.app_sql(text, jsonb) TO service_role;

