# src/database/models.py
import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Float, Boolean, DateTime, Text, ForeignKey, UniqueConstraint, Index
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

def generate_uuid():
    return str(uuid.uuid4())

# ==========================================
# Ø¬Ø¯ÙˆÙ„ Ù‡ÙˆÛŒØª Ù¾Ø§ÛŒØ¯Ø§Ø± ØªÙˆÚ©Ù†
# ==========================================
class Token(Base):
    __tablename__ = "tokens"
    
    token_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    chain = Column(String, nullable=False)
    token_address = Column(String, nullable=False)
    first_seen_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    created_at_source = Column(DateTime(timezone=True), nullable=True)
    created_at_source_quality = Column(String, nullable=True)
    
    # Relationships
    pairs = relationship("Pair", back_populates="token", cascade="all, delete-orphan")
    signals = relationship("Signal", back_populates="token", cascade="all, delete-orphan")
    price_ticks = relationship("PriceTick", back_populates="token", cascade="all, delete-orphan")
    
    __table_args__ = (
        UniqueConstraint('chain', 'token_address', name='uq_token_chain_address'),
    )

# ==========================================
# Ø¬Ø¯ÙˆÙ„ Ù‡ÙˆÛŒØª Ø¬ÙØª Ù…Ø¹Ø§Ù…Ù„Ø§ØªÛŒ
# ==========================================
class Pair(Base):
    __tablename__ = "pairs"
    
    pair_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_id = Column(UUID(as_uuid=True), ForeignKey("tokens.token_id", ondelete="CASCADE"), nullable=False)
    pair_address = Column(String, nullable=False)
    dex_id = Column(String, nullable=True)
    pair_created_at = Column(DateTime(timezone=True), nullable=True)
    first_seen_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    is_active = Column(Boolean, nullable=False, default=True)
    
    # Relationships
    token = relationship("Token", back_populates="pairs")
    price_ticks = relationship("PriceTick", back_populates="pair")
    
    __table_args__ = (
        UniqueConstraint('token_id', 'pair_address', name='uq_pair_token_address'),
        Index('ix_pair_active', 'is_active'),
    )

# ==========================================
# Ø¬Ø¯ÙˆÙ„ Ø«Ø¨Øª Ø§Ø¬Ø±Ø§ÛŒ Job
# ==========================================
class JobRun(Base):
    __tablename__ = "job_runs"
    
    run_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_name = Column(String, nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String, nullable=False)
    discovered_count = Column(Integer, nullable=False, default=0)
    processed_count = Column(Integer, nullable=False, default=0)
    saved_count = Column(Integer, nullable=False, default=0)
    failed_count = Column(Integer, nullable=False, default=0)
    skipped_count = Column(Integer, nullable=False, default=0)
    error_code = Column(String, nullable=True)
    error_summary = Column(String, nullable=True)
    pipeline_version = Column(String, nullable=False, default="v0.2")
    
    # Ø³ØªÙˆÙ†â€ŒÙ‡Ø§ÛŒ Ø±Ø¯ÛŒØ§Ø¨ÛŒ Ø¯Ù‚ÛŒÙ‚ ÙˆØ¶Ø¹ÛŒØª API
    api_success_count = Column(Integer, nullable=False, default=0)
    api_fail_count = Column(Integer, nullable=False, default=0)
    no_price_count = Column(Integer, nullable=False, default=0)

# ==========================================
# Ø¬Ø¯ÙˆÙ„ Ø³ÛŒÚ¯Ù†Ø§Ù„â€ŒÙ‡Ø§ (Ø³Ø§Ø²Ú¯Ø§Ø± Ø¨Ø§ MOSS v3 + Idempotency)
# ==========================================
class Signal(Base):
    __tablename__ = "signals"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Ù‡ÙˆÛŒØªâ€ŒÙ‡Ø§ÛŒ Ø¬Ø¯ÛŒØ¯
    token_id = Column(UUID(as_uuid=True), ForeignKey("tokens.token_id"), nullable=True)
    decision_id = Column(UUID(as_uuid=True), nullable=False, default=uuid.uuid4, index=True)
    decision_at = Column(DateTime(timezone=True), nullable=True, default=datetime.utcnow)
    
    # Ø¯Ø§Ø¯Ù‡â€ŒÙ‡Ø§ÛŒ Ø§ØµÙ„ÛŒ
    token_address = Column(String, nullable=False, index=True)
    chain_id = Column(String, nullable=False, index=True)
    pair_address = Column(String, nullable=False)
    symbol = Column(String, nullable=True)
    
    # TimestampÙ‡Ø§
    source_timestamp = Column(DateTime(timezone=True), nullable=True)
    observed_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    
    # Ù…ØªØ±ÛŒÚ©â€ŒÙ‡Ø§ÛŒ T0
    pair_age_minutes = Column(Float, nullable=True)
    price_usd_t0 = Column(Float, nullable=True)
    liquidity_usd_t0 = Column(Float, nullable=True)
    fdv_usd_t0 = Column(Float, nullable=True)
    volume_5m_t0 = Column(Float, nullable=True)
    volume_1h_t0 = Column(Float, nullable=True)
    txns_5m_buys_t0 = Column(Integer, nullable=True)
    txns_5m_sells_t0 = Column(Integer, nullable=True)
    txns_1h_buys_t0 = Column(Integer, nullable=True)
    txns_1h_sells_t0 = Column(Integer, nullable=True)
    price_change_5m_t0 = Column(Float, nullable=True)
    price_change_1h_t0 = Column(Float, nullable=True)
    
    # Ø¯Ø§Ø¯Ù‡â€ŒÙ‡Ø§ÛŒ Ø§Ù…Ù†ÛŒØªÛŒ
    is_honeypot = Column(Boolean, nullable=True)
    buy_tax = Column(Float, nullable=True)
    sell_tax = Column(Float, nullable=True)
    holder_count = Column(Integer, nullable=True)  # NULL Ù…Ø¬Ø§Ø² Ø§Ø³Øª
    top10_holders_pct = Column(Float, nullable=True)
    
    # Ù…ØªØ§Ø¯ÛŒØªØ§ÛŒ Ú©ÛŒÙÛŒØª Ø¯Ø§Ø¯Ù‡
    holder_data_status = Column(String, nullable=True)
    holder_data_source = Column(String, nullable=True)
    data_quality_status = Column(String, nullable=True)
    evaluation_stage = Column(String, nullable=True)
    
    # Ù†ØªÛŒØ¬Ù‡
    features_vector = Column(JSONB, nullable=True)
    reject_reasons = Column(JSONB, nullable=True)
    reject_reason_codes = Column(JSONB, nullable=True) # ðŸ†• Ú©Ø¯Ù‡Ø§ÛŒ Ø§Ø³ØªØ§Ù†Ø¯Ø§Ø±Ø¯ Ø´Ø¯Ù‡ Ø¯Ù„Ø§ÛŒÙ„ Ø±Ø¯
    status = Column(String, nullable=False, index=True)  # APPROVED, REJECTED, UNVERIFIED
    
    # ðŸ†• Idempotency & Lineage
    idempotency_key = Column(String, nullable=False, unique=True)
    parent_decision_id = Column(UUID(as_uuid=True), ForeignKey("signals.decision_id"), nullable=True)
    
    # Versioning
    pipeline_version = Column(String, nullable=False, default="v0.2")
    schema_version = Column(String, nullable=False, default="v0.2")
    strategy_version = Column(String, nullable=False, default="v0.1")
    feature_version = Column(String, nullable=False, default="v0.1")
    
    # Relationships
    token = relationship("Token", back_populates="signals")
    
    __table_args__ = (
        Index('ix_signal_status', 'status'),
        Index('ix_signal_chain', 'chain_id'),
    )

# ==========================================
# Ø¬Ø¯ÙˆÙ„ ØªÛŒÚ©â€ŒÙ‡Ø§ÛŒ Ù‚ÛŒÙ…Øª (Ø¨Ø±Ø§ÛŒ Tracker)
# ==========================================
class PriceTick(Base):
    __tablename__ = "price_ticks"
    
    tick_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    token_id = Column(UUID(as_uuid=True), ForeignKey("tokens.token_id", ondelete="CASCADE"), nullable=True)
    pair_id = Column(UUID(as_uuid=True), ForeignKey("pairs.pair_id"), nullable=True)
    decision_id = Column(UUID(as_uuid=True), nullable=True)
    scheduled_at = Column(DateTime(timezone=True), nullable=True)
    observed_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow, index=True)
    source_timestamp = Column(DateTime(timezone=True), nullable=True)
    stored_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    price_usd = Column(Float, nullable=True)
    liquidity_usd = Column(Float, nullable=True)
    volume_5m = Column(Float, nullable=True)
    volume_1h = Column(Float, nullable=True)
    buys_5m = Column(Integer, nullable=True)
    sells_5m = Column(Integer, nullable=True)
    source = Column(String, nullable=True)
    observation_status = Column(String, nullable=False, default='OK')
    
    # Relationships
    token = relationship("Token", back_populates="price_ticks")
    pair = relationship("Pair", back_populates="price_ticks")
    
    __table_args__ = (
        Index('ix_pricetick_token', 'token_id'),
        Index('ix_pricetick_observed', 'observed_at'),
    )

# ==========================================
# Ø¬Ø¯ÙˆÙ„ Ù†ØªØ§ÛŒØ¬ (Outcome Calculator)
# ==========================================
class Outcome(Base):
    __tablename__ = "outcomes"

    outcome_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    decision_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    horizon_minutes = Column(Integer, nullable=False)
    outcome_status = Column(String, nullable=False, default='CALCULATED')
    entry_reference_price = Column(Float, nullable=True)
    sampled_mfe_pct = Column(Float, nullable=True)
    sampled_mae_pct = Column(Float, nullable=True)
    time_to_target_seconds = Column(Integer, nullable=True)
    coverage_ratio = Column(Float, nullable=True)
    expected_ticks = Column(Integer, nullable=True)
    observed_ticks = Column(Integer, nullable=True)
    coverage_quality = Column(String, nullable=True, default='MEASURED')
    calculation_version = Column(String, nullable=True)
    calculated_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    artifact_ticks_excluded = Column(Integer, nullable=False, default=0, server_default="0")
    price_scale_suspect = Column(Boolean, nullable=False, default=False, server_default="false")

    __table_args__ = (
        Index('ix_outcome_decision', 'decision_id'),
        Index('ix_outcome_horizon', 'horizon_minutes'),
    )

# ==========================================
# ðŸ†• Ø¬Ø¯ÙˆÙ„ ØµÙ Ø§Ø±Ø²ÛŒØ§Ø¨ÛŒ Ù…Ø¬Ø¯Ø¯ (P1-B)
# ==========================================
class ReEvaluationQueue(Base):
    __tablename__ = "re_evaluation_queue"

    queue_id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    parent_decision_id = Column(UUID(as_uuid=True), ForeignKey("signals.decision_id", ondelete="RESTRICT"), nullable=False)
    evaluation_stage = Column(String, nullable=False)  # 'T10' ÛŒØ§ 'T30'
    next_check_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False, default='PENDING')
    attempt_number = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=3)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    result_decision_id = Column(UUID(as_uuid=True), ForeignKey("signals.decision_id", ondelete="SET NULL"), nullable=True)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint('parent_decision_id', 'evaluation_stage', name='uq_requeue_parent_stage'),
        Index('ix_requeue_due', 'status', 'next_check_at'),
        Index('ix_requeue_lease', 'status', 'lease_expires_at'),
    )
