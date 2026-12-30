--
-- PostgreSQL database dump
--

\restrict t3b9SfCVc54yNl1KQEASYVDvMT62WFSvBfP0iLdIDNUoJrduc2sLd5Qq1H2VIAM

-- Dumped from database version 17.11
-- Dumped by pg_dump version 17.10

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA public;


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS 'standard public schema';


--
-- Name: coin_one_set_updated_at(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.coin_one_set_updated_at() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;


SET default_table_access_method = heap;

--
-- Name: capability_matrix_snapshot; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.capability_matrix_snapshot (
    snap_id uuid DEFAULT gen_random_uuid() NOT NULL,
    snap_at timestamp with time zone DEFAULT now() NOT NULL,
    chain_id text,
    capability text,
    assessed integer,
    unknown integer,
    provider text
);


--
-- Name: capability_shadow; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.capability_shadow (
    decision_id uuid NOT NULL,
    legacy_result text,
    evaluator_version text,
    computed_at timestamp with time zone,
    capabilities jsonb
);


--
-- Name: concentration_audits; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.concentration_audits (
    audit_id uuid DEFAULT gen_random_uuid() NOT NULL,
    audit_at timestamp with time zone DEFAULT now(),
    symbol text,
    token_address text,
    pair_address text,
    top_holders jsonb,
    vault_evidence jsonb,
    conclusion text,
    adjusted_top10_pct double precision,
    raw_amounts jsonb,
    adjusted_verified double precision,
    adjusted_allprog double precision
);


--
-- Name: concentration_probes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.concentration_probes (
    probe_id uuid DEFAULT gen_random_uuid() NOT NULL,
    probe_at timestamp with time zone DEFAULT now() NOT NULL,
    symbol text,
    token_address text,
    pair_address text,
    algo_version text,
    status text,
    is_complete boolean,
    total_held numeric,
    owner_count integer,
    eligible_owner_count integer,
    raw_top10_pct double precision,
    adjusted_top10_pct double precision,
    excluded_supply_pct double precision,
    excluded_accounts jsonb,
    evidence text
);


--
-- Name: feature_vectors_v2; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.feature_vectors_v2 (
    decision_id uuid NOT NULL,
    feature_schema_version text,
    extractor_version text,
    computed_at timestamp with time zone,
    input_snapshot_id text,
    features jsonb
);


--
-- Name: job_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.job_runs (
    run_id uuid DEFAULT gen_random_uuid() NOT NULL,
    job_name text NOT NULL,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    finished_at timestamp with time zone,
    status text NOT NULL,
    discovered_count integer DEFAULT 0 NOT NULL,
    processed_count integer DEFAULT 0 NOT NULL,
    saved_count integer DEFAULT 0 NOT NULL,
    failed_count integer DEFAULT 0 NOT NULL,
    skipped_count integer DEFAULT 0 NOT NULL,
    error_code text,
    error_summary text,
    pipeline_version text NOT NULL,
    api_success_count integer DEFAULT 0,
    api_fail_count integer DEFAULT 0,
    no_price_count integer DEFAULT 0
);


--
-- Name: orphan_audit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.orphan_audit (
    tick_id text,
    token_id text,
    pair_id text,
    observed_at text,
    source text,
    orphan_reason text
);


--
-- Name: outcome_revisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.outcome_revisions (
    decision_id uuid NOT NULL,
    horizon_minutes integer NOT NULL,
    calculation_version text NOT NULL,
    outcome_status text,
    entry_reference_price double precision,
    sampled_mfe_pct double precision,
    sampled_mae_pct double precision,
    coverage_ratio double precision,
    expected_ticks integer,
    observed_ticks integer,
    coverage_quality text,
    calculated_at timestamp with time zone
);


--
-- Name: outcomes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.outcomes (
    outcome_id uuid DEFAULT gen_random_uuid() NOT NULL,
    decision_id uuid NOT NULL,
    horizon_minutes integer NOT NULL,
    outcome_status text DEFAULT 'CALCULATED'::text NOT NULL,
    entry_reference_price double precision,
    sampled_mfe_pct double precision,
    sampled_mae_pct double precision,
    time_to_target_seconds integer,
    coverage_ratio double precision,
    expected_ticks integer,
    observed_ticks integer,
    calculation_version text,
    calculated_at timestamp with time zone DEFAULT now() NOT NULL,
    coverage_quality text DEFAULT 'MEASURED'::text,
    artifact_ticks_excluded integer DEFAULT 0 NOT NULL,
    price_scale_suspect boolean DEFAULT false NOT NULL
);


--
-- Name: outcomes_archive_pre_v06; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.outcomes_archive_pre_v06 (
    outcome_id uuid,
    decision_id uuid,
    horizon_minutes integer,
    outcome_status text,
    entry_reference_price double precision,
    sampled_mfe_pct double precision,
    sampled_mae_pct double precision,
    time_to_target_seconds integer,
    coverage_ratio double precision,
    expected_ticks integer,
    observed_ticks integer,
    calculation_version text,
    calculated_at timestamp with time zone,
    coverage_quality text
);


--
-- Name: outcomes_backup_20261003; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.outcomes_backup_20261003 (
    outcome_id uuid,
    decision_id uuid,
    horizon_minutes integer,
    outcome_status text,
    entry_reference_price double precision,
    sampled_mfe_pct double precision,
    sampled_mae_pct double precision,
    time_to_target_seconds integer,
    coverage_ratio double precision,
    expected_ticks integer,
    observed_ticks integer,
    calculation_version text,
    calculated_at timestamp with time zone,
    coverage_quality text
);


--
-- Name: outcomes_backup_before_idempotency; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.outcomes_backup_before_idempotency (
    outcome_id uuid,
    decision_id uuid,
    horizon_minutes integer,
    outcome_status text,
    entry_reference_price double precision,
    sampled_mfe_pct double precision,
    sampled_mae_pct double precision,
    time_to_target_seconds integer,
    coverage_ratio double precision,
    expected_ticks integer,
    observed_ticks integer,
    calculation_version text,
    calculated_at timestamp with time zone,
    coverage_quality text
);


--
-- Name: outcomes_backup_v03_20261003; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.outcomes_backup_v03_20261003 (
    outcome_id uuid,
    decision_id uuid,
    horizon_minutes integer,
    outcome_status text,
    entry_reference_price double precision,
    sampled_mfe_pct double precision,
    sampled_mae_pct double precision,
    time_to_target_seconds integer,
    coverage_ratio double precision,
    expected_ticks integer,
    observed_ticks integer,
    calculation_version text,
    calculated_at timestamp with time zone,
    coverage_quality text
);


--
-- Name: outcomes_legacy_v2; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.outcomes_legacy_v2 (
    id integer NOT NULL,
    signal_id integer,
    mfe_pct double precision,
    mae_pct double precision,
    time_to_2x_seconds integer,
    time_to_3x_seconds integer,
    time_to_5x_seconds integer,
    survived_24h boolean,
    collapse_after_peak_pct double precision,
    is_processed boolean,
    processed_at timestamp without time zone,
    outcome_id uuid NOT NULL
);


--
-- Name: outcomes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.outcomes_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: outcomes_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.outcomes_id_seq OWNED BY public.outcomes_legacy_v2.id;


--
-- Name: pairs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pairs (
    pair_id uuid DEFAULT gen_random_uuid() NOT NULL,
    token_id uuid NOT NULL,
    pair_address text NOT NULL,
    dex_id text,
    pair_created_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);


--
-- Name: price_ticks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.price_ticks (
    tick_id uuid DEFAULT gen_random_uuid() NOT NULL,
    token_id uuid,
    pair_id uuid,
    decision_id uuid,
    scheduled_at timestamp with time zone,
    observed_at timestamp with time zone DEFAULT now() NOT NULL,
    source_timestamp timestamp with time zone,
    stored_at timestamp with time zone DEFAULT now() NOT NULL,
    price_usd double precision,
    liquidity_usd double precision,
    volume_5m double precision,
    volume_1h double precision,
    buys_5m integer,
    sells_5m integer,
    source text,
    observation_status text DEFAULT 'OK'::text NOT NULL
);


--
-- Name: price_ticks_backup_before_idempotency; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.price_ticks_backup_before_idempotency (
    tick_id uuid,
    token_id uuid,
    pair_id uuid,
    decision_id uuid,
    scheduled_at timestamp with time zone,
    observed_at timestamp with time zone,
    source_timestamp timestamp with time zone,
    stored_at timestamp with time zone,
    price_usd double precision,
    liquidity_usd double precision,
    volume_5m double precision,
    volume_1h double precision,
    buys_5m integer,
    sells_5m integer,
    source text,
    observation_status text
);


--
-- Name: price_ticks_legacy_v2; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.price_ticks_legacy_v2 (
    id integer NOT NULL,
    signal_id integer,
    "timestamp" timestamp without time zone NOT NULL,
    interval_minutes integer NOT NULL,
    price_usd double precision,
    liquidity_usd double precision,
    volume_usd double precision,
    slippage_data json,
    tick_id uuid NOT NULL
);


--
-- Name: price_ticks_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.price_ticks_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: price_ticks_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.price_ticks_id_seq OWNED BY public.price_ticks_legacy_v2.id;


--
-- Name: re_evaluation_queue; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.re_evaluation_queue (
    queue_id uuid DEFAULT gen_random_uuid() NOT NULL,
    parent_decision_id uuid NOT NULL,
    evaluation_stage text NOT NULL,
    next_check_at timestamp with time zone NOT NULL,
    status text DEFAULT 'PENDING'::text NOT NULL,
    attempt_number integer DEFAULT 0 NOT NULL,
    max_attempts integer DEFAULT 3 NOT NULL,
    claimed_at timestamp with time zone,
    lease_expires_at timestamp with time zone,
    result_decision_id uuid,
    last_error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT re_evaluation_queue_attempt_number_check CHECK ((attempt_number >= 0)),
    CONSTRAINT re_evaluation_queue_evaluation_stage_check CHECK ((evaluation_stage = ANY (ARRAY['T10'::text, 'T30'::text]))),
    CONSTRAINT re_evaluation_queue_max_attempts_check CHECK ((max_attempts > 0)),
    CONSTRAINT re_evaluation_queue_status_check CHECK ((status = ANY (ARRAY['PENDING'::text, 'PROCESSING'::text, 'DONE'::text, 'CANCELLED'::text, 'RETRY'::text])))
);


--
-- Name: security_field_corrections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.security_field_corrections (
    correction_id uuid DEFAULT gen_random_uuid() NOT NULL,
    decision_id uuid NOT NULL,
    field_name text NOT NULL,
    old_value double precision,
    new_value double precision,
    reason_code text NOT NULL,
    rule_version text NOT NULL,
    migrated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: sellability_static; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sellability_static (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    token_address text,
    tested_at timestamp with time zone,
    token_program text,
    freeze_authority text,
    mint_authority text,
    extensions jsonb,
    static_status text
);


--
-- Name: sellability_test; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sellability_test (
    test_id uuid DEFAULT gen_random_uuid() NOT NULL,
    chain text,
    token_address text,
    pair_address text,
    dex text,
    tested_at timestamp with time zone,
    input_amount text,
    simulation_status text,
    failure_category text,
    simulation_reference text,
    test_version text
);


--
-- Name: signals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.signals (
    id integer NOT NULL,
    token_address character varying NOT NULL,
    chain_id character varying NOT NULL,
    pair_address character varying NOT NULL,
    symbol character varying,
    source_timestamp timestamp with time zone,
    observed_at timestamp with time zone,
    decision_at timestamp with time zone,
    strategy_version character varying,
    pair_age_minutes double precision,
    price_usd_t0 double precision,
    liquidity_usd_t0 double precision,
    fdv_usd_t0 double precision,
    volume_5m_t0 double precision,
    volume_1h_t0 double precision,
    txns_5m_buys_t0 integer,
    txns_5m_sells_t0 integer,
    txns_1h_buys_t0 integer,
    txns_1h_sells_t0 integer,
    price_change_5m_t0 double precision,
    price_change_1h_t0 double precision,
    is_honeypot boolean,
    buy_tax double precision,
    sell_tax double precision,
    holder_count integer,
    top10_holders_pct double precision,
    features_vector jsonb,
    reject_reasons jsonb,
    status character varying,
    token_id uuid,
    decision_id uuid DEFAULT gen_random_uuid() NOT NULL,
    evaluation_stage text,
    data_quality_status text,
    pipeline_version text DEFAULT 'v0.1'::text,
    schema_version text DEFAULT 'v0.1'::text,
    feature_version text DEFAULT 'v0.1'::text,
    holder_data_status text,
    holder_data_source text,
    idempotency_key text NOT NULL,
    parent_decision_id uuid,
    reject_reason_codes jsonb
);


--
-- Name: signals_backup_before_idempotency; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.signals_backup_before_idempotency (
    id integer,
    token_address character varying,
    chain_id character varying,
    pair_address character varying,
    symbol character varying,
    source_timestamp timestamp without time zone,
    observed_at timestamp without time zone,
    decision_at timestamp without time zone,
    strategy_version character varying,
    pair_age_minutes double precision,
    price_usd_t0 double precision,
    liquidity_usd_t0 double precision,
    fdv_usd_t0 double precision,
    volume_5m_t0 double precision,
    volume_1h_t0 double precision,
    txns_5m_buys_t0 integer,
    txns_5m_sells_t0 integer,
    txns_1h_buys_t0 integer,
    txns_1h_sells_t0 integer,
    price_change_5m_t0 double precision,
    price_change_1h_t0 double precision,
    is_honeypot boolean,
    buy_tax double precision,
    sell_tax double precision,
    holder_count integer,
    top10_holders_pct double precision,
    features_vector json,
    reject_reasons json,
    status character varying,
    token_id uuid,
    decision_id uuid,
    evaluation_stage text,
    data_quality_status text,
    pipeline_version text,
    schema_version text,
    feature_version text,
    holder_data_status text,
    holder_data_source text
);


--
-- Name: signals_backup_pre_timezone_migration; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.signals_backup_pre_timezone_migration (
    id integer,
    token_address character varying,
    chain_id character varying,
    pair_address character varying,
    symbol character varying,
    source_timestamp timestamp without time zone,
    observed_at timestamp without time zone,
    decision_at timestamp without time zone,
    strategy_version character varying,
    pair_age_minutes double precision,
    price_usd_t0 double precision,
    liquidity_usd_t0 double precision,
    fdv_usd_t0 double precision,
    volume_5m_t0 double precision,
    volume_1h_t0 double precision,
    txns_5m_buys_t0 integer,
    txns_5m_sells_t0 integer,
    txns_1h_buys_t0 integer,
    txns_1h_sells_t0 integer,
    price_change_5m_t0 double precision,
    price_change_1h_t0 double precision,
    is_honeypot boolean,
    buy_tax double precision,
    sell_tax double precision,
    holder_count integer,
    top10_holders_pct double precision,
    features_vector json,
    reject_reasons jsonb,
    status character varying,
    token_id uuid,
    decision_id uuid,
    evaluation_stage text,
    data_quality_status text,
    pipeline_version text,
    schema_version text,
    feature_version text,
    holder_data_status text,
    holder_data_source text,
    idempotency_key text,
    parent_decision_id uuid,
    reject_reason_codes jsonb
);


--
-- Name: signals_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.signals_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: signals_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.signals_id_seq OWNED BY public.signals.id;


--
-- Name: signals_snapshot_pre_tz_migration; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.signals_snapshot_pre_tz_migration (
    id integer,
    token_address character varying,
    chain_id character varying,
    pair_address character varying,
    symbol character varying,
    source_timestamp timestamp without time zone,
    observed_at timestamp without time zone,
    decision_at timestamp without time zone,
    strategy_version character varying,
    pair_age_minutes double precision,
    price_usd_t0 double precision,
    liquidity_usd_t0 double precision,
    fdv_usd_t0 double precision,
    volume_5m_t0 double precision,
    volume_1h_t0 double precision,
    txns_5m_buys_t0 integer,
    txns_5m_sells_t0 integer,
    txns_1h_buys_t0 integer,
    txns_1h_sells_t0 integer,
    price_change_5m_t0 double precision,
    price_change_1h_t0 double precision,
    is_honeypot boolean,
    buy_tax double precision,
    sell_tax double precision,
    holder_count integer,
    top10_holders_pct double precision,
    features_vector json,
    reject_reasons jsonb,
    status character varying,
    token_id uuid,
    decision_id uuid,
    evaluation_stage text,
    data_quality_status text,
    pipeline_version text,
    schema_version text,
    feature_version text,
    holder_data_status text,
    holder_data_source text,
    idempotency_key text,
    parent_decision_id uuid,
    reject_reason_codes jsonb
);


--
-- Name: tokens; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tokens (
    token_id uuid DEFAULT gen_random_uuid() NOT NULL,
    chain text NOT NULL,
    token_address text NOT NULL,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    created_at_source timestamp with time zone,
    created_at_source_quality text
);


--
-- Name: universe_b_pools; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.universe_b_pools (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    discovery_source character varying(50) DEFAULT 'Universe_B'::character varying,
    discovery_method character varying(50) DEFAULT 'Pool_Creation_Event'::character varying,
    chain_id character varying(20) DEFAULT 'solana'::character varying NOT NULL,
    dex_id character varying(50) DEFAULT 'pumpswap'::character varying NOT NULL,
    program_id character varying(100) NOT NULL,
    pool_address character varying(100) NOT NULL,
    base_token_address character varying(100),
    quote_token_address character varying(100),
    pool_created_at timestamp with time zone,
    pool_created_at_source character varying(50),
    first_seen_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    source_event_signature character varying(100),
    source_slot bigint,
    discovery_run_id uuid,
    validation_status character varying(50) DEFAULT 'PENDING'::character varying,
    raw_event_reference jsonb,
    extractor_version character varying(20) DEFAULT 'v1.0'::character varying,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP,
    mint_at_43 character varying(100),
    mint_at_75 character varying(100),
    pair_type character varying(30),
    identity_status character varying(30),
    account_data_len integer,
    account_disc character varying(16),
    scan_context_slot bigint,
    scan_watermark_pubkey character varying(100)
);


--
-- Name: outcomes_legacy_v2 id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.outcomes_legacy_v2 ALTER COLUMN id SET DEFAULT nextval('public.outcomes_id_seq'::regclass);


--
-- Name: price_ticks_legacy_v2 id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.price_ticks_legacy_v2 ALTER COLUMN id SET DEFAULT nextval('public.price_ticks_id_seq'::regclass);


--
-- Name: signals id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.signals ALTER COLUMN id SET DEFAULT nextval('public.signals_id_seq'::regclass);


--
-- Name: capability_matrix_snapshot capability_matrix_snapshot_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.capability_matrix_snapshot
    ADD CONSTRAINT capability_matrix_snapshot_pkey PRIMARY KEY (snap_id);


--
-- Name: capability_shadow capability_shadow_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.capability_shadow
    ADD CONSTRAINT capability_shadow_pkey PRIMARY KEY (decision_id);


--
-- Name: concentration_audits concentration_audits_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.concentration_audits
    ADD CONSTRAINT concentration_audits_pkey PRIMARY KEY (audit_id);


--
-- Name: concentration_probes concentration_probes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.concentration_probes
    ADD CONSTRAINT concentration_probes_pkey PRIMARY KEY (probe_id);


--
-- Name: feature_vectors_v2 feature_vectors_v2_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feature_vectors_v2
    ADD CONSTRAINT feature_vectors_v2_pkey PRIMARY KEY (decision_id);


--
-- Name: job_runs job_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.job_runs
    ADD CONSTRAINT job_runs_pkey PRIMARY KEY (run_id);


--
-- Name: outcome_revisions outcome_revisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.outcome_revisions
    ADD CONSTRAINT outcome_revisions_pkey PRIMARY KEY (decision_id, horizon_minutes, calculation_version);


--
-- Name: outcomes_legacy_v2 outcomes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.outcomes_legacy_v2
    ADD CONSTRAINT outcomes_pkey PRIMARY KEY (outcome_id);


--
-- Name: outcomes outcomes_pkey1; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.outcomes
    ADD CONSTRAINT outcomes_pkey1 PRIMARY KEY (outcome_id);


--
-- Name: outcomes_legacy_v2 outcomes_signal_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.outcomes_legacy_v2
    ADD CONSTRAINT outcomes_signal_id_key UNIQUE (signal_id);


--
-- Name: pairs pairs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pairs
    ADD CONSTRAINT pairs_pkey PRIMARY KEY (pair_id);


--
-- Name: pairs pairs_token_id_pair_address_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pairs
    ADD CONSTRAINT pairs_token_id_pair_address_key UNIQUE (token_id, pair_address);


--
-- Name: price_ticks_legacy_v2 price_ticks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.price_ticks_legacy_v2
    ADD CONSTRAINT price_ticks_pkey PRIMARY KEY (tick_id);


--
-- Name: price_ticks price_ticks_pkey1; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.price_ticks
    ADD CONSTRAINT price_ticks_pkey1 PRIMARY KEY (tick_id);


--
-- Name: re_evaluation_queue re_evaluation_queue_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.re_evaluation_queue
    ADD CONSTRAINT re_evaluation_queue_pkey PRIMARY KEY (queue_id);


--
-- Name: security_field_corrections security_field_corrections_decision_id_field_name_rule_vers_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.security_field_corrections
    ADD CONSTRAINT security_field_corrections_decision_id_field_name_rule_vers_key UNIQUE (decision_id, field_name, rule_version);


--
-- Name: security_field_corrections security_field_corrections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.security_field_corrections
    ADD CONSTRAINT security_field_corrections_pkey PRIMARY KEY (correction_id);


--
-- Name: sellability_static sellability_static_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sellability_static
    ADD CONSTRAINT sellability_static_pkey PRIMARY KEY (id);


--
-- Name: sellability_test sellability_test_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sellability_test
    ADD CONSTRAINT sellability_test_pkey PRIMARY KEY (test_id);


--
-- Name: signals signals_pair_address_stage_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.signals
    ADD CONSTRAINT signals_pair_address_stage_key UNIQUE (pair_address, evaluation_stage);


--
-- Name: signals signals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.signals
    ADD CONSTRAINT signals_pkey PRIMARY KEY (id);


--
-- Name: tokens tokens_chain_token_address_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tokens
    ADD CONSTRAINT tokens_chain_token_address_key UNIQUE (chain, token_address);


--
-- Name: tokens tokens_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tokens
    ADD CONSTRAINT tokens_pkey PRIMARY KEY (token_id);


--
-- Name: universe_b_pools universe_b_pools_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.universe_b_pools
    ADD CONSTRAINT universe_b_pools_pkey PRIMARY KEY (id);


--
-- Name: universe_b_pools universe_b_pools_pool_address_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.universe_b_pools
    ADD CONSTRAINT universe_b_pools_pool_address_key UNIQUE (pool_address);


--
-- Name: outcomes uq_outcome_decision_horizon; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.outcomes
    ADD CONSTRAINT uq_outcome_decision_horizon UNIQUE (decision_id, horizon_minutes);


--
-- Name: re_evaluation_queue uq_requeue_parent_stage; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.re_evaluation_queue
    ADD CONSTRAINT uq_requeue_parent_stage UNIQUE (parent_decision_id, evaluation_stage);


--
-- Name: signals uq_signal_decision; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.signals
    ADD CONSTRAINT uq_signal_decision UNIQUE (decision_id);


--
-- Name: signals uq_signal_idempotency; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.signals
    ADD CONSTRAINT uq_signal_idempotency UNIQUE (idempotency_key);


--
-- Name: idx_ubp_base_token; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ubp_base_token ON public.universe_b_pools USING btree (base_token_address);


--
-- Name: idx_ubp_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ubp_created_at ON public.universe_b_pools USING btree (pool_created_at DESC);


--
-- Name: idx_ubp_identity_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ubp_identity_status ON public.universe_b_pools USING btree (identity_status);


--
-- Name: idx_ubp_pool_address; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ubp_pool_address ON public.universe_b_pools USING btree (pool_address);


--
-- Name: idx_ubp_run; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ubp_run ON public.universe_b_pools USING btree (discovery_run_id);


--
-- Name: idx_ubp_validation; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ubp_validation ON public.universe_b_pools USING btree (validation_status);


--
-- Name: ix_outcome_decision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_outcome_decision ON public.outcomes USING btree (decision_id);


--
-- Name: ix_outcome_horizon; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_outcome_horizon ON public.outcomes USING btree (horizon_minutes);


--
-- Name: ix_price_ticks_signal_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_price_ticks_signal_id ON public.price_ticks_legacy_v2 USING btree (signal_id);


--
-- Name: ix_price_ticks_timestamp; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_price_ticks_timestamp ON public.price_ticks_legacy_v2 USING btree ("timestamp");


--
-- Name: ix_pricetick_observed; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_pricetick_observed ON public.price_ticks USING btree (observed_at);


--
-- Name: ix_pricetick_token; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_pricetick_token ON public.price_ticks USING btree (token_id);


--
-- Name: ix_requeue_due; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_requeue_due ON public.re_evaluation_queue USING btree (status, next_check_at) WHERE (status = 'PENDING'::text);


--
-- Name: ix_requeue_lease; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_requeue_lease ON public.re_evaluation_queue USING btree (status, lease_expires_at) WHERE (status = 'PROCESSING'::text);


--
-- Name: ix_signal_parent_decision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_signal_parent_decision ON public.signals USING btree (parent_decision_id);


--
-- Name: ix_signal_reject_reason_codes_gin; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_signal_reject_reason_codes_gin ON public.signals USING gin (reject_reason_codes);


--
-- Name: ix_signals_token_address; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_signals_token_address ON public.signals USING btree (token_address);


--
-- Name: uq_requeue_result_decision; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_requeue_result_decision ON public.re_evaluation_queue USING btree (result_decision_id) WHERE (result_decision_id IS NOT NULL);


--
-- Name: re_evaluation_queue trg_requeue_updated_at; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_requeue_updated_at BEFORE UPDATE ON public.re_evaluation_queue FOR EACH ROW EXECUTE FUNCTION public.coin_one_set_updated_at();


--
-- Name: outcomes_legacy_v2 outcomes_signal_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.outcomes_legacy_v2
    ADD CONSTRAINT outcomes_signal_id_fkey FOREIGN KEY (signal_id) REFERENCES public.signals(id);


--
-- Name: pairs pairs_token_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pairs
    ADD CONSTRAINT pairs_token_id_fkey FOREIGN KEY (token_id) REFERENCES public.tokens(token_id) ON DELETE CASCADE;


--
-- Name: price_ticks price_ticks_pair_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.price_ticks
    ADD CONSTRAINT price_ticks_pair_id_fkey FOREIGN KEY (pair_id) REFERENCES public.pairs(pair_id);


--
-- Name: price_ticks_legacy_v2 price_ticks_signal_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.price_ticks_legacy_v2
    ADD CONSTRAINT price_ticks_signal_id_fkey FOREIGN KEY (signal_id) REFERENCES public.signals(id);


--
-- Name: price_ticks price_ticks_token_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.price_ticks
    ADD CONSTRAINT price_ticks_token_id_fkey FOREIGN KEY (token_id) REFERENCES public.tokens(token_id) ON DELETE CASCADE;


--
-- Name: re_evaluation_queue re_evaluation_queue_parent_decision_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.re_evaluation_queue
    ADD CONSTRAINT re_evaluation_queue_parent_decision_id_fkey FOREIGN KEY (parent_decision_id) REFERENCES public.signals(decision_id) ON DELETE RESTRICT;


--
-- Name: re_evaluation_queue re_evaluation_queue_result_decision_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.re_evaluation_queue
    ADD CONSTRAINT re_evaluation_queue_result_decision_id_fkey FOREIGN KEY (result_decision_id) REFERENCES public.signals(decision_id) ON DELETE SET NULL;


--
-- Name: signals signals_parent_decision_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.signals
    ADD CONSTRAINT signals_parent_decision_id_fkey FOREIGN KEY (parent_decision_id) REFERENCES public.signals(decision_id);


--
-- Name: job_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.job_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: outcome_revisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.outcome_revisions ENABLE ROW LEVEL SECURITY;

--
-- Name: outcomes; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.outcomes ENABLE ROW LEVEL SECURITY;

--
-- Name: outcomes_archive_pre_v06; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.outcomes_archive_pre_v06 ENABLE ROW LEVEL SECURITY;

--
-- Name: outcomes_backup_20261003; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.outcomes_backup_20261003 ENABLE ROW LEVEL SECURITY;

--
-- Name: outcomes_backup_before_idempotency; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.outcomes_backup_before_idempotency ENABLE ROW LEVEL SECURITY;

--
-- Name: outcomes_backup_v03_20261003; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.outcomes_backup_v03_20261003 ENABLE ROW LEVEL SECURITY;

--
-- Name: outcomes_legacy_v2; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.outcomes_legacy_v2 ENABLE ROW LEVEL SECURITY;

--
-- Name: pairs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.pairs ENABLE ROW LEVEL SECURITY;

--
-- Name: price_ticks; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.price_ticks ENABLE ROW LEVEL SECURITY;

--
-- Name: price_ticks_backup_before_idempotency; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.price_ticks_backup_before_idempotency ENABLE ROW LEVEL SECURITY;

--
-- Name: price_ticks_legacy_v2; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.price_ticks_legacy_v2 ENABLE ROW LEVEL SECURITY;

--
-- Name: re_evaluation_queue; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.re_evaluation_queue ENABLE ROW LEVEL SECURITY;

--
-- Name: security_field_corrections; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.security_field_corrections ENABLE ROW LEVEL SECURITY;

--
-- Name: signals; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.signals ENABLE ROW LEVEL SECURITY;

--
-- Name: signals_backup_before_idempotency; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.signals_backup_before_idempotency ENABLE ROW LEVEL SECURITY;

--
-- Name: signals_snapshot_pre_tz_migration; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.signals_snapshot_pre_tz_migration ENABLE ROW LEVEL SECURITY;

--
-- Name: tokens; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.tokens ENABLE ROW LEVEL SECURITY;

--
-- Name: universe_b_pools; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.universe_b_pools ENABLE ROW LEVEL SECURITY;

--
-- PostgreSQL database dump complete
--

\unrestrict t3b9SfCVc54yNl1KQEASYVDvMT62WFSvBfP0iLdIDNUoJrduc2sLd5Qq1H2VIAM

