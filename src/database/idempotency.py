# src/database/idempotency.py
import re
import uuid
from typing import Optional

EVM_CHAINS = {
    "ethereum", "eth", "bsc", "binance", "bnb", "base", "polygon",
    "arbitrum", "optimism", "avalanche", "fantom", "cronos", "linea", "zksync",
}

def normalize_chain(chain: str) -> str:
    return (chain or "").strip().lower()

def normalize_address(chain: str, address: str) -> str:
    if address is None:
        return ""
    addr = str(address).strip()
    c = normalize_chain(chain)
    # EVM addresses are case-insensitive, Solana/Base58 are case-sensitive
    if c in EVM_CHAINS:
        return addr.lower()
    return addr

def make_t0_idempotency_key(chain: str, token_address: str, pair_address: str) -> str:
    c = normalize_chain(chain)
    token = normalize_address(c, token_address)
    pair = normalize_address(c, pair_address)
    return f"T0:{c}:{token}:{pair}"

def make_reevaluation_idempotency_key(evaluation_stage: str, parent_decision_id: uuid.UUID | str) -> str:
    stage = (evaluation_stage or "").strip().upper()
    if stage not in {"T10", "T30"}:
        raise ValueError(f"Unsupported re-evaluation stage: {evaluation_stage}")
    
    if isinstance(parent_decision_id, uuid.UUID):
        parent = str(parent_decision_id)
    else:
        parent = str(parent_decision_id).strip()
        
    if not parent:
        raise ValueError("parent_decision_id is required for re-evaluation idempotency key")
        
    return f"{stage}:{parent}"

def extract_reject_reason_codes(reject_reasons: Optional[list]) -> list[str]:
    """Converts ["LOW_TVL_($2133)", "HEAVY_DUMP_1H_(-99%)"] to ["LOW_TVL", "HEAVY_DUMP_1H"]"""
    if not reject_reasons:
        return []
    codes = []
    seen = set()
    for reason in reject_reasons:
        if reason is None: continue
        reason_str = str(reason).strip()
        if not reason_str: continue
        code = re.sub(r"_\(.*$", "", reason_str).strip()
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    return codes