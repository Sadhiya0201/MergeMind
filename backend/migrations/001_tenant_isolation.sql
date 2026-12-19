-- MergeMind: Initial tenant isolation migration
-- Apply only through a controlled migration process.
-- Execute as postgres in a single transaction.

BEGIN;

CREATE SCHEMA IF NOT EXISTS mergemind_private AUTHORIZATION postgres;

REVOKE ALL ON SCHEMA mergemind_private
FROM PUBLIC, anon, authenticated, service_role, mergemind_runtime;

GRANT USAGE ON SCHEMA mergemind_private TO authenticated;

CREATE TABLE IF NOT EXISTS mergemind_private.schema_migrations (
    version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

REVOKE ALL ON TABLE mergemind_private.schema_migrations
FROM PUBLIC, anon, authenticated, service_role, mergemind_runtime;

LOCK TABLE mergemind_private.schema_migrations IN EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM mergemind_private.schema_migrations
        WHERE version = '001'
    ) THEN
        RAISE EXCEPTION 'Migration 001 has already been applied.';
    END IF;
END;
$$;


-- 1. Workspace structure

CREATE TABLE public.workspaces (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL
        CHECK (char_length(btrim(name)) BETWEEN 1 AND 100),
    created_by UUID
        REFERENCES auth.users(id) ON DELETE SET NULL,
    is_legacy BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX workspaces_single_legacy_idx
    ON public.workspaces (is_legacy)
    WHERE is_legacy = TRUE;

INSERT INTO public.workspaces (name, is_legacy)
VALUES ('Legacy', TRUE);

CREATE TABLE public.workspace_members (
    workspace_id UUID NOT NULL
        REFERENCES public.workspaces(id) ON DELETE CASCADE,
    user_id UUID NOT NULL
        REFERENCES auth.users(id) ON DELETE CASCADE,
    role TEXT NOT NULL
        CHECK (role IN ('owner', 'admin', 'developer', 'viewer')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (workspace_id, user_id)
);

CREATE INDEX idx_workspace_members_user_id
    ON public.workspace_members (user_id);


-- 2. One-time platform owner control

CREATE TABLE mergemind_private.platform_control (
    id SMALLINT PRIMARY KEY CHECK (id = 1),
    initial_owner_user_id UUID
        REFERENCES auth.users(id) ON DELETE RESTRICT,
    initial_owner_assigned_at TIMESTAMPTZ,
    CHECK (
        (initial_owner_user_id IS NULL)
        = (initial_owner_assigned_at IS NULL)
    )
);

INSERT INTO mergemind_private.platform_control (id)
VALUES (1);

REVOKE ALL ON TABLE mergemind_private.platform_control
FROM PUBLIC, anon, authenticated, service_role, mergemind_runtime;


-- 3. Add workspace ownership to existing review records

ALTER TABLE public.review_sessions
    ADD COLUMN workspace_id UUID;

ALTER TABLE public.review_sessions
    ADD CONSTRAINT review_sessions_workspace_id_fkey
    FOREIGN KEY (workspace_id)
    REFERENCES public.workspaces(id)
    ON DELETE RESTRICT;

UPDATE public.review_sessions
SET workspace_id = (
    SELECT id
    FROM public.workspaces
    WHERE is_legacy = TRUE
);

ALTER TABLE public.review_sessions
    ALTER COLUMN workspace_id SET NOT NULL;

ALTER TABLE public.review_sessions
    ADD CONSTRAINT review_sessions_workspace_document_key
    UNIQUE (workspace_id, document_id);


-- Feedback inherits the workspace of its original review.

ALTER TABLE public.review_feedback
    ADD COLUMN workspace_id UUID;

UPDATE public.review_feedback AS f
SET workspace_id = r.workspace_id
FROM public.review_sessions AS r
WHERE f.document_id = r.document_id;

ALTER TABLE public.review_feedback
    ALTER COLUMN workspace_id SET NOT NULL;

ALTER TABLE public.review_feedback
    DROP CONSTRAINT review_feedback_document_id_fkey;

ALTER TABLE public.review_feedback
    ADD CONSTRAINT review_feedback_workspace_document_fkey
    FOREIGN KEY (workspace_id, document_id)
    REFERENCES public.review_sessions (workspace_id, document_id)
    ON DELETE CASCADE;


-- 4. Tenant query indexes

CREATE INDEX idx_review_sessions_workspace_created_at
    ON public.review_sessions (workspace_id, created_at DESC);

CREATE INDEX idx_review_feedback_workspace_document_created_at
    ON public.review_feedback (workspace_id, document_id, created_at);


-- 5. Remove broad/default table privileges

REVOKE ALL PRIVILEGES ON TABLE
    public.workspaces,
    public.workspace_members,
    public.review_sessions,
    public.review_feedback
FROM PUBLIC, anon, authenticated, service_role, mergemind_runtime;

REVOKE ALL PRIVILEGES ON SEQUENCE public.review_feedback_id_seq
FROM PUBLIC, anon, authenticated, service_role, mergemind_runtime;

GRANT SELECT ON TABLE
    public.workspaces,
    public.workspace_members
TO authenticated;

GRANT SELECT, INSERT ON TABLE
    public.review_sessions,
    public.review_feedback
TO authenticated;

GRANT USAGE ON SEQUENCE public.review_feedback_id_seq
TO authenticated;

-- Restricted owner for workspace creation.
CREATE ROLE mergemind_function_owner
    WITH NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOINHERIT NOREPLICATION NOBYPASSRLS;

-- Allow the migration administrator to transfer function ownership.
GRANT mergemind_function_owner TO postgres
    WITH INHERIT FALSE, SET TRUE;

GRANT USAGE, CREATE ON SCHEMA mergemind_private
TO mergemind_function_owner;

GRANT USAGE ON SCHEMA public, auth
TO mergemind_function_owner;

GRANT EXECUTE ON FUNCTION auth.uid()
TO mergemind_function_owner;

GRANT SELECT, INSERT ON public.workspaces
TO mergemind_function_owner;

GRANT INSERT ON public.workspace_members
TO mergemind_function_owner;



-- 6. Enable and force RLS

ALTER TABLE public.workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workspaces FORCE ROW LEVEL SECURITY;

ALTER TABLE public.workspace_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workspace_members FORCE ROW LEVEL SECURITY;

ALTER TABLE public.review_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.review_sessions FORCE ROW LEVEL SECURITY;

ALTER TABLE public.review_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.review_feedback FORCE ROW LEVEL SECURITY;


-- A user can see only their own membership rows.

CREATE POLICY workspace_members_select_self
ON public.workspace_members
FOR SELECT
TO authenticated
USING (user_id = (SELECT auth.uid()));

-- A workspace is visible only to one of its members.

CREATE POLICY workspaces_select_member
ON public.workspaces
FOR SELECT
TO authenticated
USING (
    workspaces.created_by = (SELECT auth.uid())
    OR EXISTS (
        SELECT 1
        FROM public.workspace_members AS wm
        WHERE wm.workspace_id = workspaces.id
          AND wm.user_id = (SELECT auth.uid())
    )
);


-- The function owner can see only workspaces it creates.
-- This policy does not query workspace_members.

CREATE POLICY workspaces_function_select_own
ON public.workspaces
FOR SELECT
TO mergemind_function_owner
USING (created_by = (SELECT auth.uid()));

CREATE POLICY workspaces_function_insert_own
ON public.workspaces
FOR INSERT
TO mergemind_function_owner
WITH CHECK (
    created_by = (SELECT auth.uid())
    AND is_legacy = FALSE
);

-- Only the function owner can create the caller's own initial
-- owner membership, and only in a workspace created by that caller.

CREATE POLICY workspace_members_function_insert_own
ON public.workspace_members
FOR INSERT
TO mergemind_function_owner
WITH CHECK (
    user_id = (SELECT auth.uid())
    AND role = 'owner'
    AND EXISTS (
        SELECT 1
        FROM public.workspaces AS w
        WHERE w.id = workspace_members.workspace_id
          AND w.created_by = (SELECT auth.uid())
          AND w.is_legacy = FALSE
    )
);





-- Workspace members can read their workspace's reviews.

CREATE POLICY review_sessions_select_member
ON public.review_sessions
FOR SELECT
TO authenticated
USING (
    review_sessions.workspace_id =
        (SELECT NULLIF(current_setting('app.workspace_id', true), '')::uuid)
    AND EXISTS (
        SELECT 1
        FROM public.workspace_members AS wm
        WHERE wm.workspace_id = review_sessions.workspace_id
          AND wm.user_id = (SELECT auth.uid())
    )
);


-- Only owners, admins, and developers can submit reviews.

CREATE POLICY review_sessions_insert_editor
ON public.review_sessions
FOR INSERT
TO authenticated
WITH CHECK (
    review_sessions.workspace_id =
        (SELECT NULLIF(current_setting('app.workspace_id', true), '')::uuid)
    AND EXISTS (
        SELECT 1
        FROM public.workspace_members AS wm
        WHERE wm.workspace_id = review_sessions.workspace_id
          AND wm.user_id = (SELECT auth.uid())
          AND wm.role IN ('owner', 'admin', 'developer')
    )
);


CREATE POLICY review_feedback_select_member
ON public.review_feedback
FOR SELECT
TO authenticated
USING (
    review_feedback.workspace_id =
        (SELECT NULLIF(current_setting('app.workspace_id', true), '')::uuid)
    AND EXISTS (
        SELECT 1
        FROM public.workspace_members AS wm
        WHERE wm.workspace_id = review_feedback.workspace_id
          AND wm.user_id = (SELECT auth.uid())
    )
);


CREATE POLICY review_feedback_insert_editor
ON public.review_feedback
FOR INSERT
TO authenticated
WITH CHECK (
    review_feedback.workspace_id =
        (SELECT NULLIF(current_setting('app.workspace_id', true), '')::uuid)
    AND EXISTS (
        SELECT 1
        FROM public.workspace_members AS wm
        WHERE wm.workspace_id = review_feedback.workspace_id
          AND wm.user_id = (SELECT auth.uid())
          AND wm.role IN ('owner', 'admin', 'developer')
    )
);


-- 7. First registered Auth user becomes platform owner.
-- The row lock serializes concurrent calls. The function checks
-- auth.users.created_at, not API request arrival order.

CREATE OR REPLACE FUNCTION mergemind_private.claim_initial_platform_owner()
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $function$
DECLARE
    v_user_id UUID := auth.uid();
    v_current_owner UUID;
    v_first_user_id UUID;
    v_legacy_workspace_id UUID;
BEGIN
    IF v_user_id IS NULL THEN
        RAISE EXCEPTION 'Authentication required'
            USING ERRCODE = '28000';
    END IF;

    SELECT pc.initial_owner_user_id
    INTO v_current_owner
    FROM mergemind_private.platform_control AS pc
    WHERE pc.id = 1
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Platform control row is missing';
    END IF;

    SELECT w.id
    INTO v_legacy_workspace_id
    FROM public.workspaces AS w
    WHERE w.is_legacy = TRUE;

    IF v_legacy_workspace_id IS NULL THEN
        RAISE EXCEPTION 'Legacy workspace is missing';
    END IF;

    -- Idempotent retry by the already assigned initial owner.
    IF v_current_owner IS NOT NULL THEN
        IF v_current_owner = v_user_id THEN
            INSERT INTO public.workspace_members (
                workspace_id, user_id, role
            )
            VALUES (
                v_legacy_workspace_id, v_user_id, 'owner'
            )
            ON CONFLICT (workspace_id, user_id)
            DO UPDATE SET role = 'owner';

            RETURN TRUE;
        END IF;

        RETURN FALSE;
    END IF;

    -- Serialize against concurrent Auth user registrations.
    LOCK TABLE auth.users IN SHARE MODE;

    -- Determine the earliest registered Auth user.
    SELECT u.id
    INTO v_first_user_id
    FROM auth.users AS u
    ORDER BY u.created_at ASC NULLS LAST, u.id ASC
    LIMIT 1;

    IF v_first_user_id IS NULL OR v_first_user_id <> v_user_id THEN
        RETURN FALSE;
    END IF;

    UPDATE mergemind_private.platform_control
    SET initial_owner_user_id = v_user_id,
        initial_owner_assigned_at = pg_catalog.now()
    WHERE id = 1
      AND initial_owner_user_id IS NULL;

    INSERT INTO public.workspace_members (
        workspace_id, user_id, role
    )
    VALUES (
        v_legacy_workspace_id, v_user_id, 'owner'
    );

    UPDATE public.workspaces
    SET created_by = v_user_id
    WHERE id = v_legacy_workspace_id
      AND created_by IS NULL;

    RETURN TRUE;
END;
$function$;


-- 8. Controlled workspace creation.
-- Caller supplies only a name; identity always comes from auth.uid().

CREATE OR REPLACE FUNCTION mergemind_private.create_workspace(
    p_name TEXT
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $function$
DECLARE
    v_user_id UUID := auth.uid();
    v_workspace_id UUID;
    v_name TEXT := pg_catalog.btrim(p_name);
BEGIN
    IF v_user_id IS NULL THEN
        RAISE EXCEPTION 'Authentication required'
            USING ERRCODE = '28000';
    END IF;

    IF v_name IS NULL
       OR pg_catalog.char_length(v_name) NOT BETWEEN 1 AND 100 THEN
        RAISE EXCEPTION 'Workspace name must contain 1 to 100 characters'
            USING ERRCODE = '22023';
    END IF;

    INSERT INTO public.workspaces (
        name, created_by, is_legacy
    )
    VALUES (
        v_name, v_user_id, FALSE
    )
    RETURNING id INTO v_workspace_id;

    INSERT INTO public.workspace_members (
        workspace_id, user_id, role
    )
    VALUES (
        v_workspace_id, v_user_id, 'owner'
    );

    RETURN v_workspace_id;
END;
$function$;


ALTER FUNCTION mergemind_private.create_workspace(TEXT)
    OWNER TO mergemind_function_owner;

-- The role no longer needs CREATE after taking ownership.
REVOKE CREATE ON SCHEMA mergemind_private
FROM mergemind_function_owner;


-- 8. Restrict function execution explicitly.
-- Bootstrap only; validates auth.uid() and accepts no user ID parameter.

ALTER FUNCTION mergemind_private.claim_initial_platform_owner()
    OWNER TO postgres;


REVOKE ALL ON FUNCTION
    mergemind_private.claim_initial_platform_owner()
FROM PUBLIC, anon, authenticated, service_role, mergemind_runtime;

GRANT EXECUTE ON FUNCTION
    mergemind_private.claim_initial_platform_owner()
TO authenticated;


REVOKE ALL ON FUNCTION
    mergemind_private.create_workspace(TEXT)
FROM PUBLIC, anon, authenticated, service_role, mergemind_runtime;

GRANT EXECUTE ON FUNCTION
    mergemind_private.create_workspace(TEXT)
TO authenticated;



-- 9. Record successful migration version.

INSERT INTO mergemind_private.schema_migrations (version, name)
VALUES ('001', 'tenant_isolation');

COMMIT;
