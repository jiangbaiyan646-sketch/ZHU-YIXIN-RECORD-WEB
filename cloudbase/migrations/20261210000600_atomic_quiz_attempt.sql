-- Save a completed quiz and its answers in one PostgreSQL transaction.
CREATE OR REPLACE FUNCTION public.app_save_practice_attempt(payload jsonb)
RETURNS json
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    saved public.practice_attempts%ROWTYPE;
    answer jsonb;
BEGIN
    SELECT * INTO saved FROM public.practice_attempts
    WHERE attempt_nonce = payload->>'nonce';
    IF FOUND THEN
        RETURN row_to_json(saved);
    END IF;

    INSERT INTO public.practice_attempts (
        public_code, attempt_nonce, practice_id, practice_slug_snapshot,
        practice_title_snapshot, started_at, completed_at, duration_seconds,
        score, max_score, correct_count, incorrect_count, partial_count,
        question_count, ip_address, country, region, city, geo_status
    ) VALUES (
        'pending-' || (payload->>'nonce'), payload->>'nonce',
        payload->>'practiceId', payload->>'slug', payload->>'title',
        payload->>'startedAt', payload->>'completedAt',
        (payload->>'durationSeconds')::integer,
        (payload->>'score')::double precision, (payload->>'maxScore')::double precision,
        (payload->>'correctCount')::integer, (payload->>'incorrectCount')::integer,
        (payload->>'partialCount')::integer, (payload->>'questionCount')::integer,
        COALESCE(payload->>'ipAddress', ''), COALESCE(payload->>'country', ''),
        COALESCE(payload->>'region', ''), COALESCE(payload->>'city', ''),
        payload->>'geoStatus'
    ) RETURNING * INTO saved;

    UPDATE public.practice_attempts SET public_code = lpad(saved.id::text, 6, '0')
    WHERE id = saved.id;

    FOR answer IN SELECT value FROM jsonb_array_elements(payload->'answers') LOOP
        INSERT INTO public.practice_attempt_answers (
            attempt_id, question_id_snapshot, position, question_type,
            prompt_snapshot, options_snapshot_json, submitted_answer_json,
            correct_answer_json, earned_points, possible_points, is_correct,
            is_partial, explanation_snapshot, explanation_media_snapshot_json
        ) VALUES (
            saved.id, answer->>'questionId', (answer->>'position')::integer,
            answer->>'questionType', answer->>'prompt',
            (answer->'options')::text, (answer->'submittedAnswer')::text,
            (answer->'correctAnswer')::text,
            (answer->>'earnedPoints')::double precision,
            (answer->>'possiblePoints')::double precision,
            CASE WHEN (answer->>'isCorrect')::boolean THEN 1 ELSE 0 END,
            CASE WHEN (answer->>'isPartial')::boolean THEN 1 ELSE 0 END,
            COALESCE(answer->>'explanation', ''),
            CASE WHEN answer->'explanationMedia' IS NULL OR answer->'explanationMedia' = 'null'::jsonb
                THEN NULL ELSE (answer->'explanationMedia')::text END
        );
    END LOOP;

    SELECT * INTO saved FROM public.practice_attempts WHERE id = saved.id;
    RETURN row_to_json(saved);
EXCEPTION WHEN unique_violation THEN
    SELECT * INTO saved FROM public.practice_attempts
    WHERE attempt_nonce = payload->>'nonce';
    IF FOUND THEN
        RETURN row_to_json(saved);
    END IF;
    RAISE;
END;
$$;

REVOKE ALL ON FUNCTION public.app_save_practice_attempt(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.app_save_practice_attempt(jsonb) TO service_role;

