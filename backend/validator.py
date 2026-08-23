import os
import sqlite3
import json
import logging
import asyncio
import difflib
from typing import Tuple, Optional, Dict, Any, List
import httpx

import config
from models import AddressValidationResult

logger = logging.getLogger(__name__)

def init_db() -> None:
    """Initializes the SQLite cache database and table if they do not exist."""
    db_dir = os.path.dirname(config.CACHE_DB_PATH)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
        
    conn = sqlite3.connect(config.CACHE_DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS pincode_cache (
            pincode TEXT PRIMARY KEY,
            api_response TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()
    logger.debug(f"SQLite cache database initialized at {config.CACHE_DB_PATH}")

def get_cached_response(pincode: str) -> Optional[List[Dict[str, Any]]]:
    """Retrieves cached pincode API response from SQLite if it exists."""
    conn = sqlite3.connect(config.CACHE_DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT api_response FROM pincode_cache WHERE pincode = ?", (pincode,))
    row = cursor.fetchone()
    conn.close()
    
    if row:
        logger.debug(f"Cache hit for pincode: {pincode}")
        return json.loads(row[0])
    return None

def set_cached_response(pincode: str, response_data: List[Dict[str, Any]]) -> None:
    """Saves pincode API response into the SQLite database."""
    conn = sqlite3.connect(config.CACHE_DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR REPLACE INTO pincode_cache (pincode, api_response) VALUES (?, ?)",
        (pincode, json.dumps(response_data))
    )
    conn.commit()
    conn.close()
    logger.debug(f"Cached API response for pincode: {pincode}")

async def fetch_pincode_details(pincode: str) -> Optional[List[Dict[str, Any]]]:
    """Fetches pincode details, checking the local SQLite cache first, then querying the API."""
    # 1. Standardize pincode string
    pincode = "".join(filter(str.isdigit, str(pincode))).strip()
    if len(pincode) != 6:
        logger.warning(f"Invalid pincode format: '{pincode}'")
        return None
        
    # 2. Check local DB cache (run in thread to prevent blocking event loop)
    cached = await asyncio.to_thread(get_cached_response, pincode)
    if cached is not None:
        return cached
        
    # 3. Cache miss: query the India Post API
    url = f"{config.PINCODE_API_URL}{pincode}"
    logger.info(f"Cache miss. Querying India Post API for pincode: {pincode}...")
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url)
            if response.status_code != 200:
                logger.error(f"API request failed with status code {response.status_code} for pincode {pincode}")
                return None
                
            data = response.json()
            
            # India Post API returns a list. If status is "Success", we cache and return it
            if isinstance(data, list) and len(data) > 0:
                status = data[0].get("Status")
                if status == "Success":
                    # Store in database
                    await asyncio.to_thread(set_cached_response, pincode, data)
                    return data
                else:
                    logger.warning(f"India Post API returned error status for pincode {pincode}: {data[0].get('Message')}")
                    # Cache negative hits as empty lists to prevent spamming API for invalid pincodes
                    await asyncio.to_thread(set_cached_response, pincode, data)
                    return data
            return None
    except Exception as e:
        logger.error(f"Exception during India Post API query for pincode {pincode}: {e}")
        return None

def clean_string(val: Optional[str]) -> str:
    """Helper to lowercase and strip whitespace/punctuation from a string for robust matching."""
    if not val:
        return ""
    # Lowercase, keep alphanumeric characters and spaces
    cleaned = "".join(c.lower() for c in val if c.isalnum() or c.isspace())
    return " ".join(cleaned.split())

def calculate_fuzzy_match(val1: str, val2: str) -> float:
    """Calculates similarity ratio between two cleaned strings."""
    c1, c2 = clean_string(val1), clean_string(val2)
    if not c1 or not c2:
        return 0.0
    return difflib.SequenceMatcher(None, c1, c2).ratio()

async def validate_address(
    pincode: Optional[str], 
    extracted_city: Optional[str], 
    extracted_state: Optional[str]
) -> AddressValidationResult:
    """
    Validates the address fields against local cache or India Post Pincode API.
    Returns AddressValidationResult detailing status and confidence.
    """
    # Initialize DB schema if not already initialized
    await asyncio.to_thread(init_db)
    
    # Check for empty pincode
    if not pincode:
        return AddressValidationResult(
            is_address_valid=False,
            validation_error_message="Pincode is missing",
            address_match_confidence=0.0
        )
        
    pincode_clean = "".join(filter(str.isdigit, str(pincode))).strip()
    if len(pincode_clean) != 6:
        return AddressValidationResult(
            is_address_valid=False,
            validation_error_message=f"Pincode '{pincode}' is not a valid 6-digit number",
            address_match_confidence=0.0
        )
        
    api_data = await fetch_pincode_details(pincode_clean)
    
    if not api_data or not isinstance(api_data, list):
        return AddressValidationResult(
            is_address_valid=False,
            validation_error_message="Failed to query pincode verification API",
            address_match_confidence=0.0
        )
        
    pincode_result = api_data[0]
    status = pincode_result.get("Status")
    post_offices = pincode_result.get("PostOffice")
    
    if status != "Success" or not post_offices:
        return AddressValidationResult(
            is_address_valid=False,
            validation_error_message=f"Invalid Pincode: {pincode_result.get('Message', 'No records found')}",
            address_match_confidence=0.0
        )
        
    # Calculate state match confidence
    state_scores = []
    city_scores = []
    
    ext_city = extracted_city or ""
    ext_state = extracted_state or ""
    
    for po in post_offices:
        po_state = po.get("State") or ""
        state_scores.append(calculate_fuzzy_match(ext_state, po_state))
        
        # Check against multiple regional fields (Name, District, Division, Region, Taluka, Circle)
        po_fields = [
            po.get("Name"),
            po.get("District"),
            po.get("Division"),
            po.get("Region"),
            po.get("Taluka"),
            po.get("Circle")
        ]
        po_city_match_scores = [calculate_fuzzy_match(ext_city, f) for f in po_fields if f]
        if po_city_match_scores:
            city_scores.append(max(po_city_match_scores))
        else:
            city_scores.append(0.0)
            
    best_state_score = max(state_scores) if state_scores else 0.0
    best_city_score = max(city_scores) if city_scores else 0.0
    
    # Overall confidence is average of state and city scores
    # If state or city is missing, the score is naturally penalized
    overall_confidence = (best_state_score + best_city_score) / 2.0
    
    # Determine validity based on match confidence
    is_valid = overall_confidence >= config.FUZZY_MATCH_THRESHOLD
    
    error_msg = None
    if not is_valid:
        reasons = []
        if best_state_score < config.FUZZY_MATCH_THRESHOLD:
            reasons.append(f"State mismatch (confidence: {best_state_score:.2f}, expected similar to: '{post_offices[0].get('State')}')")
        if best_city_score < config.FUZZY_MATCH_THRESHOLD:
            # Show a list of sample post office names / districts
            sample_cities = list(set(filter(None, [po.get("Name") for po in post_offices[:3]] + [po.get("District") for po in post_offices[:1]])))
            reasons.append(f"City/District mismatch (confidence: {best_city_score:.2f}, expected one of: {sample_cities})")
        error_msg = "; ".join(reasons)
        
    return AddressValidationResult(
        is_address_valid=is_valid,
        validation_error_message=error_msg,
        address_match_confidence=round(overall_confidence, 4)
    )
