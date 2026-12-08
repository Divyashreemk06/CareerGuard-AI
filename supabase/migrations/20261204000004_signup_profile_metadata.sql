-- CareerGuard AI - Populate extended student profile fields during signup
-- Safely updates public.handle_new_user() without modifying or deleting existing user records.

CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_full_name varchar(100);
    v_phone varchar(20);
    v_college varchar(200);
    v_degree varchar(120);
    v_department varchar(120);
    v_specialization varchar(150);
    v_grad_raw text;
    v_grad_year smallint := NULL;
    v_skills text[] := '{}'::text[];
BEGIN
    v_full_name := NULLIF(left(trim(COALESCE(NEW.raw_user_meta_data ->> 'full_name', '')), 100), '');
    v_phone := NULLIF(left(trim(COALESCE(NEW.raw_user_meta_data ->> 'phone_number', '')), 20), '');
    v_college := NULLIF(
        left(
            trim(
                COALESCE(
                    NULLIF(NEW.raw_user_meta_data ->> 'college', ''),
                    NEW.raw_user_meta_data ->> 'college_name',
                    ''
                )
            ),
            200
        ),
        ''
    );
    v_degree := NULLIF(left(trim(COALESCE(NEW.raw_user_meta_data ->> 'degree', '')), 120), '');
    v_department := NULLIF(left(trim(COALESCE(NEW.raw_user_meta_data ->> 'department', '')), 120), '');
    v_specialization := NULLIF(left(trim(COALESCE(NEW.raw_user_meta_data ->> 'specialization', '')), 150), '');

    v_grad_raw := trim(COALESCE(NEW.raw_user_meta_data ->> 'graduation_year', ''));
    IF v_grad_raw ~ '^\d{4}$' THEN
        IF v_grad_raw::integer BETWEEN 1980 AND 2035 THEN
            v_grad_year := v_grad_raw::smallint;
        END IF;
    END IF;

    IF jsonb_typeof(NEW.raw_user_meta_data -> 'technical_skills') = 'array' THEN
        SELECT COALESCE(array_agg(cleaned_skill), '{}'::text[])
        INTO v_skills
        FROM (
            SELECT DISTINCT left(trim(elem), 60) AS cleaned_skill
            FROM jsonb_array_elements_text(NEW.raw_user_meta_data -> 'technical_skills') AS elem
            WHERE NULLIF(trim(elem), '') IS NOT NULL
            LIMIT 30
        ) s;
    END IF;

    INSERT INTO public.profiles (
        id,
        full_name,
        phone_number,
        college,
        degree,
        department,
        specialization,
        graduation_year,
        technical_skills,
        role
    )
    VALUES (
        NEW.id,
        v_full_name,
        v_phone,
        v_college,
        v_degree,
        v_department,
        v_specialization,
        v_grad_year,
        v_skills,
        'user'
    )
    ON CONFLICT (id) DO NOTHING;

    RETURN NEW;
END;
$$;

-- Ensure trigger stays attached to auth.users
DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW
    EXECUTE FUNCTION public.handle_new_user();

NOTIFY pgrst, 'reload schema';
